#include <cstdio>
#include <string_view>
int worker(int, char **);
int inspect(const char *);
int cache_info(const char *);
int main(int argc, char **argv) {
  if (argc > 1 && std::string_view(argv[1]) == "--cpu")
    return worker(argc, argv);
  if (argc == 3 && std::string_view(argv[1]) == "--inspect")
    return inspect(argv[2]);
  if (argc == 3 && std::string_view(argv[1]) == "--inspect-cache")
    return cache_info(argv[2]);
  fputs("usage: yunx-loader --inspect EXECUTABLE\n", stderr);
  return 64;
}
