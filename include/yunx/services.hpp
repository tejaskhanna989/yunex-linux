#pragma once
#include <cstddef>
#include <filesystem>
#include <string>
#include <sys/types.h>
namespace yx::svc {
void init(const std::filesystem::path &prefix);
void leave(int fd);
bool joined(int fd);
std::string dispatch_port(int fd, pid_t peer, const std::string &endpoint,
                          const char *data, size_t n);
std::string dispatch(int fd, pid_t peer, const char *data, size_t n);
} // namespace yx::svc
