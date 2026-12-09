// Adapt a bounded set of Darwin kevents to an epoll instance. Separate
// registrations (even on the same pipe) have separately owned descriptors.
#include "yunx/queue.hpp"
#include <algorithm>
#include <array>
#include <cerrno>
#include <climits>
#include <cstring>
#include <fcntl.h>
#include <map>
#include <memory>
#include <poll.h>
#include <sys/epoll.h>
#include <sys/eventfd.h>
#include <sys/ioctl.h>
#include <sys/socket.h>
#include <sys/timerfd.h>
#include <unistd.h>
namespace {
constexpr int Read = -1, Write = -2, Timer = -7, Mach = -8, User = -10;
constexpr int Add = 1, Del = 2, Enable = 4, Disable = 8, One = 16, Clear = 32,
              Dispatch = 128;
struct Fd {
  int v = -1;
  explicit Fd(int f) : v(f) {}
  ~Fd() {
    if (v >= 0)
      close(v);
  }
  Fd(const Fd &) = delete;
  Fd &operator=(const Fd &) = delete;
};
struct Watch {
  YxEvent note{};
  Fd fd;
  int ep;
  bool enabled = false;
  Watch(int d, int epoll) : fd(d), ep(epoll) {}
  ~Watch() {
    if (enabled)
      epoll_ctl(ep, EPOLL_CTL_DEL, fd.v, nullptr);
  }
};
using Key = std::pair<uint64_t, int16_t>;
struct Queue {
  Fd ep{epoll_create1(EPOLL_CLOEXEC)};
  std::map<Key, std::unique_ptr<Watch>> watches;
};
int err(int x) {
  switch (x) {
  case 0:
    return 0;
  case EAGAIN:
    return 35;
  case ENOTSUP:
    return 45;
  case ENOMEM:
    return 12;
  case EINTR:
    return 4;
  case EBADF:
    return 9;
  case ENOSPC:
  case EMFILE:
  case ENFILE:
    return 24;
  case EEXIST:
    return 17;
  case ENOENT:
    return 2;
  case EINVAL:
    return 22;
  case EPERM:
    return 1;
  default:
    return 5;
  }
}
int enable(Queue &q, Watch &w, bool on) {
  if (w.enabled == on)
    return 0;
  epoll_event e{};
  e.events = w.note.filter == Write ? EPOLLOUT : EPOLLIN;
  e.events |= EPOLLRDHUP;
  if ((w.note.filter >= Write || w.note.filter == Mach) && (w.note.flags & Clear))
    e.events |= EPOLLET;
  e.data.ptr = &w;
  if (epoll_ctl(q.ep.v, on ? EPOLL_CTL_ADD : EPOLL_CTL_DEL, w.fd.v, &e))
    return err(errno);
  w.enabled = on;
  return 0;
}
int change(Queue &q, const YxEvent &e, int fd) {
  Key key{e.ident, e.filter};
  auto it = q.watches.find(key);
  if (e.flags & ~255 ||
      ((e.flags & (Enable | Disable)) == (Enable | Disable)) ||
      ((e.flags & (Add | Del)) == (Add | Del)))
    return 22;
  if (e.filter != Read && e.filter != Write && e.filter != Timer &&
      e.filter != User && e.filter != Mach)
    return 45;
  if (e.flags & Del) {
    if (it == q.watches.end())
      return 2;
    q.watches.erase(it);
    return 0;
  }
  if (it == q.watches.end() && !(e.flags & Add))
    return 2;
  if ((e.filter == Read || e.filter == Write || e.filter == Mach) && e.fflags)
    return 45;
  if (e.filter == User && (e.fflags & 0x3e000000U))
    return 22;
  if (e.filter == Timer && (e.fflags & ~7U))
    return 45;
  if ((e.flags & Add) || it == q.watches.end()) {
    if (q.watches.size() >= 1024 && it == q.watches.end())
      return 28;
    if (e.filter == Read || e.filter == Write || e.filter == Mach) {
      if (fd < 0)
        return 9;
    }
    int f = e.filter == User ? eventfd(0, EFD_NONBLOCK | EFD_CLOEXEC)
            : e.filter == Timer
                ? timerfd_create(CLOCK_MONOTONIC, TFD_NONBLOCK | TFD_CLOEXEC)
                : fcntl(fd, F_DUPFD_CLOEXEC, 3);
    if (f < 0)
      return err(errno);
    auto w = std::make_unique<Watch>(f, q.ep.v);
    w->note = e;
    w->note.flags &= (Clear | One | Dispatch);
    if (e.filter == Timer) {
      int64_t scale = e.fflags == 0   ? 1000000
                      : e.fflags == 1 ? 1000000000
                      : e.fflags == 2 ? 1000
                      : e.fflags == 4 ? 1
                                      : 0;
      if (!scale || e.data <= 0 || e.data > INT64_MAX / scale)
        return 22;
      auto ns = scale * e.data;
      itimerspec t{};
      t.it_value = {ns / 1000000000, ns % 1000000000};
      if (!(e.flags & One))
        t.it_interval = t.it_value;
      if (timerfd_settime(f, 0, &t, nullptr))
        return err(errno);
      w->note.flags |= Clear;
    }
    if (e.filter == User)
      w->note.fflags = 0;
    if (!(e.flags & Disable)) {
      int rc = enable(q, *w, true);
      if (rc)
        return rc;
    }
    it = q.watches.insert_or_assign(key, std::move(w)).first;
  } else if (e.flags & (Enable | Disable)) {
    int rc = enable(q, *it->second, (e.flags & Enable) != 0);
    if (rc)
      return rc;
  }
  auto &w = *it->second;
  if (e.filter == User) {
    uint32_t op = e.fflags >> 30, f = e.fflags & 0xffffff;
    if (op == 1)
      w.note.fflags &= f;
    else if (op == 2)
      w.note.fflags |= f;
    else if (op == 3)
      w.note.fflags = f;
    if (e.fflags & 0x01000000U) {
      uint64_t one = 1;
      if (write(w.fd.v, &one, sizeof one) != sizeof one)
        return err(errno);
    }
  }
  return 0;
}
} // namespace
extern "C" void *yx_qopen() {
  try {
    auto q = std::make_unique<Queue>();
    return q->ep.v < 0 ? nullptr : q.release();
  } catch (...) {
    return nullptr;
  }
}
extern "C" void yx_qclose(void *p) { delete static_cast<Queue *>(p); }
extern "C" void yx_qforget(void *p, uint64_t id) {
  auto &q = *static_cast<Queue *>(p);
  q.watches.erase(Key{id, Read});
  q.watches.erase(Key{id, Write});
  q.watches.erase(Key{id, Mach});
}
extern "C" int yx_qready(void *p) {
  pollfd f{static_cast<Queue *>(p)->ep.v, POLLIN, 0};
  return poll(&f, 1, 0) > 0;
}
extern "C" int yx_qchange(void *p, const YxEvent *e, int fd) {
  try {
    YxEvent event{};
    std::memcpy(&event, e, sizeof event);
    return change(*static_cast<Queue *>(p), event, fd);
  } catch (...) {
    return 12;
  }
}
extern "C" int yx_qwait(void *p, YxEvent *out, int count, int ms) {
  if (count < 1 || count > 256 || ms < 0 || ms > 3000)
    return -22;
  auto &q = *static_cast<Queue *>(p);
  std::array<epoll_event, 256> es{};
  int n = epoll_wait(q.ep.v, es.data(), count, ms);
  if (n < 0)
    return -err(errno);
  int got = 0;
  for (int i = 0; i < n; i++) {
    auto &w = *static_cast<Watch *>(es[i].data.ptr);
    auto e = w.note;
    uint64_t ticks = 0;
    int bytes = 0;
    if (e.filter == Timer || (e.filter == User && (e.flags & Clear))) {
      if (read(w.fd.v, &ticks, sizeof ticks) != sizeof ticks) {
        if (errno == EAGAIN)
          continue;
        return -err(errno);
      }
      if (e.filter == Timer)
        e.data = static_cast<int64_t>(ticks);
    } else if (e.filter == Read) {
      if (ioctl(w.fd.v, FIONREAD, &bytes) < 0)
        return -err(errno);
      e.data = bytes;
    } else if (e.filter == Write) {
      int sz = fcntl(w.fd.v, F_GETPIPE_SZ);
      if (sz >= 0) {
        if (ioctl(w.fd.v, FIONREAD, &bytes) < 0)
          return -err(errno);
      } else {
        socklen_t len = sizeof(sz);
        if (getsockopt(w.fd.v, SOL_SOCKET, SO_SNDBUF, &sz, &len) ||
            ioctl(w.fd.v, TIOCOUTQ, &bytes))
          return -45;
      }
      e.data = std::max(0, sz - bytes);
    }
    if (es[i].events & (EPOLLRDHUP | EPOLLHUP))
      e.flags |= 0x8000;
    if (es[i].events & EPOLLERR)
      e.flags |= 0x8000;
    out[got++] = e;
    if (e.flags & One)
      q.watches.erase(Key{e.ident, e.filter});
    else if (e.flags & Dispatch) {
      int rc = enable(q, w, false);
      if (rc)
        return -rc;
    }
  }
  return got;
}
