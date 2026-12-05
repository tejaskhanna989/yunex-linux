#include <cerrno>
#include <cstdint>
#include <linux/futex.h>
#include <sys/epoll.h>
#include <sys/syscall.h>
#include <sys/timerfd.h>
#include <time.h>
#include <unistd.h>
// Host-side primitives; these descriptors/pointers are never taken directly
// from a guest. Mach absolute time has a 1:1 nanosecond timebase in this shim.
extern "C" uint64_t yx_absolute_time() {
  timespec t{};
  if (clock_gettime(CLOCK_MONOTONIC, &t))
    return 0;
  return uint64_t(t.tv_sec) * 1000000000 + uint64_t(t.tv_nsec);
}
extern "C" int yx_ulock_wait(uint32_t *word, uint32_t expected,
                             unsigned timeout_us) {
  if (!word || (uintptr_t(word) & 3))
    return EINVAL;
  timespec t{timeout_us / 1000000, long(timeout_us % 1000000) * 1000};
  return syscall(SYS_futex, word, FUTEX_WAIT_PRIVATE, expected,
                 timeout_us ? &t : nullptr, nullptr, 0) == 0
             ? 0
             : errno;
}
extern "C" int yx_ulock_wake(uint32_t *word, bool all) {
  if (!word || (uintptr_t(word) & 3))
    return -EINVAL;
  auto n = syscall(SYS_futex, word, FUTEX_WAKE_PRIVATE, all ? 0x7fffffff : 1,
                   nullptr, nullptr, 0);
  return n < 0 ? -errno : int(n);
}
// Do not claim Apple Seatbelt policy or signature verification. Failure is
// observable by the guest. A filtered instruction worker is NOT Seatbelt.
extern "C" int yx_sandbox_init() { return ENOTSUP; }
