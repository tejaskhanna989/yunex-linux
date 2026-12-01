// Public ABI offsets: xnu-8020.140.41/osfmk/i386/cpu_capabilities.h.
// Data, not Apple code. Restrict advertised SIMD to the state YunX preserves.
#include <algorithm>
#include <array>
#include <bit>
#include <cerrno>
#include <cpuid.h>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <sched.h>
#include <set>
#include <time.h>
#include <unistd.h>
#include <x86intrin.h>
namespace {
using U = uint64_t;
U now() {
  timespec ts{};
  clock_gettime(CLOCK_MONOTONIC, &ts);
  return U(ts.tv_sec) * 1000000000 + ts.tv_nsec;
}
struct Sample {
  U ns, tsc, width;
};
Sample capture() {
  Sample best{0, 0, UINT64_MAX};
  for (int i = 0; i < 8; i++) {
    U a = now();
    _mm_lfence();
    U tick = __rdtsc();
    _mm_lfence();
    U b = now();
    if (b >= a && b - a < best.width)
      best = {a + (b - a) / 2, tick, b - a};
  }
  return best;
}
int topology(int cpu, const char *name) {
  char file[160];
  snprintf(file, sizeof file, "/sys/devices/system/cpu/cpu%d/topology/%s", cpu,
           name);
  auto *f = fopen(file, "re");
  int v = -1;
  if (f) {
    if (fscanf(f, "%d", &v) != 1)
      v = -1;
    fclose(f);
  }
  return v;
}
} // namespace
extern "C" int yx_commpage(unsigned char *out, size_t size) {
  try {
    if (size != 4096 || sysconf(_SC_PAGESIZE) != 4096)
      return EINVAL;
    cpu_set_t cpus;
    CPU_ZERO(&cpus);
    if (sched_getaffinity(0, sizeof cpus, &cpus))
      return errno;
    unsigned n = static_cast<unsigned>(std::clamp(CPU_COUNT(&cpus), 1, 255));
    std::set<std::pair<int, int>> cores;
    for (int i = 0; i < CPU_SETSIZE; i++)
      if (CPU_ISSET(i, &cpus)) {
        int pkg = topology(i, "physical_package_id"),
            id = topology(i, "core_id");
        if (pkg != -1 && id != -1)
          cores.emplace(pkg, id);
      }
    std::memset(out, 0, size);
    std::memcpy(out, "commpage 64-bit", 15);
    auto put = [out]<class T>(size_t off, T val) {
      std::memcpy(out + off, &val, sizeof val);
    };
    unsigned a, b, c, d;
    if (!__get_cpuid(1, &a, &b, &c, &d))
      return ENOTSUP;
    auto line = std::clamp<long>(sysconf(_SC_LEVEL1_DCACHE_LINESIZE), 0, 1024);
    uint64_t caps = (n << 16) | 0x200 | (n == 1 ? 0x8000 : 0) |
                    (line == 64    ? 32
                     : line == 32  ? 16
                     : line == 128 ? 64
                                   : 0);
    if (d & bit_MMX)
      caps |= 1;
    if (d & bit_SSE)
      caps |= 2;
    if (d & bit_SSE2)
      caps |= 4;
    if (c & bit_SSE3)
      caps |= 8;
    if (c & bit_SSSE3)
      caps |= 0x100;
    if (c & bit_SSE4_1)
      caps |= 0x400;
    if (c & bit_SSE4_2)
      caps |= 0x800;
    put(0x10, caps);
    put(0x1e, uint16_t(14));
    put(0x20, uint32_t(caps));
    put(0x26, uint16_t(line));
    out[0x34] = out[0x36] = static_cast<uint8_t>(n);
    out[0x35] = static_cast<uint8_t>(std::min<size_t>(255, cores.size()));
    out[0x4d] = out[0x4e] = 12;
    long pr = sysconf(_SC_PHYS_PAGES);
    if (pr > 0)
      put(0x38, uint64_t(pr) * 4096);
    // The generation remains zero on machines without a suitable invariant
    // TSC. There the clock import, not the commpage fast path, is needed.
    if (!__get_cpuid(0x80000007U, &a, &b, &c, &d) || !(d & (1U << 8)))
      return 0;
    double hz = 0;
    if (__get_cpuid(0x15, &a, &b, &c, &d) && a && b && c)
      hz = double(c) * b / a;
    auto t = capture();
    if (!hz) {
      timespec ts{0, 24000000};
      while (nanosleep(&ts, &ts) < 0 && errno == EINTR) {
      }
      auto b2 = capture();
      if (b2.ns <= t.ns || b2.tsc <= t.tsc ||
          std::max(b2.width, t.width) > 50000)
        return 0;
      hz = 1e9 * double(b2.tsc - t.tsc) / double(b2.ns - t.ns);
      t = b2;
    }
    if (hz <= 1e9 || hz >= 1e10 || t.width > 50000)
      return 0;
    put(0x50, t.tsc);
    put(0x58, uint32_t((4294967296.0 * 1e9) / hz));
    put(0x5c, uint32_t(0));
    put(0x60, t.ns);
    put(0x68, uint32_t(1));
    return 0;
  } catch (...) {
    return ENOMEM;
  }
}
