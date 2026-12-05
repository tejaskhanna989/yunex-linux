#pragma once
#include <cstdint>
#include <map>
#include <poll.h>
#include <string>
#include <sys/types.h>
#include <vector>
namespace yx::mach {
// Inline Darwin header on the wire; port names are task-local, so the two
// header names are zero here. The send-once reply endpoint is SCM_RIGHTS.
struct Header {
  uint32_t bits, size, remote, local, voucher;
  int32_t id;
};
static_assert(sizeof(Header) == 24);
constexpr int32_t dictionary_id = 0x595801;
constexpr uint8_t ndr[8] = {0, 0, 0, 0, 1, 0, 0, 0};
class Directory {
  struct Entry {
    std::string name;
    int rx, tx;
  };
  std::vector<Entry> entries;

public:
  Directory();
  ~Directory();
  Directory(const Directory &) = delete;
  int lookup(const std::string &) const;
  void pollset(std::vector<pollfd> &) const;
  void pump(const std::vector<pollfd> &, size_t, const std::map<int, pid_t> &);
};
} // namespace yx::mach
