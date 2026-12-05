// Structural admission precedes execution. All offsets are relative to the
// selected slice. Unknown/unsupported link formats are never patched to zero.
#include <algorithm>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <fcntl.h>
#include <span>
#include <sstream>
#include <stdexcept>
#include <string>
#include <sys/mman.h>
#include <sys/stat.h>
#include <unistd.h>
#include <vector>
namespace {
using U = uint64_t;
using B = std::span<const uint8_t>;
void chk(bool ok, const char *why) {
  if (!ok)
    throw std::runtime_error(why);
}
bool fits(U i, U n, U size) { return i <= size && n <= size - i; }
struct File {
  int fd = -1;
  void *p = MAP_FAILED;
  size_t n = 0;
  ~File() {
    if (p != MAP_FAILED)
      munmap(p, n);
    if (fd >= 0)
      close(fd);
  }
  B openfile(const char *path, U cap) {
    fd = open(path, O_RDONLY | O_CLOEXEC | O_NOFOLLOW | O_NONBLOCK);
    struct stat s{};
    chk(fd >= 0 && !fstat(fd, &s) && S_ISREG(s.st_mode) && s.st_size >= 32 &&
            U(s.st_size) <= cap,
        "not a bounded regular input");
    n = size_t(s.st_size);
    p = mmap(nullptr, n, PROT_READ, MAP_PRIVATE, fd, 0);
    chk(p != MAP_FAILED, "cannot map read-only input");
    return {static_cast<const uint8_t *>(p), n};
  }
};
uint32_t u32(B b, U i, bool be = false) {
  chk(fits(i, 4, b.size()), "truncated integer");
  uint32_t v;
  memcpy(&v, b.data() + i, 4);
  return be ? __builtin_bswap32(v) : v;
}
U u64(B b, U i, bool be = false) {
  chk(fits(i, 8, b.size()), "truncated integer");
  U v;
  memcpy(&v, b.data() + i, 8);
  return be ? __builtin_bswap64(v) : v;
}
std::string quote(const std::string &s) {
  std::string t = "\"";
  for (unsigned char c : s) {
    if (c == '"' || c == '\\')
      t += '\\';
    if (c < 32) {
      char k[8];
      snprintf(k, sizeof k, "\\u%04x", c);
      t += k;
    } else
      t += char(c);
  }
  return t + '"';
}
void nooverlap(std::vector<std::pair<U, U>> &r) {
  std::sort(r.begin(), r.end());
  for (size_t i = 1; i < r.size(); i++)
    chk(r[i - 1].second <= r[i].first, "overlapping extents");
}
std::string names(B c, U n) {
  chk(n < c.size(), "bad command string");
  auto p = c.data() + n;
  auto q = std::find(p, c.data() + c.size(), uint8_t(0));
  chk(q != p && q != c.data() + c.size(), "unterminated command string");
  return std::string(p, q);
}
std::string scan(B file) {
  B b = file;
  U off = 0;
  uint32_t mag = u32(b, 0);
  if (mag != 0xfeedfacf) {
    bool be = mag == 0xbebafeca || mag == 0xbfbafeca;
    bool wide = mag == 0xbfbafeca || mag == 0xcafebabf;
    chk(be || mag == 0xcafebabe || mag == 0xcafebabf,
        "not an Intel Mach-O or fat image");
    auto count = u32(b, 4, be);
    U w = wide ? 32 : 20;
    chk(count > 0 && count <= 64 && fits(8, count * w, b.size()),
        "invalid fat table");
    int found = 0;
    U len = 0;
    std::vector<std::pair<U, U>> ext;
    for (unsigned i = 0; i < count; i++) {
      U j = 8 + i * w;
      U p = wide ? u64(b, j + 8, be) : u32(b, j + 8, be),
        n = wide ? u64(b, j + 16, be) : u32(b, j + 12, be);
      auto align = u32(b, j + (wide ? 24 : 16), be);
      chk(n >= 32 && fits(p, n, b.size()) && p >= 8 + count * w &&
              align <= 30 && !(p % (1ULL << align)),
          "invalid fat slice");
      ext.emplace_back(p, p + n);
      if (u32(b, j, be) == 0x1000007) {
        off = p;
        len = n;
        found++;
      }
    }
    nooverlap(ext);
    chk(found == 1, "requires one x86_64 slice");
    b = file.subspan(off, len);
  }
  chk(u32(b, 0) == 0xfeedfacf && u32(b, 4) == 0x1000007, "not an x86_64 slice");
  auto k = u32(b, 16), n = u32(b, 20);
  chk(k > 0 && k <= 2048 && n <= 1 << 20 && fits(32, n, b.size()),
      "bad command count");
  U at = 32;
  std::ostringstream cs;
  std::vector<std::pair<U, U>> ranges;
  for (unsigned i = 0; i < k; i++) {
    chk(fits(at, 8, 32 + n), "missing load command");
    auto t = u32(b, at), sz = u32(b, at + 4);
    chk(sz >= 8 && !(sz % 8) && fits(at, sz, 32 + n), "bad load command size");
    B c = b.subspan(at, sz);
    at += sz;
    if (i)
      cs << ',';
    cs << "{\"cmd\":" << t;
    if (t == 25) {
      chk(sz >= 72 && 72 + 80ULL * u32(c, 64) == sz, "bad segment sections");
      U va = u64(c, 24), vm = u64(c, 32), fo = u64(c, 40), fs = u64(c, 48);
      chk(fits(fo, fs, b.size()) && fs <= vm && va <= UINT64_MAX - vm,
          "bad segment extent");
      if (vm)
        ranges.emplace_back(va, va + vm);
      auto name = std::string(
          reinterpret_cast<const char *>(c.data() + 8),
          strnlen(reinterpret_cast<const char *>(c.data() + 8), 16));
      cs << ",\"segment\":" << quote(name) << ",\"vmaddr\":" << va
         << ",\"vmsize\":" << vm;
    } else if (t == 12 || t == 0x80000018 || t == 0x8000001f ||
               t == 0x8000001c) {
      auto o = u32(c, 8);
      chk(o >= (t == 0x8000001c ? 12 : 24), "bad install name offset");
      cs << ",\"name\":" << quote(names(c, o));
    } else if (t == 0x80000028) {
      chk(sz == 24 && u64(c, 8) < b.size(), "invalid LC_MAIN");
      cs << ",\"entryoff\":" << u64(c, 8);
    } else if (t == 0x80000034 || t == 0x80000033) {
      auto o = u32(c, 8), z = u32(c, 12);
      chk(sz == 16 && z && fits(o, z, b.size()), "invalid linkedit payload");
      cs << ",\"linkedit_offset\":" << o << ",\"linkedit_bytes\":" << z;
      if (t == 0x80000034) {
        auto d = b.subspan(o, z);
        chk(z >= 28 && u32(d, 0) == 0 && u32(d, 4) < z && u32(d, 8) <= z &&
                u32(d, 12) <= z,
            "invalid fixups header");
        cs << ",\"import_count\":" << u32(d, 16);
      }
    }
    cs << '}';
  }
  chk(at == 32 + n, "command sum mismatch");
  nooverlap(ranges);
  std::ostringstream out;
  out << "{\"cpu\":\"x86_64\",\"slice_offset\":" << off
      << ",\"slice_bytes\":" << b.size() << ",\"commands\":[" << cs.str()
      << "]}";
  return out.str();
}
} // namespace
int inspect(const char *p) {
  try {
    File f;
    auto s = scan(f.openfile(p, 512U << 20));
    puts(s.c_str());
    return 0;
  } catch (const std::exception &e) {
    fprintf(stderr, "yunx-loader: %s\n", e.what());
    return 69;
  }
}
int cache_info(const char *p) {
  try {
    File f;
    auto b = f.openfile(p, 16ULL << 30);
    std::string magic(reinterpret_cast<const char *>(b.data()), 16);
    chk(magic.starts_with("dyld_v1") &&
            magic.find("x86_64") != std::string::npos,
        "not an Intel dyld v1 cache");
    auto off = u32(b, 16), num = u32(b, 20);
    chk(num > 0 && num <= 256 && off >= 32 && fits(off, 32ULL * num, b.size()),
        "invalid mapping table");
    std::vector<std::pair<U, U>> vm;
    for (unsigned i = 0; i < num; i++) {
      U j = off + 32 * i, a = u64(b, j), len = u64(b, j + 8),
        fo = u64(b, j + 16);
      chk(len && !(a % 4096) && !(fo % 4096) && fits(fo, len, b.size()) &&
              a <= UINT64_MAX - len && (u32(b, j + 28) & ~u32(b, j + 24)) == 0,
          "invalid cache mapping");
      vm.emplace_back(a, a + len);
    }
    nooverlap(vm);
    printf("{\"read_only_mappings_inspected\":%u,\"loaded_as_dyld\":false}\n",
           num);
    return 0;
  } catch (const std::exception &e) {
    fprintf(stderr, "yunx-loader: %s\n", e.what());
    return 69;
  }
}
