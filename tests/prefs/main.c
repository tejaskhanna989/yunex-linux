typedef void *Ref;
typedef unsigned long U;
extern Ref CFStringCreateWithCString(Ref, const char *, unsigned),
    CFPreferencesCopyAppValue(Ref, Ref);
extern void CFPreferencesSetAppValue(Ref, Ref, Ref), CFRelease(Ref);
extern unsigned char CFPreferencesAppSynchronize(Ref),
    CFStringGetCString(Ref, char *, U, unsigned);
extern Ref kCFPreferencesCurrentApplication;
extern int notify_post(const char *);
extern long write(int, const void *, U);
int main(int argc, char **argv) {
  if (argc != 3)
    return 17;
  Ref dom = kCFPreferencesCurrentApplication,
      key = CFStringCreateWithCString(0, "round-trip", 0x08000100);
  if (argv[1][0] == 's') {
    Ref v = CFStringCreateWithCString(0, argv[2], 0x08000100);
    CFPreferencesSetAppValue(key, v, dom);
    CFRelease(v);
    if (!CFPreferencesAppSynchronize(dom) || notify_post("org.yunx.changed"))
      return 18;
  } else {
    Ref v = CFPreferencesCopyAppValue(key, dom);
    char buf[128];
    if (!v || !CFStringGetCString(v, buf, sizeof(buf), 0x08000100))
      return 19;
    unsigned i = 0;
    for (; argv[2][i] && buf[i] == argv[2][i]; i++) { /* compare */
    }
    if (!i || buf[i] || argv[2][i] || write(1, buf, i) != i)
      return 20;
    CFRelease(v);
  }
  CFRelease(key);
  return 0;
}
