/* Guest-side 0.10 behavior checks, independent of the publisher applications.
 */
extern Ref dispatch_queue_create(const char *, Ref),
    dispatch_queue_create_with_target(const char *, Ref, Ref),
    dispatch_queue_attr_make_with_qos_class(Ref, unsigned, int),
    dispatch_queue_attr_make_with_autorelease_frequency(Ref, U);
extern unsigned dispatch_queue_get_qos_class(Ref, int *);
extern const char *dispatch_queue_get_label(Ref);
extern char _dispatch_queue_attr_concurrent;
extern void dispatch_release(Ref), dispatch_retain(Ref),
    dispatch_async_f(Ref, Ref, void (*)(Ref)),
    dispatch_barrier_sync_f(Ref, Ref, void (*)(Ref));
extern Ref dlopen(const char *, int), dlsym(Ref, const char *);
extern int dlclose(Ref);
extern char *dlerror(void);
extern unsigned _dyld_image_count(void);
extern void *mmap(void *, U, int, int, int, L);
extern int munmap(void *, U);
extern int store_lanes(unsigned char *, const unsigned char *);
extern unsigned char static_object[];
static int same(const char *a, const char *b) {
  if (!a || !b)
    return 0;
  while (*a && *a == *b) {
    a++;
    b++;
  }
  return *a == *b;
}
static int ordinal, ctx_ok = 1;
static void ordered(Ref why) {
  ctx_ok &= same(dispatch_queue_get_label(0), "team");
  ordinal = 10 * ordinal + (int)(U)why;
}
static int queues(int bad) {
  Ref a = &_dispatch_queue_attr_concurrent;
  if (bad) {
    dispatch_queue_create("bad", (void *)12);
    return 201;
  }
  Ref lib = dlopen("/usr/lib/system/libdispatch.dylib", 5);
  if (!lib || dlsym(lib, "_dispatch_queue_attr_concurrent") != a)
    return 202;
  Ref derived = dispatch_queue_attr_make_with_qos_class(a, 17, -3),
      pa = dispatch_queue_create("parent", 0);
  if (!derived || derived == a ||
      dispatch_queue_attr_make_with_qos_class(a, 9, -20))
    return 203;
  Ref q = dispatch_queue_create_with_target(
      "team", dispatch_queue_attr_make_with_autorelease_frequency(derived, 1),
      pa);
  if (!q || q == pa || !same(dispatch_queue_get_label(q), "team"))
    return 204;
  int rel = 0;
  if (dispatch_queue_get_qos_class(q, &rel) != 17 || rel != -3)
    return 205;
  dispatch_release(pa);
  dispatch_retain(q);
  dispatch_release(q);
  dispatch_async_f(q, (Ref)1, ordered);
  dispatch_async_f(q, (Ref)2, ordered);
  dispatch_barrier_sync_f(q, (Ref)3, ordered);
  dispatch_release(q);
  dlclose(lib);
  return ordinal != 123 || !ctx_ok ? 206 : 0;
}
@interface Word : NSObject
- (const char *)UTF8String;
@end
@implementation Word
- (const char *)UTF8String {
  return "guest override";
}
@end
static int utf8(char code) {
  id o = [NSObject new], s = [NSString new], w = [Word new], b = (id)lit;
  id *r = calloc(1, 64);
  r[0] = objc_getClass("Word");
  if (code == 'F') {
    free(r);
    return [(id)r UTF8String] != 0;
  }
  if (code == 'U')
    return [(id)(U)1 UTF8String] != 0;
  const char *z = [o UTF8String];
  if (code == 'W') {
    *(volatile char *)z = 'x';
    return 207;
  }
  if (!z || *z || [s UTF8String] != z || [b UTF8String] != z ||
      [(id)static_object UTF8String] != z || [(id)0 UTF8String] != 0)
    return 208;
  if (!same([@"München" UTF8String], "München") ||
      !same([[NSString stringWithUTF8String:"real"] UTF8String], "real") ||
      !same([w UTF8String], "guest override") ||
      !same([(id)r UTF8String], "guest override"))
    return 209;
  r[0] = objc_getClass("NSObject");
  if ([(id)r UTF8String] != z)
    return 210;
  free(r);
  [o release];
  [s release];
  [w release];
  return 0;
}
static int vectors(void) {
  unsigned char pattern[128];
  for (int i = 0; i != 128; ++i)
    pattern[i] = (unsigned char)(i + 33);
  unsigned char *p = mmap(0, 8192, 3, 0x1002, -1, 0);
  if (!p || p == (void *)-1)
    return 211;
  *(volatile char *)p =
      1; // first page resident, second page will restart the worker mid-store
  unsigned char *d = p + 4088;
  int width = store_lanes(d, pattern);
  if (width != 16 && width != 32 && width != 64)
    return 212;
  for (int i = 0; i < 2 * width; ++i)
    if (d[i] != pattern[i])
      return 213;
  const char *route = width == 64 ? "ZMM+K\n" : width == 32 ? "YMM\n" : "XMM\n";
  write(1, route, width == 64 ? 6 : 4);
  return munmap(p, 8192) != 0;
}
static Ref open_unit(const char *exe, int num, int mode) {
  char p[512];
  unsigned n = 0;
  const char tail[] = "/PlugIns/u00.dylib";
  for (unsigned i = 0; exe[i] && i < 450; i++)
    if (exe[i] == '/' && exe[i + 1] == 'M' && exe[i + 2] == 'a' &&
        exe[i + 3] == 'c')
      n = i;
  if (!n)
    return 0;
  for (unsigned i = 0; i < n; i++)
    p[i] = exe[i];
  for (unsigned i = 0; i < sizeof(tail); i++)
    p[n + i] = tail[i];
  p[n + 10] = '0' + num / 10;
  p[n + 11] = '0' + num % 10;
  return dlopen(p, mode);
}
static int images(const char *exe) {
  unsigned count = _dyld_image_count();
  if (count != 1 && count != 34)
    return 214;
  Ref h = open_unit(exe, 0, 0x85);
  unsigned (*f)(void) = h ? (unsigned (*)(void))dlsym(h, "metric_step") : 0;
  if (!f || f() != 101 || _dyld_image_count() != 34)
    return 215;
  for (int i = 33; i <= 45; i++) {
    Ref a = open_unit(exe, i, 0x85);
    if (!a || dlclose(a))
      return 216;
  }
  if (_dyld_image_count() != 47 || open_unit(exe, 47, 0x85) ||
      !same(dlerror(), "Guest image table full") || dlerror())
    return 217;
  if (_dyld_image_count() != 47 || open_unit(exe, 47, 0x15) || !dlerror() ||
      open_unit(exe, 48, 0x15) || !dlerror())
    return 218;
  if (!open_unit(exe, 46, 0x85) || _dyld_image_count() != 48 ||
      open_unit(exe, 48, 0x85) || !same(dlerror(), "Guest image table full"))
    return 219;
  Ref same_h = open_unit(exe, 0, 0x15);
  return !same_h || same_h != h || f() != 102 || dlclose(h) || dlclose(same_h)
             ? 220
             : 0;
}
