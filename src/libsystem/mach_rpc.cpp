#include "yunx/mach_service.hpp"
#include <array>
#include <cerrno>
#include <cstring>
#include <poll.h>
#include <sys/socket.h>
#include <unistd.h>
// Supervisor-owned endpoint from the broker, NEVER a guest-supplied Linux fd.
// Separate reply pair per request: late/abandoned replies cannot be consumed
// by the next call on this connection. Nonblocking send and capped wait.
extern "C" int yx_mach_rpc(int service, const char *request, size_t n,
                           char *reply, size_t cap, size_t *used) {
  using namespace yx::mach;
  if (!request || !reply || !used || n < 1 || n > 32767 || cap < 1 ||
      cap > 32768)
    return EINVAL;
  *used = 0;
  int f[2];
  if (socketpair(AF_UNIX, SOCK_DGRAM | SOCK_CLOEXEC | SOCK_NONBLOCK, 0, f))
    return errno;
  struct Pair {
    int *f;
    ~Pair() {
      close(f[0]);
      close(f[1]);
    }
  } guard{f};
  Header h{19u | (21u << 8), static_cast<uint32_t>(sizeof h + n), 0, 0, 0,
           dictionary_id};
  iovec v[] = {{&h, sizeof h}, {const_cast<char *>(request), n}};
  alignas(cmsghdr) char ctrl[CMSG_SPACE(sizeof(int))]{};
  msghdr m{};
  m.msg_iov = v;
  m.msg_iovlen = 2;
  m.msg_control = ctrl;
  m.msg_controllen = sizeof ctrl;
  auto c = CMSG_FIRSTHDR(&m);
  c->cmsg_level = SOL_SOCKET;
  c->cmsg_type = SCM_RIGHTS;
  c->cmsg_len = CMSG_LEN(sizeof(int));
  memcpy(CMSG_DATA(c), f + 1, sizeof(int));
  if (sendmsg(service, &m, MSG_DONTWAIT | MSG_NOSIGNAL) !=
      ssize_t(sizeof h + n))
    return EIO;
  pollfd p{f[0], POLLIN, 0};
  int k = poll(&p, 1, 2000);
  if (k <= 0)
    return k ? errno : ETIMEDOUT;
  std::array<char, 32768 + 36> b;
  auto z = recv(f[0], b.data(), b.size(), MSG_TRUNC);
  if (z < 36 || size_t(z) > b.size())
    return EPROTO;
  Header r{};
  memcpy(&r, b.data(), 24);
  int32_t rc;
  memcpy(&rc, b.data() + 32, 4);
  if (r.id != dictionary_id + 100 || r.size != size_t(z) || r.bits != 18 ||
      rc || memcmp(b.data() + 24, ndr, 8))
    return EPROTO;
  if (z == 36 || size_t(z - 36) > cap)
    return EMSGSIZE;
  *used = z - 36;
  memcpy(reply, b.data() + 36, *used);
  return 0;
}
