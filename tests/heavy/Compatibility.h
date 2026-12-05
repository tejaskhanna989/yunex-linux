/* Executed by the guest, not Python mocks. */
@interface NSArray : NSObject
+ (id)array;
+ (id)arrayWithObject:(id)o;
- (id)objectAtIndex:(U)i;
- (id)objectAtIndexedSubscript:(U)i;
@end
@interface NSURL : NSObject
- (id)path;
- (const char *)fileSystemRepresentation;
- (id)lastPathComponent;
@end
@interface NSRunLoop : NSObject
+ (id)mainRunLoop;
+ (id)currentRunLoop;
- (Ref)getCFRunLoop;
@end
extern Ref CFURLCreateWithFileSystemPath(Ref, id, L, int),
    CFURLCopyFileSystemPath(Ref, L), CFURLCopyLastPathComponent(Ref),
    CFURLCopyAbsoluteURL(Ref),
    CFURLCreateCopyDeletingLastPathComponent(Ref, Ref),
    CFReadStreamCreateWithFile(Ref, Ref);
extern unsigned char CFURLGetFileSystemRepresentation(Ref, int, char *, L),
    CFURLGetFSRef(Ref, void *);
extern Ref calloc(U, U), mmap(Ref, U, int, int, int, L), yx_optional_hint(void);
extern int munmap(Ref, U);
extern void free(Ref);
extern char **localeconv(void);
extern double strtod(const char *, char **);
extern Ref CFRunLoopGetCurrent(void), kCFRunLoopDefaultMode,
    CFRunLoopSourceCreate(Ref, L, Ref),
    CFRunLoopObserverCreate(Ref, U, int, L, Ref, Ref);
extern void CFRunLoopAddSource(Ref, Ref, Ref),
    CFRunLoopAddObserver(Ref, Ref, Ref), CFRunLoopSourceSignal(Ref),
    CFRunLoopRemoveSource(Ref, Ref, Ref);
extern unsigned char CFRunLoopObserverIsValid(Ref);
extern int CFRunLoopRunInMode(Ref, double, int);
extern char carrier_int[], carrier_set[], _swiftEmptySetSingleton;
typedef Ref (*Action)(Ref, Ref, Ref);
typedef void (*Destroy)(Ref, Ref);
static int performed, observed;
static void perform(Ref info) {
  if (info == &performed)
    performed++;
}
static void observe(Ref o, U phase, Ref info) {
  if (o && phase == 4 && info == &observed)
    observed++;
}
static int supported_queries(void) {
  Ref nilurl = 0;
  char b[8] = {'!', '!', '!', '!', '!', '!', '!', '!'};
  NSArray *empty = [NSArray new], *one = [NSArray arrayWithObject:@"v"];
  if ([empty objectAtIndex:0] || [empty objectAtIndexedSubscript:~0ul] ||
      CFArrayGetValueAtIndex(empty, 0) || CFArrayGetValueAtIndex(one, -1) ||
      [one objectAtIndex:1] || [one objectAtIndexedSubscript:(1ul << 63)] ||
      CFArrayGetValueAtIndex(one, ~0ul) ||
      [one objectAtIndex:0] != [one objectAtIndexedSubscript:0] ||
      [one objectAtIndex:0] != CFArrayGetValueAtIndex(one, 0) ||
      CFArrayGetCount(one) != 1)
    return 91;
  [empty release];
  NSURL *blank = [NSURL new];
  if (CFURLCopyFileSystemPath(nilurl, 0) || CFURLCopyLastPathComponent(0) ||
      CFURLGetFSRef(0, b) || CFReadStreamCreateWithFile(0, 0) ||
      CFURLGetFileSystemRepresentation(0, 1, b, 8) || b[0] != '!' ||
      [(NSURL *)nilurl path] || [(NSURL *)nilurl fileSystemRepresentation] ||
      [blank path] || [blank fileSystemRepresentation] ||
      [blank lastPathComponent])
    return 92;
  [blank release];
  Ref url = CFURLCreateWithFileSystemPath(0, @"/a/b", 0, 0);
  char sentinel = b[4];
  if (!url || !CFURLCopyFileSystemPath(url, 0) || ![(NSURL *)url path] ||
      ![(NSURL *)url fileSystemRepresentation] ||
      ![(NSURL *)url lastPathComponent] ||
      CFURLGetFileSystemRepresentation(url, 1, b, 4) || b[0] != '!' ||
      !CFURLGetFileSystemRepresentation(url, 1, b, 5) || b[0] != '/' ||
      b[3] != 'b' || b[4] || b[5] != sentinel || CFURLCopyAbsoluteURL(0) ||
      CFURLCreateCopyDeletingLastPathComponent(0, 0))
    return 93;
  CFRelease(url);
  unsigned char *p = calloc(3, 8);
  if (!p || malloc_size(p) != 24)
    return 94;
  for (int i = 0; i < 24; i++) {
    if (p[i])
      return 94;
    p[i] = 31;
  }
  free(p);
  p = calloc(6, 4);
  if (!p)
    return 94;
  for (int i = 0; i < 24; i++)
    if (p[i])
      return 94;
  free(p);
  if (calloc(~0ul, 2))
    return 94;
  const char *s = " -0x1.8p+1rest";
  char *end = 0;
  if (localeconv()[0][0] != '.' || strtod(s, &end) != -3.0 || end != s + 10)
    return 95;
  Ref loop = CFRunLoopGetCurrent();
  if (!loop || [[NSRunLoop currentRunLoop] getCFRunLoop] != loop ||
      [NSRunLoop mainRunLoop] != [NSRunLoop currentRunLoop])
    return 96;
  Ref c[10] = {0, &performed, 0, 0, 0, 0, 0, 0, 0, perform},
      oc[5] = {0, &observed};
  Ref item = CFRunLoopSourceCreate(0, 0, c),
      obs = CFRunLoopObserverCreate(0, 4, 0, 0, observe, oc);
  if (!item || !obs)
    return 96;
  CFRunLoopAddSource(loop, item, kCFRunLoopDefaultMode);
  CFRunLoopAddObserver(loop, obs, kCFRunLoopDefaultMode);
  CFRunLoopSourceSignal(item);
  CFRunLoopSourceSignal(item);
  if (CFRunLoopRunInMode(kCFRunLoopDefaultMode, 0, 1) != 4 || observed != 1 ||
      performed != 1 || CFRunLoopObserverIsValid(obs))
    return 96;
  CFRunLoopRemoveSource(loop, item, kCFRunLoopDefaultMode);
  CFRelease(item);
  CFRelease(obs);
  /* A resolved first-write page fault must not appear in write_faults.jsonl. */
  volatile U *page = mmap(0, 4096, 3, 0x1002, -1, 0);
  if (!page || page == (void *)-1)
    return 97;
  *page = 1234;
  if (*page != 1234 || munmap((Ref)page, 4096))
    return 97;
  return 0;
}
static int fallback_values(void) {
  Ref *md = swift_getObjCClassMetadata(0);
  if (!md || md != swift_getObjCClassMetadata(0))
    return 101;
  Ref *v = md[-1];
  Action *act = (Action *)v;
  Destroy destroy = (Destroy)v[1];
  if ((U)v[8] != 8 || (U)v[9] != 8)
    return 102;
  Ref one = swift_allocObject(md, 32, 7), two = swift_allocObject(md, 32, 7),
      a = one, b = 0, d = two, buf[3] = {0, (Ref)5, (Ref)6};
  if (act[2](&b, &a, md) != &b || b != a || act[0](buf, &a, md) != buf ||
      buf[1] != (Ref)5 || buf[2] != (Ref)6)
    return 103;
  if (act[3](&d, &b, md) != &d || d != one || malloc_size(two) ||
      act[3](&d, &d, md) != &d)
    return 104;
  Ref moved = 0;
  if (act[4](&moved, &b, md) != &moved || b || moved != one ||
      act[5](&d, &moved, md) != &d || moved)
    return 105;
  destroy(&a, md);
  destroy(buf, md);
  if (a || buf[0] || !malloc_size(one))
    return 106;
  destroy(&d, md);
  if (d || malloc_size(one))
    return 106;
  Ref *im = swift_getTypeByMangledNameInContext(carrier_int, 15, 0, 0),
      *sm = swift_getTypeByMangledNameInContext(carrier_set, 13, 0, 0);
  if (!im || !sm || im == sm || (U)im[11] != 16 || (U)im[12] != 24 ||
      (U)sm[11] != 16 || (U)sm[12] != 24 || !im[10] || !sm[10])
    return 107;
  Ref *obj = swift_allocObject(sm, 32, 7), *arg = sm[10],
      storage = &_swiftEmptySetSingleton;
  v = arg[-1];
  act = (Action *)v;
  if (act[4](obj + 2, &storage, arg) != obj + 2 || storage || obj[0] != sm ||
      obj[2] != &_swiftEmptySetSingleton || obj[3])
    return 108;
  swift_release(obj);
  Ref *px = swift_getExistentialTypeMetadata(1, 0, 1, 0), empty[4] = {0},
      box[6] = {(Ref)5, (Ref)1, (Ref)2, (Ref)3, (Ref)4, (Ref)6};
  if (!px || !px[-1])
    return 111;
  v = px[-1];
  if ((U)v[8] != 32 || ((Action)v[2])(box + 1, empty, px) != box + 1 ||
      box[1] || box[4] || box[0] != (Ref)5 || box[5] != (Ref)6)
    return 111;
  ((Destroy)v[1])(box + 1, px);
  return 0;
}
static int bad_value(char code) {
  Ref *md = swift_getObjCClassMetadata(0), *v = md[-1], src = 0, dst = 0;
  Action fn = (Action)v[2];
  if (code == '1')
    fn(&dst, &src, 0);
  if (code == '2') {
    src = calloc(1, 1);
    fn(&dst, &src, md);
  }
  if (code == '3')
    fn(calloc(1, 1), &src, md);
  if (code == '4')
    fn(swift_allocObject(md, 32, 7), &src, md);
  if (code == '5')
    CFURLCopyFileSystemPath(@"not a URL", 0);
  if (code == '6')
    CFArrayGetValueAtIndex(@"not an array", 0);
  if (code == '7') {
    Ref bad = (Ref)0x172239b4,
        *px = swift_getExistentialTypeMetadata(1, 0, 1, &bad);
    v = px[-1];
    Ref nonempty[4] = {0, 0, 0, md}, target[4] = {0};
    ((Action)v[2])(target, nonempty, px);
  }
  return 109;
}
__attribute__((noinline)) static void diagnostic_store(volatile U *q) {
  *q = 43;
}
static int write_check(char code) {
  if (code == 'c') {
    Ref ctx[10] = {0, 0, 0, 0, 0, 0, 0, 0, 0, diagnostic_store};
    Ref loop = CFRunLoopGetCurrent(), source = CFRunLoopSourceCreate(0, 0, ctx);
    CFRunLoopAddSource(loop, source, kCFRunLoopDefaultMode);
    CFRunLoopSourceSignal(source);
    CFRunLoopRunInMode(kCFRunLoopDefaultMode, 0, 1);
  } else if (code == 'h') {
    Ref url = CFURLCreateWithFileSystemPath(0, @"/a/b", 0, 0);
    CFURLGetFileSystemRepresentation(url, 1, (void *)0x172239b4, 16);
  } else {
    if (yx_optional_hint())
      return 110;
    Ref p = yx_optional_hint();
    diagnostic_store((volatile U *)((U)p + (code == 'n' ? 0 : 0x172239b4)));
  }
  return 110;
}
