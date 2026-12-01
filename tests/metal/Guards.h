extern char _dispatch_main_q;
extern Ref dispatch_get_main_queue(void),
    dispatch_queue_create(const char *, void *);
extern Ref objc_retain(Ref), objc_autorelease(Ref),
    objc_autoreleasePoolPush(void);
extern void objc_release(Ref), objc_autoreleasePoolPop(Ref);
extern int pthread_mutex_init(void *, void *), pthread_mutex_lock(void *),
    pthread_mutex_unlock(void *), pthread_mutex_destroy(void *);
extern Ref swift_getObjCClassMetadata(Ref),
    swift_getExistentialTypeMetadata(U, Ref, U, Ref *),
    swift_allocObject(Ref, U, U), swift_retain(Ref);
extern U malloc_size(Ref);
extern void swift_release(Ref);
extern Ref objc_getProtocol(const char *);
static int guards(void) {
  Ref q = dispatch_get_main_queue(), pool = objc_autoreleasePoolPush();
  if (q != &_dispatch_main_q || objc_autorelease(objc_retain(q)) != q)
    return 81;
  objc_release(q);
  Ref tmp = dispatch_queue_create("org.example.transfer", 0);
  if (!tmp || tmp == q || objc_autorelease(objc_retain(tmp)) != tmp)
    return 82;
  objc_release(tmp);
  objc_autoreleasePoolPop(pool);
  if (pthread_mutex_lock(0) != 22 || pthread_mutex_init(0, 0) ||
      pthread_mutex_init(0, 0) != 16 || pthread_mutex_lock(0) ||
      pthread_mutex_unlock(0) || pthread_mutex_destroy(0) ||
      pthread_mutex_destroy(0) != 22)
    return 83;
  Ref invalid = (Ref)0x172239b4;
  Ref cm = swift_getObjCClassMetadata(invalid),
      pm = swift_getExistentialTypeMetadata(1, 0, 1, &invalid);
  if (!cm || !pm || *(U *)pm != 0x300 || cm == pm || !((Ref *)cm)[-1] ||
      cm != swift_getObjCClassMetadata(invalid) ||
      objc_getProtocol((char *)invalid))
    return 84;
  for (int i = 0; i != 3; i++) {
    Ref *p = swift_allocObject(i == 0 ? 0 : i == 1 ? invalid : cm, 48, 7);
    if (!p || !p[0] || p[0] == invalid || p[2] || p[5] ||
        malloc_size(p) != 48 || swift_retain(p) != p)
      return 85;
    p[5] = (Ref)9;
    swift_release(p);
    swift_release(p);
    if (malloc_size(p))
      return 86;
  }
  return 0;
}
