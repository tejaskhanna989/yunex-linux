#include "yunx/session.hpp"
#include <array>
#include <cstdio>
#include <cstdlib>
#include <string>
#include <sys/stat.h>
#include <unistd.h>
#include <vector>
namespace fs = std::filesystem;
int main(int argc, char **argv) {
  try {
    if (!getuid())
      throw std::runtime_error("Use a normal desktop account, not root");
    umask(0077);
    auto dir = fs::canonical("/proc/self/exe").parent_path();
    auto service = dir / "runtime/run.py";
    if (!fs::is_regular_file(service))
      service = dir / "../share/yunx/runtime/run.py";
    if (!fs::is_regular_file(service))
      throw std::runtime_error("Missing YunX runtime next to installation");
    auto script = fs::canonical(service).string();
    const bool help = argc > 1 && (std::string_view(argv[1]) == "--help" ||
                                   std::string_view(argv[1]) == "-h" ||
                                   std::string_view(argv[1]) == "--version");
    if (!help) {
      yx::private_dir(yx::runtime() / "mounts");
      auto pf = yx::prefix();
      setenv("YUNX_PREFIX", pf.c_str(), 1);
    }
    setenv("YUNX_BINDIR", dir.c_str(), 1);
    std::vector<std::string> args = {"/usr/bin/python3", "-IB", script};
#ifdef YUNX_MOUNT
    args.push_back("--extract-only");
#endif
    for (int i = 1; i < argc; ++i)
      args.emplace_back(argv[i]);
    std::vector<char *> av;
    for (auto &s : args)
      av.push_back(s.data());
    av.push_back(nullptr);
    execv(av[0], av.data());
    perror("python3");
    return 70;
  } catch (const std::exception &e) {
    fprintf(stderr, "YunX: %s\n", e.what());
    return 69;
  }
}
