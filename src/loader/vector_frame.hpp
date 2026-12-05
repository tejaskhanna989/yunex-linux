#pragma once
// Linux x86-64 signal ABI, standard (uncompacted) XSAVE layout. Transfer only
// vector register DATA. Never import guest-supplied component offsets, sizes,
// PKRU, supervisor state, or an arbitrary XSAVE header into sigreturn.
#include <array>
#include <cpuid.h>
#include <cstdint>
#include <cstring>
namespace vec {
using U = uint64_t;
struct Extra {
  U live;
  unsigned char lanes[1856];
};
struct Part {
  unsigned bit, size, wire, offset;
};
struct Layout {
  std::array<Part, 4> parts{
      {{2, 256, 0, 0}, {5, 64, 256, 0}, {6, 512, 320, 0}, {7, 1024, 832, 0}}};
  U capable = 0;
  bool init() {
    unsigned a, b, c, d;
    if (!__get_cpuid(1, &a, &b, &c, &d) || !(c & bit_OSXSAVE) || !(c & bit_AVX))
      return true;
    asm volatile("xgetbv" : "=a"(a), "=d"(d) : "c"(0));
    U enabled = (U(d) << 32) | a;
    if ((enabled & 6) != 6)
      return true;
    for (auto &p : parts) {
      if (!(enabled & (U(1) << p.bit)))
        continue;
      if (!__get_cpuid_count(13, p.bit, &a, &b, &c, &d) || a != p.size ||
          b < 576 || b > 65536 - p.size || (c & 1))
        return false;
      p.offset = b;
      capable |= U(1) << p.bit;
    }
    return true;
  }
};
template <class T> inline T load(const unsigned char *p) {
  T v;
  std::memcpy(&v, p, sizeof v);
  return v;
}
struct View {
  unsigned char *area{};
  U allowed{}, features{}, live{};
  bool open(unsigned char *fp, size_t room, const Layout &l) {
    if (room < 512)
      return false;
    if (load<unsigned>(fp + 464) != 0x46505853U)
      return l.capable == 0;
    auto ext = load<unsigned>(fp + 468), size = load<unsigned>(fp + 480);
    if (ext < 580 || ext > room || size < 576 || size > ext - 4 ||
        load<unsigned>(fp + ext - 4) != 0x46505845U || load<U>(fp + 520) != 0)
      return false;
    area = fp;
    features = load<U>(fp + 472);
    allowed = features & l.capable;
    if (allowed != l.capable)
      return false;
    for (auto p : l.parts)
      if ((allowed & (U(1) << p.bit)) && p.offset + p.size > size)
        return false;
    live = load<U>(fp + 512) & allowed;
    return true;
  }
  void save(const Layout &l, Extra &e) const {
    e.live = live;
    for (auto p : l.parts)
      if (live & (U(1) << p.bit))
        std::memcpy(e.lanes + p.wire, area + p.offset, p.size);
  }
  bool restore(const Layout &l, const Extra &e) {
    if (e.live & ~allowed)
      return false;
    if (!area)
      return true;
    for (auto p : l.parts)
      if (e.live & (U(1) << p.bit))
        std::memcpy(area + p.offset, e.lanes + p.wire, p.size);
    // Clear inactive lanes via architectural initial state. Mark supplied
    // legacy FP/XMM bytes present, including when resuming into a fresh worker
    // frame.
    U bv = (load<U>(area + 512) & ~allowed) | e.live | (features & 3);
    std::memcpy(area + 512, &bv, sizeof bv);
    return true;
  }
};
} // namespace vec
