/* SDK-free executable ABI test. None of these sources are used to draw the
   Firefox, EdenMath or Puzzles windows. Returns a distinct failure per check.
 */
typedef unsigned long U;
typedef long L;
typedef unsigned I;
typedef unsigned short H;
typedef struct {
  U id;
  short filter;
  H flags;
  I fflags;
  L data;
  U user;
} Ev;
typedef struct {
  Ev e;
  U ext[2];
} Ev64;
typedef struct {
  U id;
  short filter;
  H flags;
  I qos;
  U user;
  I fflags, xf;
  L data;
  U ext[4];
} QoS;
extern int pipe(int *), close(int), getpid(void),
    pthread_create(U *, void *, void *(*)(void *), void *),
    pthread_join(U, void **);
extern L write(int, const void *, U), read(int, void *, U);
extern U mach_absolute_time(void);
extern int kqueue(void), kevent(int, const Ev *, int, Ev *, int, const L *),
    kevent64(int, const Ev64 *, int, Ev64 *, int, I, const L *),
    kevent_qos(int, const QoS *, int, QoS *, int, void *, void *, I);
extern int __ulock_wait(I, volatile I *, U, I),
    __ulock_wake(I, volatile I *, U);
static volatile I word = 5;
static int woke = 0;
static void *waiter(void *x) {
  int r = __ulock_wait(1, &word, 5, 500000);
  woke = (r >= 0 && word == 9);
  return x;
}
static L trap2(U n, U a, U b, int *carry) {
  unsigned char cf;
  __asm__ volatile("syscall; setc %1"
                   : "+a"(n), "=qm"(cf)
                   : "D"(a), "S"(b)
                   : "rcx", "r11", "cc", "memory");
  *carry = cf;
  return (L)n;
}
static U nanotime(volatile unsigned char *cp) {
  unsigned lo, hi;
  __asm__ volatile("lfence; rdtsc" : "=a"(lo), "=d"(hi)::"memory");
  U t = ((U)hi << 32) | lo;
  return *(volatile U *)(cp + 0x60) +
         (U)(((unsigned __int128)(t - *(volatile U *)(cp + 0x50)) *
              *(volatile I *)(cp + 0x58)) >>
             32);
}
extern int pthread_key_create(U *, void (*)(void *)), pthread_key_delete(U),
    pthread_setspecific(U, const void *);
extern void *pthread_getspecific(U);
extern void os_unfair_lock_lock(I *), os_unfair_lock_unlock(I *);
extern int open(const char *, int, ...), dup(int);
extern L lseek(int, L, int);
extern void *mmap(void *, U, int, int, int, L);
extern int madvise(void *, U, int), munmap(void *, U);
extern void *os_log_create(const char *, const char *);
extern void _os_log_impl(void *, void *, unsigned char, const char *,
                         const void *, unsigned);
extern int sandbox_init(const char *, U, char **);
extern int *__error(void);
static U key;
static I lock;
static int dtors = 0, acquired = 0;
static void dtor(void *v) {
  if (v == (void *)7)
    dtors++;
}
static void *tsd(void *x) {
  if (pthread_getspecific(key) || pthread_setspecific(key, (void *)7) ||
      pthread_getspecific(key) != (void *)7)
    return (void *)1;
  os_unfair_lock_lock(&lock);
  acquired++;
  os_unfair_lock_unlock(&lock);
  return x;
}
int main(int argc, char **argv) {
  if (argc != 1)
    return 9;
  int c;
  L v = trap2(0x2000014, 0, 0, &c);
  if (c || v != getpid())
    return 11;
  v = trap2(0x2000006, 234, 0, &c);
  if (!c || v != 9)
    return 12;
  I tb[2] = {0};
  v = trap2(0x1000059, (U)tb, 0, &c);
  if (c || v || tb[0] != tb[1] || tb[0] != 1)
    return 13;
  volatile unsigned char *cp = (void *)0x7fffffe00000UL;
  if (cp[0] != 'c' || cp[0xe] != 't' || cp[0x1e] != 14 || cp[0x4e] != 12 ||
      !cp[0x34] || !(cp[0x20] & 4))
    return 14;
  U before = mach_absolute_time();
  if (*(volatile I *)(cp + 0x68)) {
    U sample = nanotime(cp), after = mach_absolute_time();
    if (sample + 15000000 < before || sample > after + 15000000)
      return 15;
  }
  int q = kqueue(), p[2];
  if (q < 0 || pipe(p))
    return 16;
  Ev add = {(U)p[0], -1, 1 | 32, 0, 0, 0x43212221}, out;
  L t[2] = {0, 300000000}, zero[2] = {0, 0};
  if (kevent(q, &add, 1, &out, 1, zero) != 0 || write(p[1], "yes", 3) != 3)
    return 17;
  if (kevent(q, 0, 0, &out, 1, t) != 1 || out.id != (U)p[0] ||
      out.filter != -1 || out.data != 3 || out.user != add.user)
    return 18;
  char b[4];
  if (read(p[0], b, 3) != 3 || b[1] != 'e')
    return 19;
  add.flags = 2 | 64;
  if (kevent(q, &add, 1, &out, 1, zero) != 1 || out.flags != 0x4000 || out.data)
    return 20;
  Ev64 timer = {{923, -7, 1 | 16, 0, 8, 0xcafe}, {0, 0}}, r64;
  before = mach_absolute_time();
  if (kevent64(q, &timer, 1, &r64, 1, 0, t) != 1 || r64.e.filter != -7 ||
      r64.e.data < 1 || r64.e.user != 0xcafe ||
      mach_absolute_time() - before < 7000000)
    return 21;
  if (kevent64(q, 0, 0, &r64, 1, 1, 0) != 0)
    return 22;
  QoS u = {0};
  u.id = 76;
  u.filter = -10;
  u.flags = 1 | 32;
  u.user = 0x2266;
  u.fflags = 0xc1000042;
  QoS res;
  if (kevent_qos(q, &u, 1, &res, 1, 0, 0, 1) != 1 || res.user != u.user ||
      res.fflags != 0x42 || res.id != 76)
    return 23;
  if (close(q) || close(p[0]) || close(p[1]))
    return 24;
  if (__ulock_wait(1, &word, 1, 1000) != 0 ||
      __ulock_wait(0x1000001, &word, 5, 6000) != -60)
    return 25;
  U handle;
  void *rc = 0;
  if (pthread_create(&handle, 0, waiter, (void *)12))
    return 26;
  /* Drive the scheduler before changing the wait word. */
  extern int sched_yield(void);
  if (sched_yield()) return 68;
  word = 9;
  if (__ulock_wake(1, &word, 0) || pthread_join(handle, &rc) ||
      rc != (void *)12 || !woke)
    return 27;
  if (__ulock_wake(0x1000001, &word, 0) != -2)
    return 28;
  if (pthread_key_create(&key, dtor) || pthread_setspecific(key, (void *)19))
    return 30;
  for (int i = 0; i < 12; i++) {
    os_unfair_lock_lock(&lock);
    if (pthread_create(&handle, 0, tsd, (void *)8) || acquired != i)
      return 31;
    os_unfair_lock_unlock(&lock);
    if (pthread_join(handle, &rc) || rc != (void *)8 || acquired != i + 1 ||
        dtors != i + 1 || pthread_getspecific(key) != (void *)19)
      return 32;
  }
  if (pthread_key_delete(key))
    return 33;
  int a = open(argv[0], 0), other = open(argv[0], 0), alias = dup(a);
  if (a < 0 || other < 0 || alias < 0)
    return 34;
  if (read(a, b, 4) != 4 || (unsigned char)b[0] != 0xcf ||
      lseek(alias, 0, 1) != 4 || lseek(other, 0, 1) != 0 ||
      lseek(alias, -4, 1) != 0 || lseek(a, 0, 1) != 0)
    return 35;
  unsigned char *map = mmap(0, 64, 1, 1, a, 0);
  if ((L)map == -1 || madvise(map, 64, 3) || map[0] != 0xcf || map[1] != 0xfa ||
      munmap(map, 64))
    return 36;
  if (close(a) || close(other) || close(alias))
    return 37;
  void *log = os_log_create("org.yunx.test", "abi");
  _os_log_impl(0, log, 0, "finished ABI checks", 0, 0);
  if (sandbox_init("unsupported", 0, 0) != -1 || *__error() != 45)
    return 38;
  const char s[] = "Darwin traps, commpage, pipe readiness, timer, user event "
                   "and waited thread OK\n";
  if (write(1, s, sizeof(s) - 1) != (L)sizeof(s) - 1)
    return 29;
  return 0;
}
