#include "yunx/mach_service.hpp"
#include "yunx/services.hpp"
#include <array>
#include <cstdio>
#include <cstring>
#include <stdexcept>
#include <sys/socket.h>
#include <unistd.h>
namespace yx::mach {
namespace {
std::string canonical(const std::string &n) {
  if (n == "com.apple.cfprefsd.agent" || n == "com.apple.cfprefsd.daemon" ||
      n == "com.apple.cfprefsd.xpc.daemon")
    return "com.apple.cfprefsd.xpc.agent";
  if (n == "com.apple.notifyd")
    return "com.apple.system.notification_center";
  if (n == "com.apple.distnoted.xpc.agent" ||
      n == "com.apple.distnoted.xpc.daemon" || n == "com.apple.distnoted")
    return "org.yunx.distributed-notifications";
  if (n == "com.apple.SecurityServer")
    return "com.apple.securityd";
  return n;
}
struct Rights {
  std::vector<int> v;
  ~Rights() {
    for (int f : v)
      close(f);
  }
};
bool is_return_socket(int fd) {
  int type = 0;
  socklen_t l = sizeof type;
  sockaddr_storage s{};
  socklen_t n = sizeof s;
  return !getsockopt(fd, SOL_SOCKET, SO_TYPE, &type, &l) &&
         type == SOCK_DGRAM &&
         !getpeername(fd, reinterpret_cast<sockaddr *>(&s), &n) &&
         s.ss_family == AF_UNIX;
}
} // namespace
Directory::Directory() {
  for (auto name :
       {"com.apple.cfprefsd.xpc.agent", "com.apple.system.notification_center",
        "org.yunx.distributed-notifications", "com.apple.runningboardd",
        "com.apple.securityd"}) {
    int f[2], on = 1;
    if (socketpair(AF_UNIX, SOCK_DGRAM | SOCK_NONBLOCK | SOCK_CLOEXEC, 0, f))
      throw std::runtime_error("service socket pair");
    if (setsockopt(f[0], SOL_SOCKET, SO_PASSCRED, &on, sizeof on)) {
      close(f[0]);
      close(f[1]);
      throw std::runtime_error("service credentials");
    }
    entries.push_back({name, f[0], f[1]});
  }
}
Directory::~Directory() {
  for (auto &e : entries) {
    close(e.rx);
    close(e.tx);
  }
}
int Directory::lookup(const std::string &n) const {
  auto k = canonical(n);
  for (auto &e : entries)
    if (e.name == k)
      return e.tx;
  return -1;
}
void Directory::pollset(std::vector<pollfd> &p) const {
  for (auto &e : entries)
    p.push_back({e.rx, POLLIN, 0});
}
void Directory::pump(const std::vector<pollfd> &p, size_t start,
                     const std::map<int, pid_t> &peers) {
  for (size_t ix = 0; ix < entries.size(); ix++) {
    if (!(p.at(start + ix).revents & POLLIN))
      continue;
    const auto &e = entries[ix];
    std::array<char, 32768 + sizeof(Header)> bytes;
    iovec v{bytes.data(), bytes.size()};
    alignas(cmsghdr) char
        ctr[CMSG_SPACE(sizeof(int) * 8) + CMSG_SPACE(sizeof(ucred))]{};
    msghdr msg{};
    msg.msg_iov = &v;
    msg.msg_iovlen = 1;
    msg.msg_control = ctr;
    msg.msg_controllen = sizeof ctr;
    auto n = recvmsg(e.rx, &msg, MSG_DONTWAIT | MSG_CMSG_CLOEXEC);
    if (n < 0)
      continue;
    Rights rights;
    ucred cred{-1, static_cast<uid_t>(-1), 0};
    for (auto c = CMSG_FIRSTHDR(&msg); c; c = CMSG_NXTHDR(&msg, c)) {
      if (c->cmsg_level != SOL_SOCKET)
        continue;
      if (c->cmsg_type == SCM_CREDENTIALS &&
          c->cmsg_len == CMSG_LEN(sizeof cred))
        memcpy(&cred, CMSG_DATA(c), sizeof cred);
      if (c->cmsg_type == SCM_RIGHTS && c->cmsg_len >= CMSG_LEN(0))
        for (size_t j = 0; j < (c->cmsg_len - CMSG_LEN(0)) / sizeof(int); j++) {
          int f;
          memcpy(&f, CMSG_DATA(c) + j * sizeof f, sizeof f);
          rights.v.push_back(f);
        }
    }
    if (n < ssize_t(sizeof(Header)) ||
        (msg.msg_flags & (MSG_TRUNC | MSG_CTRUNC)) || rights.v.empty() ||
        cred.uid != getuid() || !is_return_socket(rights.v.front()))
      continue;
    Header h;
    memcpy(&h, bytes.data(), sizeof h);
    unsigned local = (h.bits >> 8) & 255;
    if ((local != 17 && local != 18 && local != 19 && local != 20 &&
         local != 21) ||
        h.remote || h.local || h.voucher || h.size != size_t(n))
      continue;
    int peer = -1;
    for (auto &[fd, pid] : peers)
      if (pid == cred.pid && svc::joined(fd)) {
        if (peer != -1) {
          peer = -1;
          break;
        }
        peer = fd;
      }
    int32_t code = -303; // MIG_BAD_ID. Do not acknowledge a foreign MIG routine
                         // as successful.
    std::string payload;
    if (peer < 0)
      code = 8;
    else if (h.id == dictionary_id) {
      if (rights.v.size() != 1 || (h.bits & 0x80000000))
        code = -300;
      else {
        payload = svc::dispatch_port(peer, cred.pid, e.name,
                                     bytes.data() + sizeof h, n - sizeof h);
        code = 0;
      }
    }
    Header r{(local == 18 || local == 21) ? 18u : 17u,
             static_cast<uint32_t>(sizeof h + 12 + payload.size()),
             0,
             0,
             0,
             static_cast<int32_t>(static_cast<uint32_t>(h.id) + 100)};
    iovec parts[] = {{&r, sizeof r},
                     {const_cast<uint8_t *>(ndr), sizeof ndr},
                     {&code, sizeof code},
                     {payload.data(), payload.size()}};
    msghdr out{};
    out.msg_iov = parts;
    out.msg_iovlen = 4;
    auto sent = sendmsg(rights.v[0], &out, MSG_NOSIGNAL | MSG_DONTWAIT);
    fprintf(stderr,
            "yunxd mach pid=%d endpoint=%s id=%d status=%d reply_bytes=%zd\n",
            cred.pid, e.name.c_str(), h.id, code, sent);
  }
}
} // namespace yx::mach
