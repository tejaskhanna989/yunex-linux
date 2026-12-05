// One per-login, in-memory bus. Lifetime and authority come from the joined,
// credential-checked Unix connection, never a PID or an object in the packet.
#include "yunx/distributed.hpp"
#include <algorithm>
#include <vector>
namespace yx::distributed {
std::size_t Notice::weight() const {
  return 128 + name.size() + (object ? object->size() : 0) + plist.size();
}
int Hub::subscribe(int c, Text name, Text obj, int64_t behavior, int &token) {
  if (behavior < 1 || behavior > 4)
    return 22;
  auto &b = boxes[c];
  if (b.observers.size() >= 128 || b.next >= 1000000)
    return 28;
  token = ++b.next;
  b.observers.emplace(token,
                      Filter{std::move(name), std::move(obj), int(behavior)});
  return 0;
}
int Hub::cancel(int c, int64_t token) {
  auto it = boxes.find(c);
  if (it == boxes.end() || token < 1 || token > it->second.next ||
      !it->second.observers.erase(int(token)))
    return 2;
  std::erase_if(it->second.queue, [&](const Delivery &d) {
    if (d.token != token)
      return false;
    used -= d.payload->weight();
    return true;
  });
  return 0;
}
void Hub::suspend(int c, bool yes) { boxes[c].suspended = yes; }
int Hub::post(Notice value, bool immediate) {
  struct Action {
    Box *box;
    int token;
    bool urgent;
    Delivery *replace;
  };
  std::vector<Action> actions;
  auto estimate = used;
  // Admission is atomic: a full subscriber does not cause a partial fanout or
  // unbounded memory growth. The daemon serializes requests in its poll loop.
  for (auto &[_, b] : boxes) {
    auto count = b.queue.size();
    for (const auto &[tok, f] : b.observers) {
      if ((f.name && *f.name != value.name) ||
          (f.object && f.object != value.object))
        continue;
      bool urgent = immediate || f.behavior == 4;
      if (b.suspended && !urgent && f.behavior == 1)
        continue;
      Delivery *replace = nullptr;
      if (b.suspended && !urgent && f.behavior == 2) {
        auto i = std::find_if(b.queue.begin(), b.queue.end(),
                              [&](const Delivery &d) {
                                return !d.urgent && d.token == tok &&
                                       d.payload->name == value.name &&
                                       d.payload->object == value.object;
                              });
        if (i != b.queue.end())
          replace = &*i;
      }
      if (replace)
        estimate -= replace->payload->weight();
      else if (++count > 128)
        return 28;
      estimate += value.weight();
      actions.push_back({&b, tok, urgent, replace});
    }
  }
  if (estimate > 4 * 1024 * 1024)
    return 28;
  auto msg = std::make_shared<const Notice>(std::move(value));
  for (auto a : actions) {
    if (a.replace)
      a.replace->payload = msg;
    else
      a.box->queue.push_back({a.token, a.urgent, msg});
  }
  used = estimate;
  return 0;
}
std::optional<Delivery> Hub::next(int c) {
  auto it = boxes.find(c);
  if (it == boxes.end())
    return {};
  auto &b = it->second;
  auto d = std::find_if(b.queue.begin(), b.queue.end(), [&](const Delivery &v) {
    return !b.suspended || v.urgent;
  });
  if (d == b.queue.end())
    return {};
  Delivery result = *d;
  used -= d->payload->weight();
  b.queue.erase(d);
  return result;
}
void Hub::leave(int c) {
  auto it = boxes.find(c);
  if (it == boxes.end())
    return;
  for (const auto &d : it->second.queue)
    used -= d.payload->weight();
  boxes.erase(it);
}
} // namespace yx::distributed
