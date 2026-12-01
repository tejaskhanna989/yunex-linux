#include <cstdint>
#include <cstring>
extern "C" {
extern const unsigned char yx_leaf_text[], yx_leaf_end[], yx_leaf_memcpy[],
    yx_leaf_memmove[], yx_leaf_memset[], yx_leaf_bzero[], yx_leaf_strlen[],
    yx_leaf_memchr[], yx_leaf_strcmp[], yx_leaf_getkey[], yx_leaf_setkey[],
    yx_leaf_memcmp[], yx_leaf_unfair[], yx_leaf_unfair_opts[],
    yx_leaf_unfair_unlock[];
int yx_leaf_image(unsigned char *out, size_t cap, uint16_t *offsets, size_t n) {
  const unsigned char *starts[] = {
      yx_leaf_memcpy,       yx_leaf_memmove, yx_leaf_memset,
      yx_leaf_bzero,        yx_leaf_strlen,  yx_leaf_memchr,
      yx_leaf_strcmp,       yx_leaf_getkey,  yx_leaf_setkey,
      yx_leaf_memcmp,       yx_leaf_unfair,  yx_leaf_unfair_opts,
      yx_leaf_unfair_unlock};
  auto size = uintptr_t(yx_leaf_end) - uintptr_t(yx_leaf_text);
  if (n != sizeof starts / sizeof starts[0] || !size || size > 4096 ||
      size > cap)
    return -1;
  for (size_t i = 0; i < n; i++) {
    auto off = uintptr_t(starts[i]) - uintptr_t(yx_leaf_text);
    if (off >= size)
      return -1;
    offsets[i] = static_cast<uint16_t>(off);
  }
  memcpy(out, yx_leaf_text, size);
  return static_cast<int>(size);
}
}
