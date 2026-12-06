// Small typed session RPC, not Apple's serialized XPC ABI. All persistent
// values are bound SQL parameters in a private prefix, never host key paths.
#include "yunx/services.hpp"
#include "yunx/distributed.hpp"
#include <algorithm>
#include <array>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <map>
#include <memory>
#include <sqlite3.h>
#include <stdexcept>
#include <string_view>
namespace yx::svc {
namespace {
struct Value {
  unsigned char kind;
  std::string bytes;
};
using Dict = std::map<std::string, Value>;
using View = std::string_view;
Value integer(int64_t n) {
  return {2, std::string(reinterpret_cast<const char *>(&n), 8)};
}
int64_t number(const Dict &d, const char *k) {
  auto &v = d.at(k);
  if (v.kind != 2 || v.bytes.size() != 8)
    throw std::invalid_argument("integer");
  int64_t x;
  memcpy(&x, v.bytes.data(), 8);
  return x;
}
const std::string &str(const Dict &d, const char *k) {
  auto &v = d.at(k);
  if (v.kind || v.bytes.empty() || v.bytes.size() > 512 ||
      std::any_of(v.bytes.begin(), v.bytes.end(),
                  [](unsigned char c) { return c < 32 || c == 127; }))
    throw std::invalid_argument("string");
  return v.bytes;
}
const std::string &notice_text(const Dict &d, const char *key) {
  const auto &v = d.at(key);
  const auto &s = v.bytes;
  if (v.kind || s.size() > 512)
    throw std::invalid_argument("notice text");
  for (size_t i = 0; i < s.size();) {
    unsigned c = static_cast<unsigned char>(s[i++]);
    if (c < 128)
      continue;
    unsigned tail = c >= 0xc2 && c <= 0xdf   ? 1
                    : c >= 0xe0 && c <= 0xef ? 2
                    : c >= 0xf0 && c <= 0xf4 ? 3
                                             : 0;
    if (!tail || tail > s.size() - i)
      throw std::invalid_argument("UTF-8");
    unsigned cp = c & ((1u << (6 - tail)) - 1);
    for (unsigned j = 0; j < tail; j++) {
      unsigned t = static_cast<unsigned char>(s[i++]);
      if ((t & 0xc0) != 0x80)
        throw std::invalid_argument("UTF-8");
      cp = (cp << 6) | (t & 63);
    }
    if ((tail == 2 && cp < 0x800) || (tail == 3 && cp < 0x10000) ||
        (cp >= 0xd800 && cp <= 0xdfff) || cp > 0x10ffff)
      throw std::invalid_argument("UTF-8");
  }
  return s;
}
Dict decode(View b) {
  if (b.empty() || b.size() > 32767)
    throw std::invalid_argument("size");
  size_t pos = 1, count = (unsigned char)b[0];
  if (count > 24)
    throw std::invalid_argument("count");
  Dict d;
  for (size_t i = 0; i < count; i++) {
    if (pos + 4 > b.size())
      throw std::invalid_argument("header");
    unsigned key = (unsigned char)b[pos], type = (unsigned char)b[pos + 1];
    uint16_t len;
    memcpy(&len, b.data() + pos + 2, 2);
    pos += 4;
    if (!key || key > 48 || pos + key + len > b.size() || type > 2 ||
        (type == 2 && len != 8))
      throw std::invalid_argument("extent");
    auto k = b.substr(pos, key);
    pos += key;
    auto val = b.substr(pos, len);
    pos += len;
    if (!d.emplace(std::string(k), Value{(unsigned char)type, std::string(val)})
             .second)
      throw std::invalid_argument("duplicate key");
  }
  if (pos != b.size())
    throw std::invalid_argument("trailing data");
  return d;
}
std::string encode(Dict d, int code) {
  d["code"] = integer(code);
  std::string b(1, static_cast<char>(d.size()));
  for (const auto &[k, v] : d) {
    auto n = static_cast<uint16_t>(v.bytes.size());
    b.push_back(static_cast<char>(k.size()));
    b.push_back(static_cast<char>(v.kind));
    b.append(reinterpret_cast<const char *>(&n), 2);
    b += k;
    b += v.bytes;
  }
  return b;
}
struct Sub {
  std::string name;
  uint64_t seen;
};
distributed::Hub notices;
struct Session {
  std::string domain;
  int next = 0;
  std::map<int, Sub> subs;
};
std::map<int, Session> sessions;
std::map<std::string, uint64_t> posts;
std::unique_ptr<sqlite3, decltype(&sqlite3_close)> db{nullptr, sqlite3_close};
struct Sql {
  sqlite3_stmt *s = nullptr;
  explicit Sql(const char *sql) {
    if (sqlite3_prepare_v2(db.get(), sql, -1, &s, nullptr) != SQLITE_OK)
      throw std::runtime_error("statement");
  }
  ~Sql() { sqlite3_finalize(s); }
  void txt(int i, const std::string &v) {
    if (sqlite3_bind_text(s, i, v.c_str(), static_cast<int>(v.size()),
                          SQLITE_TRANSIENT) != SQLITE_OK)
      throw std::runtime_error("bind");
  }
};
void exec(const char *s) {
  if (sqlite3_exec(db.get(), s, nullptr, nullptr, nullptr) != SQLITE_OK)
    throw std::runtime_error("preference store");
}
} // namespace
void init(const std::filesystem::path &p) {
  sqlite3 *d = nullptr;
  auto f = p / "Library/Preferences/yunx-session.sqlite3";
  int r = sqlite3_open_v2(f.c_str(), &d,
                          SQLITE_OPEN_READWRITE | SQLITE_OPEN_CREATE |
                              SQLITE_OPEN_NOFOLLOW | SQLITE_OPEN_PRIVATECACHE,
                          nullptr);
  db.reset(d);
  if (r != SQLITE_OK)
    throw std::runtime_error("cannot open private settings");
  exec("PRAGMA trusted_schema=OFF; PRAGMA max_page_count=2048; CREATE TABLE IF "
       "NOT EXISTS prefs(domain TEXT NOT NULL,k TEXT NOT NULL,v BLOB NOT NULL, "
       "PRIMARY KEY(domain,k)) WITHOUT ROWID; CREATE TABLE IF NOT EXISTS "
       "host_prefs(domain TEXT NOT NULL,k TEXT NOT NULL,v BLOB NOT NULL, "
       "PRIMARY KEY(domain,k)) WITHOUT ROWID; CREATE TABLE IF NOT EXISTS "
       "suite_prefs(owner TEXT NOT NULL,domain TEXT NOT NULL,host TEXT NOT NULL, "
       "k TEXT NOT NULL,v BLOB NOT NULL, PRIMARY KEY(owner,domain,host,k)) WITHOUT ROWID;");
}
void leave(int fd) {
  notices.leave(fd);
  sessions.erase(fd);
}
bool joined(int fd) { return sessions.contains(fd); }
static std::string run(int fd, pid_t peer, const char *data, size_t n,
                       const std::string *bound) {
  try {
    auto d = decode({data, n});
    if (bound) {
      if (d.contains("service") || !joined(fd) || str(d, "op") == "join")
        return encode({}, 1);
      d.emplace("service", Value{0, *bound});
    }
    const auto &svc = str(d, "service"), &op = str(d, "op");
    Dict reply;
    auto finish = [&](int code) {
      fprintf(stderr,
              "yunxd pid=%d dictionary=%.80s operation=%.32s status=%d\n",
              int(peer), svc.c_str(), op.c_str(), code);
      return encode(reply, code);
    };
    if (svc == "com.apple.runningboardd" && op == "join") {
      auto domain = str(d, "domain");
      if (domain.size() > 255 ||
          !std::all_of(domain.begin(), domain.end(), [](unsigned char c) {
            return (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') ||
                   (c >= '0' && c <= '9') || c == '.' || c == '-' || c == '_';
          }))
        return finish(22);
      if (sessions.contains(fd))
        return finish(17);
      sessions[fd].domain = domain;
      reply["pid"] = integer(peer);
      return finish(0);
    }
    if (!sessions.contains(fd))
      return finish(1);
    auto &ss = sessions.at(fd);
    if (svc == "com.apple.runningboardd" && op == "instances") {
      int count = 0;
      for (const auto &[k, v] : sessions)
        if (v.domain == ss.domain)
          ++count;
      reply["count"] = integer(count);
      return finish(0);
    }
    if (op == "ping" &&
        (svc == "com.apple.cfprefsd.xpc.agent" ||
         svc == "com.apple.system.notification_center" ||
         svc == "org.yunx.distributed-notifications" ||
         svc == "com.apple.runningboardd" || svc == "com.apple.securityd")) {
      reply["protocol"] = integer(1);
      return finish(0);
    }
    if (svc == "com.apple.securityd" && op == "item.match") {
      reply["osstatus"] = integer(-25300);
      return finish(0);
    } // empty virtual keychain
    if (svc == "com.apple.securityd" && op == "authorize") {
      reply["osstatus"] = integer(-60005);
      return finish(0);
    } // never host authorization
    if (svc == "org.yunx.distributed-notifications") {
      const auto optional = [&](const char *field) -> distributed::Text {
        return d.contains(field) ? distributed::Text(notice_text(d, field))
                                 : std::nullopt;
      };
      if (op == "subscribe") {
        int token = 0;
        int rc = notices.subscribe(fd, optional("name"), optional("object"),
                                   number(d, "behavior"), token);
        if (!rc)
          reply["token"] = integer(token);
        return finish(rc);
      }
      if (op == "cancel")
        return finish(notices.cancel(fd, number(d, "token")));
      if (op == "suspend") {
        auto yes = number(d, "value");
        if (yes != 0 && yes != 1)
          return finish(22);
        notices.suspend(fd, yes);
        return finish(0);
      }
      if (op == "post") {
        std::string bytes;
        if (d.contains("plist")) {
          const auto &v = d.at("plist");
          if (v.kind != 1 || v.bytes.size() > 16384 ||
              !v.bytes.starts_with("bplist00"))
            return finish(22);
          bytes = v.bytes;
        }
        auto immediate = number(d, "immediate");
        if (immediate != 0 && immediate != 1)
          return finish(22);
        return finish(notices.post(
            {notice_text(d, "name"), optional("object"), std::move(bytes)},
            immediate));
      }
      if (op == "next") {
        auto msg = notices.next(fd);
        if (!msg)
          return encode({}, 2); // avoid per-frame idle log spam
        reply["token"] = integer(msg->token);
        reply["name"] = {0, msg->payload->name};
        if (msg->payload->object)
          reply["object"] = {0, *msg->payload->object};
        if (!msg->payload->plist.empty())
          reply["plist"] = {1, msg->payload->plist};
        return finish(0);
      }
      return finish(45);
    }
    if (svc == "com.apple.cfprefsd.xpc.agent") {
      auto domain = str(d, "domain"), key = str(d, "key");
      const bool suite = d.contains("private_suite") && number(d, "private_suite") == 1;
      if (d.contains("private_suite") && number(d, "private_suite") != 1)
        return finish(22);
      if (domain != ss.domain && !suite &&
          !(domain == "com.apple.universalaccess" && op == "get"))
        return finish(1);
      if (suite && (domain.empty() || domain.size() > 255 ||
          !std::all_of(domain.begin(), domain.end(), [](unsigned char c) {
            return (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') ||
                   (c >= '0' && c <= '9') || c == '.' || c == '-' || c == '_';
          })))
        return finish(22);
      const auto host = d.contains("host") ? str(d, "host") : "any";
      if (host != "any" && host != "current" &&
          !(suite && (host == "any_user_any" || host == "any_user_current")))
        return finish(22);
      if (host == "current" && domain != ss.domain && !suite)
        return finish(1);
      if (suite) {
        if (op != "get" && op != "set" && op != "delete") return finish(45);
        bool set = op == "set";
        Sql s(op == "get" ? "SELECT v FROM suite_prefs WHERE owner=? AND domain=? AND host=? AND k=?"
              : set ? "INSERT OR REPLACE INTO suite_prefs(owner,domain,host,k,v) VALUES(?,?,?,?,?)"
                    : "DELETE FROM suite_prefs WHERE owner=? AND domain=? AND host=? AND k=?");
        s.txt(1, ss.domain); s.txt(2, domain); s.txt(3, host); s.txt(4, key);
        if (set) {
          const auto &v = d.at("value");
          if (v.kind != 1 || v.bytes.empty() || v.bytes.size() > 16384) return finish(22);
          if (sqlite3_bind_blob(s.s, 5, v.bytes.data(), int(v.bytes.size()), SQLITE_TRANSIENT) != SQLITE_OK) return finish(5);
        }
        int rc = sqlite3_step(s.s);
        if (op != "get") return finish(rc == SQLITE_DONE ? 0 : 5);
        if (rc == SQLITE_DONE) return finish(2);
        if (rc != SQLITE_ROW) return finish(5);
        int len = sqlite3_column_bytes(s.s, 0);
        if (len < 1 || len > 16384) return finish(5);
        reply["value"] = {1, std::string(static_cast<const char *>(sqlite3_column_blob(s.s, 0)), static_cast<size_t>(len))};
        return finish(0);
      }
      if (op == "get") {
        Sql s(host == "current" ? "SELECT v FROM host_prefs WHERE domain=? AND k=?"
                                : "SELECT v FROM prefs WHERE domain=? AND k=?");
        s.txt(1, domain);
        s.txt(2, key);
        int rc = sqlite3_step(s.s);
        if (rc == SQLITE_DONE)
          return finish(2);
        if (rc != SQLITE_ROW)
          return finish(5);
        int len = sqlite3_column_bytes(s.s, 0);
        if (len < 1 || len > 16384)
          return finish(5);
        reply["value"] = {1, std::string(static_cast<const char *>(
                                             sqlite3_column_blob(s.s, 0)),
                                         static_cast<size_t>(len))};
        return finish(0);
      }
      if (op == "set" || op == "delete") {
        auto set = op == "set";
        Sql s(host == "current"
                  ? (set ? "INSERT OR REPLACE INTO host_prefs(domain,k,v) VALUES(?,?,?)"
                         : "DELETE FROM host_prefs WHERE domain=? AND k=?")
                  : (set ? "INSERT OR REPLACE INTO prefs(domain,k,v) VALUES(?,?,?)"
                         : "DELETE FROM prefs WHERE domain=? AND k=?"));
        s.txt(1, domain);
        s.txt(2, key);
        if (set) {
          auto &v = d.at("value");
          if (v.kind != 1 || v.bytes.empty() || v.bytes.size() > 16384)
            return finish(22);
          if (sqlite3_bind_blob(s.s, 3, v.bytes.data(), int(v.bytes.size()),
                                SQLITE_TRANSIENT) != SQLITE_OK)
            return finish(5);
        }
        return finish(sqlite3_step(s.s) == SQLITE_DONE ? 0 : 5);
      }
      return finish(45);
    }
    if (svc == "com.apple.system.notification_center") {
      if (op == "register" || op == "post") {
        auto name = str(d, "name");
        if (!posts.contains(name) && posts.size() >= 4096)
          return finish(28);
        auto &gen = posts[name];
        if (op == "post") {
          ++gen;
          return finish(0);
        }
        if (ss.next >= 65536 || ss.subs.size() >= 256)
          return finish(28);
        int token = ++ss.next;
        ss.subs[token] = {name, gen - 1};
        reply["token"] = integer(token);
        return finish(0);
      }
      auto id = number(d, "token");
      if (id < 1 || id > ss.next || !ss.subs.contains(int(id)))
        return finish(2);
      auto &sub = ss.subs[int(id)];
      if (op == "check") {
        auto now = posts[sub.name];
        reply["changed"] = integer(now != sub.seen);
        sub.seen = now;
        return finish(0);
      }
      if (op == "cancel") {
        ss.subs.erase(int(id));
        return finish(0);
      }
      return finish(45);
    }
    // No signature verifier or Seatbelt policy server. Fail explicitly.
    if (svc == "com.apple.securityd" || svc == "com.apple.syspolicyd")
      return finish(45);
    return finish(45);
  } catch (const std::out_of_range &) {
    return encode({}, 22);
  } catch (const std::invalid_argument &) {
    return encode({}, 22);
  } catch (...) {
    return encode({}, 5);
  }
}
std::string dispatch(int fd, pid_t pid, const char *buf, size_t n) {
  return run(fd, pid, buf, n, nullptr);
}
std::string dispatch_port(int fd, pid_t pid, const std::string &endpoint,
                          const char *buf, size_t n) {
  return run(fd, pid, buf, n, &endpoint);
}
} // namespace yx::svc
