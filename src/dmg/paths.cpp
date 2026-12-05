#include "yunx/session.hpp"
#include <cstdlib>
#include <pwd.h>
#include <stdexcept>
#include <sys/stat.h>
#include <sys/types.h>
#include <unistd.h>
namespace fs = std::filesystem;
namespace yx {
static void owned(const fs::path &p) {
  struct stat s{};
  if (!p.is_absolute() || lstat(p.c_str(), &s) || !S_ISDIR(s.st_mode) ||
      s.st_uid != getuid() || (s.st_mode & 077))
    throw std::runtime_error("Need private, user-owned directory (0700): " +
                             p.string());
}
void private_dir(const fs::path &p) {
  if (mkdir(p.c_str(), 0700) && errno != EEXIST)
    throw std::runtime_error("Cannot create " + p.string());
  owned(p);
}
fs::path runtime() {
  auto e = getenv("XDG_RUNTIME_DIR");
  if (!e || !*e)
    throw std::runtime_error(
        "Set XDG_RUNTIME_DIR to a private session directory");
  fs::path p = e;
  owned(p);
  p /= "yunx";
  private_dir(p);
  return p;
}
fs::path prefix() {
  auto home = getenv("HOME");
  auto e = getenv("XDG_DATA_HOME");
  if (!home)
    throw std::runtime_error("HOME missing");
  fs::path base = e && *e ? fs::path(e) : fs::path(home) / ".local/share";
  if (!base.is_absolute())
    throw std::runtime_error("XDG_DATA_HOME must be absolute");
  fs::create_directories(base);
  auto p = base / "yunx";
  private_dir(p);
  p /= "prefix";
  private_dir(p);
  for (auto sub :
       {"Applications", "Library", "Library/Preferences", "Users", "tmp"})
    private_dir(p / sub);
  auto pw = getpwuid(getuid());
  if (!pw)
    throw std::runtime_error("Unknown current user");
  std::string u = pw->pw_name;
  if (u.empty() || u == "." || u == ".." || u.find('/') != u.npos)
    throw std::runtime_error("Invalid user name");
  auto usr = p / "Users" / u;
  private_dir(usr);
  private_dir(usr / "Library");
  private_dir(usr / "Library/Application Support");
  return p;
}
} // namespace yx
