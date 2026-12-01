/* A native consumer: compare values and memory, not just report text. */
#include "../Surface-source/API.h"
@interface NSObject (Copy)
- (id)copy;
- (id)copyWithZone:(void *)zone;
- (id)class;
+ (id)class;
- (id)self;
@end
extern id objc_getClass(const char *);
extern void *calloc(U, U);
extern void free(void *);
extern int sysctl(int *, unsigned, void *, U *, void *, U),
    sysctlbyname(const char *, void *, U *, void *, U), *__error(void);
extern long sysconf(int);
extern char _os_log_default;
extern unsigned char os_log_type_enabled(void *, unsigned char);
extern void _os_log_impl(void *, void *, unsigned char, const char *, void *,
                         unsigned);
extern void dispatch_once_f(U *, void *, void (*)(void *));
extern unsigned marker;
static int (^const lit)(int) = ^int(int a) {
  return a + 31;
};
static int overridden;
@interface Custom : NSObject
@end
@implementation Custom
- (id)copyWithZone:(void *)z {
  overridden = z == (void *)123 ? 2 : 1;
  return [NSObject new];
}
@end
static int copies(void) {
  id b = (id)lit, c = [b copy], d = [b copyWithZone:(void *)123];
  if (!c || d != b || c != b || ((int (^)(int))c)(11) != 42)
    return 151;
  [d release];
  [c release];
  id src = [Custom new], x = [src copy];
  if (!x || x == src || overridden != 1)
    return 152;
  [x release];
  x = [src copyWithZone:(void *)123];
  if (!x || overridden != 2)
    return 153;
  [x release];
  [src release];
  id *raw = calloc(1, 32);
  raw[0] = objc_getClass("NSObject");
  id a = [(id)raw copy], e = [(id)raw copyWithZone:0];
  if (!a || !e || e == a || a == (id)raw || [e class] != raw[0])
    return 154;
  free(raw);
  if ([a self] != a)
    return 155;
  [a release];
  [e release];
  id s = @"stable constant", v = [s copy];
  if (v != s)
    return 156;
  [v release];
  id empty = [NSObject new], clone = [empty copyWithZone:0];
  if (!clone || clone == empty || [clone class] != [NSObject class])
    return 157;
  [clone release];
  [empty release];
  return 0;
}
static int queries(void) {
  int mib[] = {6, 3}, net[] = {4, 2, 0, 3}, proc[] = {1, 14, 1, 1};
  U len = 67;
  struct {
    int left, value, right;
  } b = {42, -1, 99};
  int named = 0;
  if (sysctl(mib, 2, 0, &len, 0, 0) || len != 4)
    return 161;
  if (sysctl(mib, 2, &b.value, &len, 0, 0) || len != 4 || b.value < 1 ||
      b.left != 42 || b.right != 99)
    return 162;
  if (sysctlbyname("hw.logicalcpu", &named, &len, 0, 0) || named != b.value ||
      b.value != sysconf(58))
    return 163;
  len = 1;
  if (sysctl(mib, 2, &b.value, &len, 0, 0) != -1 || *__error() != 12 || len ||
      b.value != named)
    return 164;
  len = 4;
  if (sysctl(mib, 2, &b.value, &len, &b.left, 4) != -1 || *__error() != 1 ||
      b.value != named)
    return 165;
  if (sysctl(net, 4, &b.value, &len, 0, 0) || b.value != 64 || len != 4)
    return 166;
  net[3] = 1;
  if (sysctl(net, 4, &b.value, &len, 0, 0) || b.value)
    return 167;
  net[3] = 123;
  if (sysctl(net, 4, &b.value, &len, 0, 0) != -1 || *__error() != 2 ||
      b.value || len != 4)
    return 168;
  if (sysctl(proc, 4, &b.value, &len, 0, 0) != -1 || *__error() != 1)
    return 169;
  if (sysctl(mib, 1, &b.value, &len, 0, 0) != -1 || *__error() != 22)
    return 170;
  if (sysctl(0, 2, &b.value, &len, 0, 0) != -1 || *__error() != 14)
    return 171;
  if (sysctl(mib, 2, &b.value, 0, 0, 0) != -1 || *__error() != 14)
    return 172;
  if (sysctl(mib, 2, (void *)5, &len, 0, 0) != -1 || *__error() != 14)
    return 173;
  mib[1] = 7;
  if (sysctl(mib, 2, &b.value, &len, 0, 0) || b.value != 4096)
    return 174;
  if (!os_log_type_enabled(0, 0) ||
      !os_log_type_enabled(&_os_log_default, 16) || os_log_type_enabled(0, 255))
    return 175;
  _os_log_impl(0, 0, 0, "guest default %{private}s", (void *)"private value",
               13);
  U token = 0;
  dispatch_once_f(&token, 0, 0);
  if (token != ~0ul)
    return 176;
  dispatch_once_f(&token, 0, 0);
  return 0;
}
#include "Progress.h"
int main(int argc, char **argv) {
  if (argc != 2 || marker != 53)
    return 150;
  switch (argv[1][0]) {
  case 'Q':
  case 'A':
    return queues(argv[1][0] == 'A');
  case 'T':
  case 'F':
  case 'W':
  case 'U':
    return utf8(argv[1][0]);
  case 'V':
    return vectors();
  case 'L':
    return images(argv[0]);
  }
  if (argv[1][0] == 'l')
    return os_log_type_enabled((void *)77, 0);
  if (argv[1][0] == 'f') {
    id *p = calloc(1, 32);
    p[0] = objc_getClass("NSObject");
    free(p);
    return ![(id)p copy];
  }
  int e = copies();
  return e ? e : queries();
}
