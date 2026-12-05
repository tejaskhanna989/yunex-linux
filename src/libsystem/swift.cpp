// Serialize x86_64 guest metadata, without installing a host function address
// in guest memory. Eight supervisor gate addresses implement the value actions.
#include <algorithm>
#include <array>
#include <cstdint>
#include <cstring>
struct Table {
  uint64_t gates[8], size, stride;
  uint32_t flags, extra;
};
static_assert(sizeof(Table) == 88);
extern "C" int yx_swift_table(uint32_t size, uint32_t kind,
                              const uint64_t *gates, void *out) {
  if (!out || !gates ||
      !((kind == 1 && (size == 1 || size == 2 || size == 4 || size == 8)) ||
        (kind == 2 && size == 32) || (kind == 3 && size == 8)))
    return 0;
  Table t{};
  std::copy_n(gates, 8, t.gates);
  t.size = t.stride = size;
  t.flags = std::min(size, 8u) - 1;
  if (kind != 1)
    t.flags |= 0x10000u; // non-POD
  if (kind == 2)
    t.flags |= 0x20000u; // cannot store a full Any in inline buffer
  memcpy(out, &t, sizeof t);
  return 1;
}
// For an existential, metadata at +24 distinguishes nil. The value may own
// an indirect allocation even if its first word happens to look like a small
// integer: never memcpy a non-nil existential using its optional-nil witness.
extern "C" int yx_swift_copyable(uint32_t kind, const void *bytes, size_t len) {
  if (!bytes)
    return 0;
  if (kind == 1)
    return len == 1 || len == 2 || len == 4 || len == 8;
  if (kind == 3)
    return len == 8;
  if (kind != 2 || len != 32)
    return 0;
  uint64_t metadata = 0;
  memcpy(&metadata, static_cast<const char *>(bytes) + 24, 8);
  return metadata == 0;
}
// Fixed x86_64 Swift/ObjC class suffix for ContiguousArrayStorage of one
// machine-word object reference. No ABI is inferred for a different generic.
extern "C" int yx_swift_storage_suffix(void *dst, size_t n, uint64_t descriptor,
                                       uint64_t element) {
  if (!dst || n != 48 || !descriptor || !element)
    return 0;
  unsigned char suffix[48]{};
  uint32_t inst = 32, mask = 7, classbytes = 104, point = 16;
  memcpy(suffix + 8, &inst, 4);
  memcpy(suffix + 12, &mask, 2);
  memcpy(suffix + 16, &classbytes, 4);
  memcpy(suffix + 20, &point, 4);
  memcpy(suffix + 24, &descriptor, 8);
  memcpy(suffix + 40, &element, 8);
  memcpy(dst, suffix, 48);
  return 1;
}
extern "C" int yx_swift_tail_count(size_t n, size_t count) {
  return n >= 32 && n <= (1u << 20) && n % 8 == 0 && count <= (n - 32) / 8;
}
