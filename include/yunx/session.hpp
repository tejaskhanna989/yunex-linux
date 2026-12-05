#pragma once
#include <filesystem>
namespace yx {
std::filesystem::path runtime();
std::filesystem::path prefix();
void private_dir(const std::filesystem::path &);
} // namespace yx
