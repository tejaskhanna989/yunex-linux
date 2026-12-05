#pragma once
#include <cstdint>
#include <deque>
#include <map>
#include <memory>
#include <optional>
#include <string>
namespace yx::distributed {
using Text = std::optional<std::string>;
struct Notice {
  std::string name;
  Text object;
  std::string plist; // empty means nil; binary plist bytes otherwise
  std::size_t weight() const;
};
struct Delivery {
  int token;
  bool urgent;
  std::shared_ptr<const Notice> payload;
};
class Hub {
  struct Filter {
    Text name, object;
    int behavior;
  };
  struct Box {
    int next = 0;
    bool suspended = false;
    std::map<int, Filter> observers;
    std::deque<Delivery> queue;
  };
  std::map<int, Box> boxes;
  std::size_t used = 0;

public:
  int subscribe(int client, Text name, Text object, int64_t behavior,
                int &token);
  int cancel(int client, int64_t token);
  void suspend(int client, bool yes);
  int post(Notice value, bool urgent);
  std::optional<Delivery> next(int client);
  void leave(int client);
};
} // namespace yx::distributed
