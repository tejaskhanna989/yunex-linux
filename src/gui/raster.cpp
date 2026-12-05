#include <cerrno>
#include <cstddef>
#include <cstdint>
// Cairo ARGB32 (little-endian BGRA) to Tk's X11 PPM surface. Source &
// destination are supervisor-owned buffers, not addresses in the Mac process.
extern "C" int yx_rgb(const uint8_t *src, size_t n, uint32_t w, uint32_t h,
                      size_t stride, uint8_t *dst, size_t cap) {
  if (!src || !dst || !w || !h || w > 4096 || h > 4096 ||
      stride < size_t(w) * 4 || stride > 1 << 18 || n < stride * h ||
      cap < size_t(w) * h * 3)
    return EINVAL;
  for (unsigned y = 0; y < h; ++y) {
    auto s = src + y * stride;
    auto d = dst + size_t(y) * w * 3;
    for (unsigned x = 0; x < w; ++x) {
      d[0] = s[2];
      d[1] = s[1];
      d[2] = s[0];
      s += 4;
      d += 3;
    }
  }
  return 0;
}
