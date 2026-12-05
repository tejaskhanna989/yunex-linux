// Policies shared with the supervisor. These functions operate on bounds and
// copies of immutable metadata, never on a pointer into a guest address space.
#include <cstdint>
#include <cstring>
#include <string_view>
extern "C" int yx_platform(uint32_t p, uint32_t kind) {
  return (kind == 2 || kind == 6) && (p == 1 || p == 6);
}
extern "C" int yx_image_extent(uint64_t base, uint64_t size, uint64_t at,
                               uint64_t n) {
  return at >= base && at - base <= size && n <= size - (at - base);
}
// Layouts for which the shim knows the exact x86_64 value representation. No
// resilient/generic guesses: raw symbolic references are context-relative.
extern "C" int yx_swift_layout(const char *p, size_t len, uint32_t *layout) {
  if (!p || !layout || len == 0 || len > 512)
    return 0;
  std::string_view n(p, len);
  uint32_t sz = 0, kind = 0;
  if (n == "ypSg") {
    sz = 32;
    kind = 2;
  } // Optional<Any>, nil witness only
  else if (n == "Si" || n == "Su" || n == "Sd") {
    sz = 8;
    kind = 1;
  } else if (n == "Sf" || n == "s5Int32V" || n == "s6UInt32V") {
    sz = 4;
    kind = 1;
  } else if (n == "s5Int16V" || n == "s6UInt16V") {
    sz = 2;
    kind = 1;
  } else if (n == "Sb" || n == "s4Int8V" || n == "s5UInt8V") {
    sz = 1;
    kind = 1;
  } else
    return 0;
  layout[0] = sz;
  layout[1] = kind;
  return 1;
}
// Normalize a concatenation of @loader_path/@executable_path with a literal
// tail. Never consult realpath(), cwd, a host symlink or a search-path env var.
#include <string>
#include <vector>
extern "C" int yx_bundle_path(const char *path, char *out, size_t cap,
                              bool directory) {
  if (!path || !out || !cap || strnlen(path, 4096) >= 4096)
    return 0;
  std::string_view text(path);
  if (!text.starts_with("Contents/") && text != "Contents")
    return 0;
  std::vector<std::string_view> parts;
  while (!text.empty()) {
    auto i = text.find('/');
    auto p = text.substr(0, i);
    if (p == "..") {
      if (parts.size() <= 1)
        return 0;
      parts.pop_back();
    } else if (!p.empty() && p != ".") {
      if (p.size() > 255 || parts.size() >= 256)
        return 0;
      parts.push_back(p);
    }
    if (i == text.npos)
      break;
    text.remove_prefix(i + 1);
  }
  if (parts.empty() || (!directory && parts.size() == 1))
    return 0;
  size_t pos = 0;
  for (auto p : parts) {
    if (pos + p.size() + 1 + (pos ? 1 : 0) > cap)
      return 0;
    if (pos)
      out[pos++] = '/';
    memcpy(out + pos, p.data(), p.size());
    pos += p.size();
  }
  out[pos] = 0;
  return 1;
}
