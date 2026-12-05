/* Headerless Intel guest consumer. The pixel pattern, IPC messages, helper
   fault and checks below all execute as Darwin machine code. */
#include "../Surface-source/API.h"
typedef unsigned I;
extern int mach_msg_send(void *), bootstrap_look_up(I, const char *, I *),
    fork(void);
extern void _exit(int);
extern Ref CFLocaleCopyPreferredLanguages(void), CFArrayGetValueAtIndex(Ref, L);
extern L CFArrayGetCount(Ref);
extern char CFStringGetCString(Ref, char *, L, I);
@interface NSLocale : NSObject
+ (id)preferredLanguages;
@end
extern Ref swift_getTypeByMangledNameInContext(const char *, U, void *, void *);
extern Ref xpc_dictionary_create(const char **, Ref *, U),
    xpc_connection_create_mach_service(const char *, void *, U),
    xpc_connection_send_message_with_reply_sync(Ref, Ref);
extern void xpc_connection_resume(Ref),
    xpc_dictionary_set_string(Ref, const char *, const char *),
    xpc_release(Ref);
extern L xpc_dictionary_get_int64(Ref, const char *);
@interface NSNumber : NSObject
+ (id)numberWithInteger:(L)x;
@end
@interface NSScreen : NSObject
+ (id)mainScreen;
- (Rect)frame;
- (double)backingScaleFactor;
@end
@interface NSFileManager : NSObject
+ (id)defaultManager;
- (char)fileExistsAtPath:(id)p isDirectory:(char *)is;
@end
@interface NSWorkspace : NSObject
+ (id)sharedWorkspace;
- (id)runningApplications;
@end
@interface CAMetalLayer : NSObject
+ (id)layer;
- (void)setContents:(id)surf;
@end
@interface CATransaction : NSObject
+ (void)begin;
+ (void)commit;
+ (void)setDisableActions:(char)b;
+ (char)disableActions;
@end
@interface NSView (Layer)
- (void)setLayer:(id)l;
- (NSWindow *)window;
@end
extern Ref IOSurfaceCreate(Ref), IOSurfaceGetBaseAddress(Ref),
    IOSurfaceLookup(I);
extern I IOSurfaceGetID(Ref);
extern U IOSurfaceGetWidth(Ref), IOSurfaceGetHeight(Ref),
    IOSurfaceGetBytesPerRow(Ref);
extern int IOSurfaceLock(Ref, I, I *), IOSurfaceUnlock(Ref, I, I *);
extern const Ref kIOSurfaceWidth, kIOSurfaceHeight, kIOSurfaceBytesPerRow,
    kIOSurfaceBytesPerElement;
@protocol SpareType
- (id)spare:(id)p;
@end
@interface Spare : NSObject <SpareType>
@end
@implementation Spare
- (id)spare:(id)p {
  return p;
}
@end
static const char *handoff = "org.yunx.test.right-handoff";
static int refused(I srv) {
  I rx = 0, b[16] = {19 | 21 << 8, 24, srv, 0, 0, 31337};
  if (mach_port_allocate(1, 1, &rx))
    return 1;
  b[3] = rx;
  return mach_msg(b, 0x103, 24, sizeof(b), rx, 2000, 0) || b[1] != 36 ||
         b[3] != rx || b[5] != 31437 || b[7] != 1 || (int)b[8] != -303;
}
static int child(void) {
  I dir = 0, system = 0;
  if (bootstrap_look_up(bootstrap_port, handoff, &dir) ||
      bootstrap_look_up(bootstrap_port, "com.apple.runningboardd", &system))
    return 17;
  I m[10] = {0x80000000u | 19, 40, dir, 0, 0, 4001, 1, system, 0, 19 << 16};
  if (mach_msg_send(m))
    return 18;
  __builtin_trap();
}
static char *saved_path;
static I receive_name;
static int spawn_round(void) {
  int st = -1;
  char *path = saved_path;
  I parent = receive_name;
  char *argv[] = {path, "child", 0}, *env[] = {0};
  int pid = -1;
  if (posix_spawn(&pid, path, 0, 0, argv, env))
    return 24;
  I m[16] = {0};
  if (mach_msg(m, 0x102, 0, sizeof(m), parent, 2500, 0) || m[5] != 4001 ||
      m[6] != 1 || m[9] != 17 << 16 || refused(m[7]))
    return 25;
  if (waitpid(pid, &st, 0) != pid || st != 125 << 8)
    return 26;
  return 0;
}
static int pipeline(char *path) {
  I parent = 0, svc = 0;
  if (mach_port_allocate(1, 1, &parent) ||
      bootstrap_register(bootstrap_port, handoff, parent) ||
      bootstrap_look_up(bootstrap_port, "com.apple.securityd", &svc))
    return 21;
  int sub = fork(), st = -1;
  if (sub < 0)
    return 22;
  if (!sub)
    _exit(refused(svc) ? 28 : 37);
  if (waitpid(sub, &st, 0) != sub || st != 37 << 8)
    return 23;
  saved_path = path;
  receive_name = parent;
  return spawn_round();
}
static int services(void) {
  const char *services[] = {"com.apple.cfprefsd.xpc.agent", "com.apple.notifyd",
                            "com.apple.distnoted.xpc.agent",
                            "com.apple.runningboardd", "com.apple.securityd"};
  for (int i = 0; i < 5; i++) {
    Ref c = xpc_connection_create_mach_service(services[i], 0, 0),
        d = xpc_dictionary_create(0, 0, 0);
    if (!c || !d)
      return 31;
    xpc_connection_resume(c);
    xpc_dictionary_set_string(d, "op", "ping");
    Ref r = xpc_connection_send_message_with_reply_sync(c, d);
    if (!r || xpc_dictionary_get_int64(r, "code") ||
        xpc_dictionary_get_int64(r, "protocol") != 1)
      return 32;
    xpc_release(r);
    if (i == 4) {
      xpc_dictionary_set_string(d, "op", "authorize");
      r = xpc_connection_send_message_with_reply_sync(c, d);
      if (!r || xpc_dictionary_get_int64(r, "osstatus") != -60005)
        return 33;
      xpc_release(r);
    }
    xpc_release(d);
    xpc_release(c);
  }
  return 0;
}
static int values(void) {
  Ref a = CFLocaleCopyPreferredLanguages(), l = CFArrayGetValueAtIndex(a, 0);
  char b[64];
  if (!a || !l || CFArrayGetCount(a) != 1 || CFArrayGetCount(0) ||
      CFArrayGetValueAtIndex(0, -1) ||
      !CFStringGetCString(l, b, sizeof(b), 0x08000100) || !b[0] ||
      CFArrayGetValueAtIndex([NSLocale preferredLanguages], 0) != l)
    return 41;
  CFRelease(a);
  Ref *md = swift_getTypeByMangledNameInContext("Si", 2, 0, 0);
  if (!md || !md[-1] || !md[1] ||
      swift_getTypeByMangledNameInContext((void *)1, 2, 0, 0) ||
      swift_getTypeByMangledNameInContext("unknown", 7, 0, 0))
    return 42;
  Ref *foreign = swift_getTypeByMangledNameInContext("So8NSObjectC", 12, 0, 0);
  extern Class swift_getObjCClassFromMetadata(Ref);
  extern Class objc_getClass(const char *);
  if (!foreign || (U)foreign[0] != 0x305 ||
      swift_getObjCClassFromMetadata(foreign) != objc_getClass("NSObject"))
    return 44;
  extern const char storage_mangling[];
  extern Ref swift_allocObject(Ref, U, U), swift_retain(Ref);
  extern void swift_release(Ref);
  extern U malloc_size(Ref);
  Ref *cls = swift_getTypeByMangledNameInContext(storage_mangling, 19, 0, 0);
  if (!cls || *(I *)((char *)cls + 48) != 32 ||
      *(unsigned short *)((char *)cls + 52) != 7)
    return 45;
  Ref *arr = swift_allocObject(cls, 48, 7);
  if (!arr || arr[0] != cls || malloc_size(arr) != 48)
    return 46;
  arr[2] = (Ref)2;
  arr[3] = (Ref)5;
  arr[4] = [NSObject new];
  arr[5] = [NSObject new];
  if (swift_retain(arr) != arr)
    return 47;
  swift_release(arr);
  swift_release(arr);
  if (malloc_size(arr))
    return 48;
  Ref *v = md[-1];
  U dst[3] = {0x1234, 0, 0x5678}, src = 0x932781256abUL;
  if (((U *)v)[8] != 8 ||
      ((Ref(*)(Ref, Ref, Ref))v[2])(dst + 1, &src, md) != dst + 1 ||
      dst[1] != src || dst[0] != 0x1234 || dst[2] != 0x5678)
    return 43;
  return 0;
}
#include "../metal/Guards.h"
#include "../metal/Guest.h"
#include "Compatibility.h"
#include "Growth.h"
static Ref surf;
static unsigned phase;
static unsigned colour(unsigned x, unsigned y) {
  return 0xff000000u | (((x * 13 + 17 + phase * 31) & 255) << 16) |
         (((y * 19 + 3 + phase * 47) & 255) << 8) |
         ((x * 3 + y * 7 + phase * 83) & 255);
}
static int writepixels(void) {
  I seed = 0, after = 0;
  if (IOSurfaceLock(surf, 0, &seed))
    return 0;
  unsigned char *b = IOSurfaceGetBaseAddress(surf);
  for (I y = 0; y < 48; y++)
    for (I x = 0; x < 80; x++)
      ((I *)(b + 336 * y))[x] = colour(x, y);
  return !IOSurfaceUnlock(surf, 0, &after) && after != seed;
}
@interface Pattern : NSView
@end
@implementation Pattern
- (void)mouseDown:(id)e {
  (void)e;
  [CATransaction begin];
  [CATransaction setDisableActions:1];
  if (spawn_round())
    return; // fault a second helper WHILE this window is mapped
  phase++;
  if (writepixels() && !show_frame() && [CATransaction disableActions])
    [[self window] setTitle:@"Surface phase two"];
  [CATransaction commit];
}
@end
static int draw(void) {
  NSApplication *a = [NSApplication sharedApplication];
  NSScreen *sc = [NSScreen mainScreen];
  Rect screen = [sc frame];
  if (!sc || screen.size.w < 200 || screen.size.h < 120 ||
      [sc backingScaleFactor] != 1.)
    return 51;
  char isdir = 0;
  if (![[NSFileManager defaultManager] fileExistsAtPath:@"/private/tmp"
                                            isDirectory:&isdir] ||
      !isdir ||
      CFArrayGetCount([[NSWorkspace sharedWorkspace] runningApplications]) != 1)
    return 52;
  const void *keys[] = {kIOSurfaceWidth, kIOSurfaceHeight,
                        kIOSurfaceBytesPerElement, kIOSurfaceBytesPerRow};
  const void *vals[] = {
      [NSNumber numberWithInteger:80], [NSNumber numberWithInteger:48],
      [NSNumber numberWithInteger:4], [NSNumber numberWithInteger:336]};
  Ref d = CFDictionaryCreate(0, keys, vals, 4, 0, 0);
  surf = IOSurfaceCreate(d);
  CFRelease(d);
  if (!surf || IOSurfaceGetWidth(surf) != 80 ||
      IOSurfaceGetHeight(surf) != 48 || IOSurfaceGetBytesPerRow(surf) != 336 ||
      IOSurfaceLookup(IOSurfaceGetID(surf)) != surf || !writepixels())
    return 53;
  CFRelease(surf);
  Rect r = {{0, 0}, {160, 96}};
  NSWindow *w = [[NSWindow alloc] initWithContentRect:r
                                            styleMask:3
                                              backing:2
                                                defer:0];
  Pattern *v = [[Pattern alloc] initWithFrame:r];
  CAMetalLayer *l = [CAMetalLayer layer];
  [l setContents:(id)surf];
  int rc = resources(surf);
  if (rc)
    return rc;
  layer = l;
  [l setDevice:device];
  if ([l device] != device)
    return 72;
  [v setLayer:l];
  [w setContentView:v];
  [w setTitle:@"Guest IOSurface"];
  [w makeKeyAndOrderFront:0];
  if ((rc = show_frame()))
    return rc;
  [a run];
  CFRelease(surf);
  return 0;
}
int main(int argc, char **argv) {
  if (argc != 2)
    return 2;
  if (argv[1][0] == 'S')
    return native_set(argv[1][1]);
  if (argv[1][0] == 'V')
    return virtual_memory(argv[1][1]);
  if (argv[1][0] == 'D')
    return loader_modes(argv[0]);
  if (argv[1][0] == 'L')
    return finite_calls();
  if (argv[1][0] == 'v')
    return fallback_values();
  if (argv[1][0] == 'q')
    return supported_queries();
  if (argv[1][0] == 'b')
    return bad_value(argv[1][1]);
  if (argv[1][0] == 'w')
    return write_check(argv[1][1]);
  if (argv[1][0] == 'c')
    return child();
  if (argv[1][0] == 'a')
    return guards();
  if (argv[1][0] == 'm' || argv[1][0] == 'z') {
    const void *keys[] = {kIOSurfaceWidth, kIOSurfaceHeight};
    const void *vals[] = {[NSNumber numberWithInteger:80],
                          [NSNumber numberWithInteger:48]};
    Ref dict = CFDictionaryCreate(0, keys, vals, 2, 0, 0);
    Ref surface = IOSurfaceCreate(dict);
    if (!surface)
      return 59;
    int rc = resources(surface);
    if (rc)
      return rc;
    if (argv[1][0] == 'z') {
      id cmd = [queue commandBuffer];
      [cmd computeCommandEncoder];
      [cmd commit];
      return 89;
    }
    CFRelease(surface);
    CFRelease(dict);
    return 0;
  }
  if (argv[1][0] == 'x') {
    Ref bad[8] = {0};
    swift_allocObject(bad, 32, 7);
    return 87;
  }
  if (argv[1][0] == 'y') {
    objc_retain((Ref)0x172239b4);
    return 88;
  }
  int rc = values();
  if (rc)
    return rc;
  rc = services();
  if (rc)
    return rc;
  rc = pipeline(argv[0]);
  return rc || argv[1][0] != 'g' ? rc : draw();
}
