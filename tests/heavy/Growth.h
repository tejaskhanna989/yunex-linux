/* Independent Intel guest consumers of the four contracts. */
extern char int_set[], uint_set[], unknown_set[];
extern U *resize_table(Ref, U, U, Ref), *copy_table(Ref, Ref),
    *alloc_table(U, Ref);
extern void *dlopen(const char *, int), *dlsym(Ref, const char *);
extern char *dlerror(void);
extern int dlclose(Ref), mprotect(Ref, U, int), *__error(void);

static int native_set(char code) {
  Ref md = swift_getTypeByMangledNameInContext(int_set, 9, 0, 0);
  Ref empty = &_swiftEmptySetSingleton;
  if (code == 'u')
    swift_getTypeByMangledNameInContext(unknown_set, 9, 0, 0);
  if (code == 'n')
    resize_table(0, 1, 0, md);
  if (code == 't')
    resize_table(empty, 1, 0, 0);
  U *p = resize_table(empty, 1, 0, md);
  if (!p || (Ref)p == empty || p[0] != (U)md || p[1] != 3 || p[2] ||
      p[3] != 1 || (p[4] & 255) != 1 || !p[5] || p[6] != (U)&p[8] ||
      p[7] != ~3ul || malloc_size(p) != 80)
    return 113;
  if (code == 'k')
    resize_table(p, 1, 0,
                 swift_getTypeByMangledNameInContext(uint_set, 9, 0, 0));
  p[8] = 0x123456789ul;
  p[7] |= 1;
  p[2] = 1;
  if (code == 'h') {
    p[6] = (U)empty;
    resize_table(p, 2, 1, md);
  }
  if (code == 'b') {
    p[2] = 0;
    copy_table(p, md);
  }
  U *q = copy_table(p, md), *r = resize_table(p, 50, 1, md);
  if (!q || !r || q == p || r == p || q[2] || q[4] != p[4] || q[5] != p[5] ||
      q[7] != ~3ul || r[2] || r[3] != 96 || (r[4] & 255) != 7 || r[5] == p[5] ||
      r[7] || r[8] || r[6] != (U)(r + 9) || p[8] != 0x123456789ul || p[2] != 1)
    return 114;
  // Same as NativeSet: guest initializes occupied buckets on copy/rehash.
  q[9] = p[8];
  q[7] |= 2;
  q[2] = 1;
  ((U *)r[6])[97] = p[8];
  r[8] |= 1ul << 33;
  r[2] = 1;
  p[7] = ~3ul;
  p[2] = 0;
  Ref *carrier = swift_getTypeByMangledNameInContext(carrier_set, 13, 0, 0),
      *obj = swift_allocObject(carrier, 32, 7), *arg = carrier[10],
      *v = arg[-1];
  Ref from = code == 'v' ? 0 : r;
  ((Action)v[2])(obj + 2, &from, arg); // field owns another reference to r
  if (r[1] != (3ul | (1ul << 33)) || obj[2] != r)
    return 115;
  swift_release(r);
  swift_release(obj);
  swift_release(p);
  swift_release(q);
  if (malloc_size(r) || malloc_size(p) || malloc_size(q) ||
      ((U *)empty)[7] != ~1ul)
    return 116;
  U *z = copy_table(empty, md);
  if (z[2] || z[3] || z[4] || z[5] || z[7] != ~1ul)
    return 117;
  swift_release(z);
  z = alloc_table(3, md);
  if (!z || z[2] || z[3] != 3 || (z[4] & 255) != 2 || z[7] != ~15ul)
    return 118;
  swift_release(z);
  return 0;
}

static int virtual_memory(char mode) {
  U n = 0x7fc00000ul, page = 4096ul;
  unsigned char *failed = (void *)-1, *a = mmap(0, n, 0, 0x1842, -1, 0);
  if (mode == 'n' && a != failed)
    return *(volatile unsigned char *)a; // PROT_NONE: must fault, not zero-fill
  if (mode == 'l') {
    if (a != failed || *__error() != 12)
      return 121;
    a = mmap(0, page, 3, 0x1002, -1, 0);
    if (a == failed)
      return 122;
    a[0] = 67;
    return a[0] != 67 || munmap(a, page);
  }
  if (a == failed || !a)
    return 123;
  unsigned char *b = mmap(0, 0x90000000ul, 0, 0x1002, -1, 0);
  if (b == failed || b == a || munmap(b, 0x90000000ul))
    return 124;
  unsigned char *end = a + n - page;
  if (mprotect(a, page, 3) || mprotect(end, page, 3))
    return 125;
  if (*a || *end)
    return 126;
  *a = 31;
  *end = 47;
  if (mprotect(a, page, 5) != -1 || *__error() != 13 || *a != 31 || *end != 47)
    return 127;
  if (munmap(a + page, page) || mprotect(a + page, page, 3) != -1 ||
      *__error() != 12)
    return 128;
  if (mmap(a + page, page, 3, 0x1012, -1, 0) != a + page ||
      mmap(a, page, 3, 0x1052, -1, 0) != a || *a || a[page] || *end != 47)
    return 129;
  if (mmap(0, page, 0, 0x5002, -1, 0) != failed || *__error() != 22 ||
      munmap(a, n))
    return 130;
  const void *keys[] = {kIOSurfaceWidth, kIOSurfaceHeight},
             *vals[] = {[NSNumber numberWithInteger:8],
                        [NSNumber numberWithInteger:8]};
  Ref dict = CFDictionaryCreate(0, keys, vals, 2, 0, 0),
      surface = IOSurfaceCreate(dict);
  a = IOSurfaceGetBaseAddress(surface);
  if (!a || munmap(a, page) != -1 || *__error() != 13 ||
      mmap(a, page, 3, 0x1012, -1, 0) != failed || *__error() != 13)
    return 131;
  a[0] = 9;
  if (a[0] != 9)
    return 132;
  CFRelease(surface);
  CFRelease(dict);
  return 0;
}

static int loader_modes(const char *exe) {
  char path[512];
  U prefix = 0;
  for (U i = 0; exe[i] && i < 450; ++i)
    if (exe[i] == '/' && exe[i + 1] == 'M' && exe[i + 2] == 'a' &&
        exe[i + 3] == 'c' && exe[i + 4] == 'O' && exe[i + 5] == 'S' &&
        exe[i + 6] == '/')
      prefix = i;
  if (!prefix)
    return 135;
  for (U i = 0; i < prefix; i++)
    path[i] = exe[i];
  const char tail[] = "/PlugIns/libMetric.dylib";
  for (U i = 0; i < sizeof tail; i++)
    path[prefix + i] = tail[i];
  if (dlopen(path, 0x15) || !dlerror() || dlerror() ||
      dlopen("/usr/lib/libc.so.6", 0x85) || !dlerror() ||
      dlopen(path, 0x8005) || !dlerror() || dlopen(path, 7) || !dlerror())
    return 136;
  Ref h = dlopen(path, 0x85);
  if (!h)
    return 137;
  unsigned (*f)(void) = (unsigned (*)(void))dlsym(h, "metric_step");
  if (!f || f() != 101 || dlsym((Ref)-2, "metric_step") || !dlerror() ||
      !dlsym(h, "getpid"))
    return 138;
  Ref h2 = dlopen(path, 0x116);
  if (!h2 || h2 == h || dlsym(h2, "getpid") || !dlerror() ||
      dlsym(h2, "metric_step") != (Ref)f || dlclose(h) || dlclose(h2))
    return 139;
  h = dlopen(path, 0x1a);
  if (!h || dlsym((Ref)-2, "metric_step") != (Ref)f || f() != 102 || dlclose(h))
    return 140;
  return 0;
}

static int finite_calls(void) {
  Ref a = calloc(1, 4);
  for (U i = 0; i < 4500; i++)
    if (malloc_size(a) != 4)
      return 141;
  free(a);
  return 0;
}
