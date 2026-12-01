// Included by probe.m. Each check runs in the Intel application, not a Python
// mock.
@protocol OptionalMetric
@optional
- (Triple)missingTriple;
@end
@interface Gauge : NSObject <OptionalMetric> {
@public
  long units_;
  id other_;
}
- (long)units;
- (void)setUnits:(long)value;
- (id)other;
- (void)setOther:(id)o;
- (long double)exact:(long)x;
@end
@implementation Gauge
- (long)units {
  return units_;
}
- (void)setUnits:(long)value {
  units_ = value;
}
- (id)other {
  return other_;
}
- (void)setOther:(id)o {
  other_ = o;
}
- (long double)exact:(long)x {
  return (long double)x + 0.125L;
}
@end
@interface GaugeSub : Gauge
@end
@implementation GaugeSub
- (long double)exact:(long)x {
  return (long double)x + 0.375L;
}
@end
@interface NSObject (Observation)
- (void)addObserver:(id)observer
         forKeyPath:(id)path
            options:(U)opts
            context:(void *)ctx;
- (void)removeObserver:(id)observer forKeyPath:(id)path context:(void *)ctx;
- (void)removeObserver:(id)observer forKeyPath:(id)path;
- (void)willChangeValueForKey:(id)key;
- (void)didChangeValueForKey:(id)key;
@end
extern id NSKeyValueChangeKindKey, NSKeyValueChangeOldKey,
    NSKeyValueChangeNewKey, NSKeyValueChangeNotificationIsPriorKey;
static Gauge *rootGauge;
static int calls, invalid;
static struct {
  long ctx, old, new, prior;
} events[16];
@interface MeterObserver : NSObject
@end
@implementation MeterObserver
- (void)observeValueForKeyPath:(id)key
                      ofObject:(id)obj
                        change:(NSDictionary *)change
                       context:(void *)ctx {
  int i = calls++;
  if (i >= 16) {
    invalid = 1;
    return;
  }
  if (obj != rootGauge ||
      ![key isEqualToString:ctx == (void *)3 ? @"other.units" : @"units"] ||
      [[change objectForKey:NSKeyValueChangeKindKey] intValue] != 1)
    invalid = 1;
  id old = [change objectForKey:NSKeyValueChangeOldKey],
     new = [ change objectForKey : NSKeyValueChangeNewKey ];
  events[i].ctx = (long)ctx;
  events[i].old = old ? [old intValue] : -1;
  events[i].new = new ? [ new intValue ] : -1;
  events[i].prior =
      [[change objectForKey:NSKeyValueChangeNotificationIsPriorKey] intValue];
}
@end
static int checkEvent(int i, int ctx, int old, int new, int prior) {
  return i < calls && events[i].ctx == ctx && events[i].old == old &&
         events[i].new == new && events[i].prior == prior;
}
static int observation(void) {
  void *pool = objc_autoreleasePoolPush();
  Gauge *g = rootGauge = [GaugeSub new];
  id t = [MeterObserver new];
  g->units_ = 5;
  [g addObserver:t forKeyPath:@"units" options:15 context:(void *)1];
  [g addObserver:t forKeyPath:@"units" options:1 context:(void *)2];
  if (!checkEvent(0, 1, -1, 5, 0))
    return 51;
  [g willChangeValueForKey:@"units"];
  g->units_ = 7;
  [g didChangeValueForKey:@"units"];
  if (!checkEvent(1, 1, 5, -1, 1) || !checkEvent(2, 1, 5, 7, 0) ||
      !checkEvent(3, 2, -1, 7, 0))
    return 52;
  [g removeObserver:t forKeyPath:@"units" context:(void *)2];
  [g setUnits:13];
  if (!checkEvent(4, 1, 7, -1, 1) || !checkEvent(5, 1, 7, 13, 0))
    return 53;
  [g removeObserver:t forKeyPath:@"units"];
  [g setUnits:21];
  Gauge *a = [Gauge new], *b = [Gauge new];
  [a setUnits:1];
  [b setUnits:9];
  [g setOther:a];
  [g addObserver:t forKeyPath:@"other.units" options:3 context:(void *)3];
  [a setUnits:4];
  [g setOther:b];
  [a setUnits:8];
  [b setUnits:17];
  [g removeObserver:t forKeyPath:@"other.units"];
  [b setUnits:22];
  objc_autoreleasePoolPop(pool);
  return !invalid && calls == 9 && checkEvent(6, 3, 1, 4, 0) &&
                 checkEvent(7, 3, 4, 9, 0) && checkEvent(8, 3, 9, 17, 0)
             ? 0
             : 54;
}
extern long double fpSend(id, SEL, long) __asm__("_objc_msgSend_fpret");
extern long double fpSuper(Super *, SEL, long) __asm__("_objc_msgSendSuper");
extern void *sretSend(void *, id, SEL) __asm__("_objc_msgSend_stret");
extern id superSend(Super *, SEL) __asm__("_objc_msgSendSuper2");
extern double doubleSend(id, SEL) __asm__("_objc_msgSend");
extern Class optionalClass(void) __asm__("_YXOptionalClass");
static int defaults(void) {
  GaugeSub *p = [GaugeSub new];
  Class g = objc_getClass("Gauge");
  Super s = {p, g};
  Super s2 = {p, object_getClass(p)};
  if (!g || optionalClass() || objc_getClass("YXAbsentSubclass"))
    return 60;
  if (fpSend(p, @selector(exact:), 17) != 17.375L ||
      fpSuper(&s, @selector(exact:), 17) != 17.125L)
    return 61;
  for (int j = 0; j < 3; j++) {
    volatile long double val =
                             fpSend(p, @selector(unimplementedPrecision:), -1),
                         nilVal = fpSend(0, @selector(exact:), 43);
    if (val != 0.0L || nilVal != 0.0L)
      return 62;
    if (basicMsg(p, @selector(unimplementedScalar)) ||
        basicMsg((id)g, @selector(unimplementedClassMethod)) ||
        doubleSend(p, @selector(unimplementedDouble)) != 0.0 ||
        superSend(&s2, @selector(unimplementedSuper)))
      return 63;
    volatile struct {
      U left;
      Triple value;
      U right;
    } z = {0x0123456789abcdefUL, {3, 9, 8}, 0x987654321abcdefUL};
    if (sretSend((void *)&z.value, p, @selector(missingTriple)) != &z.value ||
        z.value.a || z.value.b || z.value.c || z.left != 0x0123456789abcdefUL ||
        z.right != 0x987654321abcdefUL)
      return 64;
    z.value.a = 51;
    if (sretSend((void *)&z.value, p, @selector(unknownExtent)) != &z.value ||
        z.value.a != 51 || z.right != 0x987654321abcdefUL)
      return 65;
  }
  return 0;
}

@interface NSAppearance : NSObject
+ (id)appearanceNamed:(id)name;
- (id)name;
- (id)bestMatchFromAppearancesWithNames:(id)names;
@end
@interface NSApplication (Theme)
+ (id)sharedApplication;
- (id)effectiveAppearance;
- (void)setAppearance:(id)v;
@end
extern id NSAppearanceNameAqua, NSAppearanceNameDarkAqua;
extern long sysconf(int);
extern int *__error(void);
static int theme(void) {
  if (sysconf(29) != 4096 || sysconf(57) < 1 || sysconf(58) != sysconf(57) ||
      sysconf(999999) != -1 || *__error() != 22)
    return 74;
  NSApplication *a = [NSApplication sharedApplication];
  id light = [a effectiveAppearance],
     dark = [NSAppearance appearanceNamed:NSAppearanceNameDarkAqua];
  id names = @[ NSAppearanceNameDarkAqua, NSAppearanceNameAqua ];
  if (!light || !dark || light == dark ||
      [light name] != NSAppearanceNameAqua ||
      [light bestMatchFromAppearancesWithNames:names] != NSAppearanceNameAqua)
    return 71;
  [a setAppearance:dark];
  if ([a effectiveAppearance] != dark ||
      [dark bestMatchFromAppearancesWithNames:names] !=
          NSAppearanceNameDarkAqua)
    return 72;
  [a setAppearance:0];
  return [a effectiveAppearance] == light ? 0 : 73;
}
