/* SDK-free Intel Mach-O consumer. All assertions run as guest instructions. */
typedef unsigned long U;
@interface NSObject {
  Class isa;
}
+ (id)alloc;
+ (id)new;
- (id)init;
- (void)release;
@end
@interface NSApplication : NSObject
- (void)run;
@end
@interface NSString : NSObject
+ (id)stringWithUTF8String:(const char *)s;
@end
extern int posix_spawn(int *, const char *, void *, void *, char *const *,
                       char *const *),
    waitpid(int, int *, int);
typedef struct {
  long a, b, c;
} Triple;
typedef struct {
  void *entry;
  const char *selector;
} MsgRef;
typedef struct {
  id receiver;
  Class current;
} Super;
extern Class objc_getClass(const char *), object_getClass(id),
    class_getSuperclass(Class), swift_getInitializedObjCClass(Class);
extern unsigned long class_getInstanceSize(Class);
extern id basicMsg(id, SEL, ...) __asm__("_objc_msgSend");
extern void *objc_autoreleasePoolPush(void);
extern void objc_autoreleasePoolPop(void *);
extern long fix(id, MsgRef *, long) __asm__("_objc_msgSend_fixup");
extern long superFix(Super *, MsgRef *,
                     long) __asm__("_objc_msgSendSuper2_fixup");
extern Triple wideFix(id, MsgRef *, long) __asm__("_objc_msgSend_stret_fixup");
extern Triple wideSuperFix(Super *, MsgRef *,
                           long) __asm__("_objc_msgSendSuper2_stret_fixup");
extern int NSApplicationMain(int, char **),
    CFRunLoopRunInMode(id, double, unsigned char);
extern id kCFRunLoopDefaultMode;
@interface NSObject (Basic)
+ (id)allocWithZone:(void *)zone;
- (id)initWithMarker:(long)n;
- (id)retain;
- (id)autorelease;
@end
@interface NSArray : NSObject
+ (id)arrayWithObjects:(const id[])values count:(U)n;
- (id)objectAtIndex:(U)i;
@end
@interface NSDictionary : NSObject
+ (id)dictionaryWithObjects:(const id[])values
                    forKeys:(const id[])keys
                      count:(U)n;
- (id)objectForKey:(id)key;
@end
@interface NSString (Test)
- (signed char)isEqualToString:(id)v;
- (int)intValue;
@end
@interface NSNotification : NSObject
- (id)name;
- (id)object;
- (id)userInfo;
@end
@interface NSNotificationCenter : NSObject
+ (id)defaultCenter;
- (void)addObserver:(id)t selector:(SEL)s name:(id)n object:(id)o;
- (void)removeObserver:(id)t;
- (void)removeObserver:(id)t name:(id)n object:(id)o;
- (void)postNotificationName:(id)n object:(id)o userInfo:(id)i;
@end
@interface NSDistributedNotificationCenter : NSNotificationCenter
- (void)addObserver:(id)t
              selector:(SEL)s
                  name:(id)n
                object:(id)o
    suspensionBehavior:(U)b;
- (void)setSuspended:(signed char)yes;
@end

static id expected;
static int initialized, early_ok;
@interface ProbeBase : NSObject {
@public
  long x, y;
}
- (long)number:(long)n;
- (Triple)wide:(long)n;
@end
@implementation ProbeBase
- (long)number:(long)n {
  return self == expected && _cmd == @selector(number:) ? n + 10 : -1;
}
- (Triple)wide:(long)n {
  return (Triple) { self == expected, _cmd == @selector(wide:), n + 30 };
}
@end
@interface ProbeChild : ProbeBase
@end
@implementation ProbeChild
+ (void)initialize {
  initialized++;
}
- (long)number:(long)n {
  return [super number:n] + 100;
}
- (Triple)wide:(long)n {
  return (Triple) { self == expected, _cmd == @selector(wide:), n + 300 };
}
@end
__attribute__((constructor)) static void before_main(void) {
  const char *names[] = {"NSObject", "NSResponder",        "NSView",
                         "NSWindow", "NSWindowController", "NSDocument",
                         "NSMenu",   "NSMenuItem",         "NSApplication"};
  int parents[] = {-1, 0, 1, 1, 1, 0, 0, 0, 1};
  Class bases[9];
  for (int i = 0; i < 9; i++) {
    Class c = bases[i] = objc_getClass(names[i]);
    if (!c || swift_getInitializedObjCClass(c) != c)
      return;
    Class meta = object_getClass((id)c),
          sup = parents[i] < 0 ? 0 : bases[parents[i]];
    if (!meta || class_getSuperclass(c) != sup ||
        class_getSuperclass(meta) != (sup ? object_getClass((id)sup) : c))
      return;
  }
  Class s = objc_getClass("_TtCs12_SwiftObject"),
        t = objc_getClass("YXStaticSwiftPrefix");
  if (!s || !t || class_getSuperclass(s) || class_getSuperclass(t) != s ||
      class_getSuperclass(object_getClass((id)t)) != object_getClass((id)s) ||
      swift_getInitializedObjCClass(t) != t)
    return;
  Class c = objc_getClass("ProbeChild");
  if (initialized || !c || swift_getInitializedObjCClass(c) != c ||
      swift_getInitializedObjCClass(c) != c || initialized != 1)
    return;
  early_ok = 1;
}
static int dispatch(void) {
  if (!early_ok || initialized != 1)
    return 31;
  Class c = objc_getClass("ProbeChild");
  ProbeChild *p = basicMsg((id)c, @selector(allocWithZone:), (void *)0);
  void *pool = objc_autoreleasePoolPush();
  if (!p || object_getClass(p) != c || class_getInstanceSize(c) < 24 || p->x ||
      p->y || [p initWithMarker:53] != p ||
      basicMsg(p, @selector(retain)) != p ||
      basicMsg(p, @selector(autorelease)) != p)
    return 32;
  p->x = 12;
  p->y = 24;
  objc_autoreleasePoolPop(pool);
  [p release];
  p = basicMsg((id)c, @selector(alloc));
  if (!p || p->x || p->y || object_getClass(p) != c)
    return 33;
  expected = p;
  char numeric[] = "number:", wide[] = "wide:";
  MsgRef m = {(void *)&fix, numeric}, w = {(void *)&wideFix, wide};
  Super sup = {p, c};
  if (fix(p, &m, 8) != 118 || superFix(&sup, &m, 8) != 18 ||
      [p number:7] != 117)
    return 34;
  Triple a = wideFix(p, &w, 2), b = wideSuperFix(&sup, &w, 4);
  return a.a == 1 && a.b == 1 && a.c == 302 && b.a == 1 && b.b == 1 && b.c == 34
             ? 0
             : 35;
}

// A keyed archive names Replacer as the source and destination of two outlets.
// init releases its allocation and returns a distinct live Receiver. Running a
// setter or awakeFromNib on the dead allocation cannot satisfy this check.
static id replacement, peer;
static int awake, routed;
@interface Receiver : NSObject
- (void)setPeer:(id)p;
@end
@implementation Receiver
- (void)setPeer:(id)p {
  if (self == replacement)
    peer = p;
}
- (void)awakeFromNib {
  if (self == replacement && peer)
    awake++;
}
@end
@interface Replacer : NSObject
@end
@implementation Replacer
- (id)init {
  id v = [[Receiver alloc] init];
  replacement = v;
  [self release];
  return v;
}
@end
@interface ProbeApp : NSApplication
@end
@implementation ProbeApp
- (void)setReceiver:(id)p {
  if (p == replacement)
    routed++;
}
- (void)run {
  if (peer == self && awake == 1 && routed == 1)
    routed++;
}
@end

static id nonce;
static int held, coalesced, urgents, wrong;
static int payload(NSNotification *n) {
  id parts = [[n userInfo] objectForKey:@"payload"];
  if (![[n name] isEqualToString:@"org.yunx.values"] ||
      ![[n object] isEqualToString:@"publisher"] ||
      ![[parts objectAtIndex:0] isEqualToString:nonce])
    return 9;
  return [[parts objectAtIndex:1] intValue];
}
@interface Listener : NSObject
- (void)coalesce:(id)n;
- (void)hold:(id)n;
- (void)urgent:(id)n;
- (void)wrong:(id)n;
@end
@implementation Listener
- (void)coalesce:(id)n {
  coalesced = 10 * coalesced + payload(n);
}
- (void)hold:(id)n {
  held = 10 * held + payload(n);
}
- (void)urgent:(id)n {
  urgents = 10 * urgents + payload(n);
}
- (void)wrong:(id)n {
  (void)n;
  wrong++;
}
@end
static int broadcast(const char *arg) {
  NSDistributedNotificationCenter *d =
      [NSDistributedNotificationCenter defaultCenter];
  id value = [NSString stringWithUTF8String:arg];
  for (int i = 1; i <= 2; i++) {
    id info = @{@"payload" : @[ value, i == 1 ? @"1" : @"2" ]};
    [d postNotificationName:@"org.yunx.values"
                     object:@"publisher"
                   userInfo:info];
  }
  [d postNotificationName:@"org.yunx.values" object:@"other" userInfo:0];
  [d postNotificationName:@"org.yunx.removed" object:0 userInfo:0];
  return 0;
}
static int receive(char *exe, char *arg) {
  NSDistributedNotificationCenter *d =
      [NSDistributedNotificationCenter defaultCenter];
  NSNotificationCenter *l = [NSNotificationCenter defaultCenter];
  if (!d || d == l || d != [NSDistributedNotificationCenter defaultCenter] ||
      object_getClass(d) != objc_getClass("NSDistributedNotificationCenter"))
    return 41;
  id n = @"org.yunx.values", o = @"publisher", t = [Listener new],
     other = [Listener new];
  nonce = [NSString stringWithUTF8String:arg];
  [d addObserver:t selector:@selector(coalesce:) name:n object:o];
  [d addObserver:t
                selector:@selector(hold:)
                    name:n
                  object:o
      suspensionBehavior:3];
  [d addObserver:t
                selector:@selector(wrong:)
                    name:n
                  object:o
      suspensionBehavior:1];
  [d addObserver:t
                selector:@selector(urgent:)
                    name:n
                  object:o
      suspensionBehavior:4];
  [d addObserver:t
        selector:@selector(wrong:)
            name:@"org.yunx.removed"
          object:0];
  [d addObserver:other selector:@selector(wrong:) name:0 object:0];
  [l addObserver:t selector:@selector(wrong:) name:n object:0];
  [d setSuspended:1];
  char *argv[] = {exe, "broadcast", arg, 0}, *env[] = {0};
  int pid, st = -1;
  if (posix_spawn(&pid, exe, 0, 0, argv, env) || waitpid(pid, &st, 0) != pid ||
      st != 0)
    return 42;
  [d removeObserver:t name:@"org.yunx.removed" object:0];
  [d removeObserver:other];
  for (int i = 0; i < 6; i++)
    CFRunLoopRunInMode(kCFRunLoopDefaultMode, 0, 1);
  if (urgents != 12 || wrong || held || coalesced)
    return 43;
  [d setSuspended:0];
  for (int i = 0; i < 6; i++)
    CFRunLoopRunInMode(kCFRunLoopDefaultMode, 0, 1);
  [d removeObserver:t];
  [l removeObserver:t];
  [d postNotificationName:n object:o userInfo:0];
  CFRunLoopRunInMode(kCFRunLoopDefaultMode, 0, 1);
  return !wrong && held == 12 && coalesced == 2 && urgents == 12 ? 0 : 44;
}
#include "general.m"
int main(int argc, char **argv) {
  if (argc == 2 && argv[1][0] == 't')
    return theme();
  if (argc < 2 || !early_ok)
    return 30;
  if (argv[1][0] == 'u')
    return NSApplicationMain(argc, argv);
  if (argv[1][0] == 'k')
    return observation();
  if (argv[1][0] == 'z')
    return defaults();
  if (argv[1][0] == 'd')
    return dispatch();
  if (argv[1][0] == 'n') {
    if (NSApplicationMain(argc, argv))
      return 36;
    return (awake == 1 && routed == 2) ? 0 : 37;
  }
  if (argc == 3 && argv[1][0] == 'r')
    return receive(argv[0], argv[2]);
  if (argc == 3 && argv[1][0] == 'b')
    return broadcast(argv[2]);
  return 45;
}
