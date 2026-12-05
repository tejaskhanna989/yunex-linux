// One deterministic preferred language from LC_ALL, LC_MESSAGES or LANG.
// Do not pass a host locale object (or an environment pointer) into a guest.
#include <algorithm>
#include <cstdlib>
#include <cstring>
#include <string>
#include <string_view>
extern "C" size_t yx_language(char *out, size_t cap) {
  const char *raw = nullptr;
  for (auto key : {"LC_ALL", "LC_MESSAGES", "LANG"}) {
    auto p = getenv(key);
    if (p && *p) {
      raw = p;
      break;
    }
  }
  std::string result = "en-US";
  if (raw && strnlen(raw, 96) < 96) {
    std::string_view name(raw);
    name = name.substr(0, name.find_first_of(".@"));
    auto sep = name.find_first_of("_-");
    auto a = name.substr(0, sep);
    auto b = sep == name.npos ? std::string_view() : name.substr(sep + 1);
    auto letters = [](auto v) {
      return std::all_of(v.begin(), v.end(), [](char c) {
        return (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z');
      });
    };
    if ((a.size() == 2 || a.size() == 3) && letters(a) &&
        (sep == name.npos || (b.size() == 2 && letters(b)))) {
      result = a;
      for (auto &c : result)
        c = char(c | 32);
      if (!b.empty()) {
        result += '-';
        for (char c : b)
          result += char(c & ~32);
      }
    }
  }
  if (!out || cap <= result.size())
    return 0;
  memcpy(out, result.c_str(), result.size() + 1);
  return result.size();
}

// Only the supervisor's bounded, copied bytes enter libc. Return an offset,
// never a host pointer; a dedicated C locale leaves the host locale untouched.
#include <cerrno>
#include <locale.h>
extern "C" int yx_parse_double(const char *s, size_t n, double *out,
                               size_t *used) {
  if (!s || !out || !used || n > 65536 || strnlen(s, n + 1) != n)
    return -1;
  static locale_t classic = newlocale(LC_NUMERIC_MASK, "C", nullptr);
  if (!classic)
    return -1;
  char *end = nullptr;
  errno = 0;
  *out = strtod_l(s, &end, classic);
  *used = static_cast<size_t>(end - s);
  return errno == ERANGE ? 34 : 0;
}
