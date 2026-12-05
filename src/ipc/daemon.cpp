// Named endpoint directory. Rights are actual connected AF_UNIX datagram
// descriptors, delivered via SCM_RIGHTS. The byte protocol is YunX's private
// transport, NOT an implementation of Apple's XPC serialization.
#include "yunx/mach_service.hpp"
#include "yunx/services.hpp"
#include "yunx/session.hpp"
#include <algorithm>
#include <chrono>
#include <csignal>
#include <cstdio>
#include <cstring>
#include <fcntl.h>
#include <map>
#include <poll.h>
#include <sys/file.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/un.h>
#include <unistd.h>
#include <vector>
using namespace std::chrono_literals;
namespace {
volatile sig_atomic_t stop = 0;
void done(int) { stop = 1; }
struct Entry {
  int owner, fd;
};
std::map<std::string, Entry> table;
std::map<int, pid_t> peers;
void retire(int c) {
  yx::svc::leave(c);
  for (auto it = table.begin(); it != table.end();)
    if (it->second.owner == c) {
      close(it->second.fd);
      it = table.erase(it);
    } else
      ++it;
  close(c);
  peers.erase(c);
}
bool reply(int c, uint32_t code, int passed = -1) {
  iovec v{&code, sizeof(code)};
  msghdr m{};
  m.msg_iov = &v;
  m.msg_iovlen = 1;
  alignas(cmsghdr) char ctrl[CMSG_SPACE(sizeof(int))]{};
  if (passed >= 0) {
    m.msg_control = ctrl;
    m.msg_controllen = sizeof(ctrl);
    auto h = CMSG_FIRSTHDR(&m);
    h->cmsg_level = SOL_SOCKET;
    h->cmsg_type = SCM_RIGHTS;
    h->cmsg_len = CMSG_LEN(sizeof(int));
    memcpy(CMSG_DATA(h), &passed, sizeof(passed));
  }
  return sendmsg(c, &m, MSG_NOSIGNAL | MSG_DONTWAIT) == sizeof(code);
}
bool endpoint(int d) {
  int typ = 0;
  socklen_t n = sizeof(typ);
  sockaddr_un a{};
  socklen_t al = sizeof(a);
  return getsockopt(d, SOL_SOCKET, SO_TYPE, &typ, &n) == 0 &&
         typ == SOCK_DGRAM &&
         getpeername(d, reinterpret_cast<sockaddr *>(&a), &al) == 0 &&
         a.sun_family == AF_UNIX;
}
bool request(int c, const yx::mach::Directory &ports) {
  char buf[32768];
  iovec v{buf, sizeof(buf)};
  alignas(cmsghdr) char ctrl[CMSG_SPACE(sizeof(int) * 8)]{};
  msghdr m{};
  m.msg_iov = &v;
  m.msg_iovlen = 1;
  m.msg_control = ctrl;
  m.msg_controllen = sizeof(ctrl);
  auto n = recvmsg(c, &m, MSG_DONTWAIT | MSG_CMSG_CLOEXEC);
  if (n <= 0)
    return false;
  std::vector<int> fds;
  bool ok = !(m.msg_flags & (MSG_TRUNC | MSG_CTRUNC));
  for (auto h = CMSG_FIRSTHDR(&m); h; h = CMSG_NXTHDR(&m, h)) {
    if (h->cmsg_level != SOL_SOCKET || h->cmsg_type != SCM_RIGHTS ||
        h->cmsg_len < CMSG_LEN(0)) {
      ok = false;
      continue;
    }
    size_t k = (h->cmsg_len - CMSG_LEN(0)) / sizeof(int);
    for (size_t i = 0; i < k; i++) {
      int x;
      memcpy(&x, CMSG_DATA(h) + i * sizeof(x), sizeof(x));
      fds.push_back(x);
    }
  }
  char op = buf[0];
  if (op == 'D' && ok && fds.empty()) {
    auto result = yx::svc::dispatch(c, peers[c], buf + 1, size_t(n - 1));
    return send(c, result.data(), result.size(), MSG_DONTWAIT | MSG_NOSIGNAL) ==
           ssize_t(result.size());
  }
  std::string s(buf + 1, size_t(n - 1));
  ok = ok && fds.size() == size_t(op == 'R') && !s.empty() && s.size() <= 255 &&
       std::all_of(s.begin(), s.end(),
                   [](unsigned char x) { return x >= 32 && x != 127; });
  uint32_t status = 4;
  int pass = -1;
  if (ok) {
    auto it = table.find(s);
    if (auto reserved = ports.lookup(s); reserved >= 0) {
      if (op == 'L' && yx::svc::joined(c)) {
        status = 0;
        pass = reserved;
      } else
        status = 1100;
    } else if (op == 'R') {
      if (it != table.end())
        status = 1101;
      else if (table.size() >= 256 || !endpoint(fds[0]))
        status = 4;
      else {
        table.emplace(s, Entry{c, fds[0]});
        fds.clear();
        status = 0;
      }
    } else if (op == 'L') {
      status = it == table.end() ? 1102 : 0;
      if (!status)
        pass = it->second.fd;
    } else if (op == 'U') {
      if (it == table.end())
        status = 1102;
      else if (it->second.owner != c)
        status = 1100;
      else {
        close(it->second.fd);
        table.erase(it);
        status = 0;
      }
    }
  }
  for (int f : fds)
    close(f);
  fprintf(stderr, "yunxd pid=%d op=%c name=%.*s result=%u transferred=%d\n",
          int(peers[c]), ok ? op : '?', int(ok ? s.size() : 0), s.c_str(),
          status, int(pass >= 0));
  return reply(c, status, pass);
}
} // namespace
int main(int argc, char **argv) {
  try {
    if (getuid() == 0)
      return 64;
    if (argc > 2 || (argc == 2 && std::string_view(argv[1]) != "--idle-exit"))
      return 64;
    umask(0077);
    auto d = yx::runtime();
    auto path = d / "yunxd.sock";
    int lock = open((d / "daemon.lock").c_str(),
                    O_NOFOLLOW | O_CLOEXEC | O_RDWR | O_CREAT, 0600);
    if (lock < 0)
      return 73;
    if (flock(lock, LOCK_EX | LOCK_NB) < 0)
      return 75;
    yx::svc::init(yx::prefix());
    struct stat st{};
    if (lstat(path.c_str(), &st) == 0) {
      if (!S_ISSOCK(st.st_mode) || st.st_uid != getuid())
        return 73;
      unlink(path.c_str());
    }
    int srv = socket(AF_UNIX, SOCK_SEQPACKET | SOCK_CLOEXEC | SOCK_NONBLOCK, 0);
    sockaddr_un a{};
    a.sun_family = AF_UNIX;
    if (path.string().size() >= sizeof(a.sun_path))
      return 64;
    strcpy(a.sun_path, path.c_str());
    if (srv < 0 || bind(srv, reinterpret_cast<sockaddr *>(&a), sizeof(a)) ||
        listen(srv, 32))
      return 71;
    chmod(path.c_str(), 0600);
    signal(SIGTERM, done);
    signal(SIGINT, done);
    auto idle = std::chrono::steady_clock::now();
    fprintf(stderr, "yunxd ready uid=%u socket=%s\n", getuid(), path.c_str());
    yx::mach::Directory ports;
    while (!stop) {
      std::vector<pollfd> pf{{srv, POLLIN, 0}};
      for (auto [fd, pid] : peers)
        pf.push_back({fd, POLLIN, 0});
      const size_t peer_end = pf.size();
      ports.pollset(pf);
      if (poll(pf.data(), pf.size(), 500) < 0) {
        if (errno == EINTR)
          continue;
        return 71;
      }
      if (pf[0].revents & POLLIN) {
        int c = accept4(srv, nullptr, nullptr, SOCK_CLOEXEC | SOCK_NONBLOCK);
        if (c >= 0) {
          ucred cred{};
          socklen_t len = sizeof(cred);
          if (peers.size() >= 128 ||
              getsockopt(c, SOL_SOCKET, SO_PEERCRED, &cred, &len) ||
              cred.uid != getuid())
            close(c);
          else
            peers[c] = cred.pid;
        }
      }
      for (size_t i = 1; i < peer_end; i++)
        if (pf[i].revents &&
            ((pf[i].revents & (POLLERR | POLLNVAL)) ||
             !(pf[i].revents & POLLIN) || !request(pf[i].fd, ports)))
          retire(pf[i].fd);
      ports.pump(pf, peer_end, peers);
      auto now = std::chrono::steady_clock::now();
      if (!peers.empty())
        idle = now;
      else if (argc == 2 && now - idle > 10s)
        break;
    }
    unlink(path.c_str());
    close(srv);
    close(lock);
    return 0;
  } catch (const std::exception &e) {
    fprintf(stderr, "yunxd: %s\n", e.what());
    return 69;
  }
}
