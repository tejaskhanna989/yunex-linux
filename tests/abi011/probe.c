/* SDK-free Intel Darwin guest: ARC pass-through and actual mutex ownership. */
typedef unsigned long U;
extern void *NSPDFPboardType, *NSURLPboardType, *NSInkTextPboardType;
extern void *malloc(U), *calloc(U,U), *realloc(void *,U);
extern void free(void *);
extern char *strdup(const char *), *strstr(const char *,const char *);
extern int test_rtti(int);
extern int execvp(const char *,char *const *);
typedef __builtin_va_list guest_va;
extern int vsnprintf(char *,U,const char *,guest_va), snprintf(char *,U,const char *,...);
extern int vswprintf(int *,U,const int *,guest_va);
static int wformat(int *p,U n,const int *f,...) { guest_va ap; __builtin_va_start(ap,f); int r=vswprintf(p,n,f,ap); __builtin_va_end(ap); return r; }
static int vformat(char *p,U n,const char *f,...) { guest_va ap; __builtin_va_start(ap,f); int r=vsnprintf(p,n,f,ap); __builtin_va_end(ap); return r; }

extern void uuid_generate(unsigned char *);
extern int ftruncate(int,long);
extern long lseek(int,long,int);
extern const char *mach_error_string(int);
extern int mach_port_allocate(unsigned,int,unsigned *), mach_port_extract_right(unsigned,unsigned,unsigned,unsigned *,unsigned *);
extern int mach_port_deallocate(unsigned,unsigned), mach_port_mod_refs(unsigned,unsigned,int,int);
extern int mach_port_insert_member(unsigned,unsigned,unsigned), mach_port_extract_member(unsigned,unsigned,unsigned);
extern int mach_msg(void *,unsigned,unsigned,unsigned,unsigned,unsigned,unsigned);
struct kev { U ident; short filter; unsigned short flags; unsigned fflags; long data; U udata; };
extern int kqueue(void), kevent(int,const struct kev *,int,struct kev *,int,const void *);
extern const char *bootstrap_strerror(int);
extern unsigned bootstrap_port;
extern U vm_page_size, vm_page_mask, vm_kernel_page_size, vm_kernel_page_mask;
extern int vm_page_shift, vm_kernel_page_shift;
extern int mach_make_memory_entry_64(unsigned,U *,U,int,unsigned *,unsigned);
extern int bootstrap_check_in(unsigned,const char *,unsigned *), bootstrap_look_up(unsigned,const char *,unsigned *);
extern int mach_port_request_notification(unsigned,unsigned,int,unsigned,unsigned,int,unsigned *);

extern void stream_init(void *) __asm__("__ZNSt3__115basic_streambufIcNS_11char_traitsIcEEEC2Ev");
extern long stream_put(void *,const char *,long) __asm__("__ZNSt3__115basic_streambufIcNS_11char_traitsIcEEE6xsputnEPKcl");
extern void *stream_int(void *,int) __asm__("__ZNSt3__113basic_ostreamIcNS_11char_traitsIcEEElsEi");
extern void *stream_uint64(void *,U) __asm__("__ZNSt3__113basic_ostreamIcNS_11char_traitsIcEEElsEy");
extern void ios_clear(void *,unsigned) __asm__("__ZNSt3__18ios_base5clearEj");
extern int fork(void), pipe(int *), waitpid(int,int *,int), close(int), fcntl(int,int,...);
struct getopt_option { const char *name; int has_arg; int *flag; int val; };
extern int getopt_long(int,char *const *,const char *,const struct getopt_option *,int *);
extern int optind, optreset, optopt; extern char *optarg;
extern long read(int,void *,U), write(int,const void *,U);
extern void sort_int(int *,int *,void *) __asm__("__ZNSt3__16__sortIRNS_6__lessIiiEEPiEEvT0_S5_T_");
struct cfrange { long location,length; };
extern void *CFArrayCreateMutable(void *,long,const void *);
extern void CFArrayAppendValue(void *,const void *), CFArrayAppendArray(void *,const void *,struct cfrange);
extern void *CFNumberCreate(void *,int,const void *);
extern void *kCFPreferencesCurrentApplication,*kCFPreferencesCurrentUser,*kCFPreferencesAnyHost,*kCFPreferencesCurrentHost,*kCFPreferencesAnyApplication,*kCFPreferencesAnyUser;
extern void CFPreferencesSetValue(void *,void *,void *,void *,void *);
extern void *CFPreferencesCopyValue(void *,void *,void *,void *);
extern int CFPreferencesSynchronize(void *,void *,void *);
extern long CFArrayGetCount(const void *);
extern const void *CFArrayGetValueAtIndex(const void *,long);
static char stream_capture[32]; static int stream_n;
static int overflow_char(void *p,int ch) { (void)p; if (stream_n>=32) return -1; stream_capture[stream_n++]=ch; return ch; }
static long capture_write(void *p,const char *s,long n) { (void)p; if (n>32) return 0; for(long i=0;i<n;i++) stream_capture[i]=s[i]; stream_n=(int)n; return n; }

extern char ctype_id[] __asm__("__ZNSt3__15ctypeIcE2idE");
extern void ios_init(void *,void *) __asm__("__ZNSt3__18ios_base4initEPv");
extern void ios_getloc(void *,void *) __asm__("__ZNKSt3__18ios_base6getlocEv");
extern void *locale_facet(void *,void *) __asm__("__ZNKSt3__16locale9use_facetERNS0_2idE");
extern void locale_destroy(void *) __asm__("__ZNSt3__16localeD1Ev");
extern const void *locale_classic(void) __asm__("__ZNSt3__16locale7classicEv");
extern void locale_default(void *) __asm__("__ZNSt3__16localeC1Ev");
extern void locale_copy(void *,const void *) __asm__("__ZNSt3__16localeC1ERKS0_");
extern void *locale_assign(void *,const void *) __asm__("__ZNSt3__16localeaSERKS0_");
extern void sentry_init(void *,void *) __asm__("__ZNSt3__113basic_ostreamIcNS_11char_traitsIcEEE6sentryC1ERS3_");
extern void sentry_destroy(void *) __asm__("__ZNSt3__113basic_ostreamIcNS_11char_traitsIcEEE6sentryD1Ev");
extern void cresize(void *,U,int) __asm__("__ZNSt3__112basic_stringIcNS_11char_traitsIcEENS_9allocatorIcEEE6resizeEmc");
extern void cpush(void *,int) __asm__("__ZNSt3__112basic_stringIcNS_11char_traitsIcEENS_9allocatorIcEEE9push_backEc");
extern U cfind(const void *,int,U) __asm__("__ZNKSt3__112basic_stringIcNS_11char_traitsIcEENS_9allocatorIcEEE4findEcm");
extern U crfind(const void *,int,U) __asm__("__ZNKSt3__112basic_stringIcNS_11char_traitsIcEENS_9allocatorIcEEE5rfindEcm");
extern void *cerase(void *,U,U) __asm__("__ZNSt3__112basic_stringIcNS_11char_traitsIcEENS_9allocatorIcEEE5eraseEmm");
extern int ccompare(const void *,const char *) __asm__("__ZNKSt3__112basic_stringIcNS_11char_traitsIcEENS_9allocatorIcEEE7compareEPKc");
extern void *dynamic_cast_abi(void *,void *,void *,long) __asm__("___dynamic_cast");
extern void bzero(void *,U);
extern U wcslen(const unsigned *);
extern U mbstowcs(unsigned *,const char *,U), wcstombs(char *,const unsigned *,U);
extern unsigned *wcsncpy(unsigned *,const unsigned *,U), *wmemchr(const unsigned *,unsigned,U);
extern void wgrow(void *,U,U,U,U,U,U) __asm__("__ZNSt3__112basic_stringIwNS_11char_traitsIwEENS_9allocatorIwEEE9__grow_byEmmmmmm");
extern void *werase(void *,U,U) __asm__("__ZNSt3__112basic_stringIwNS_11char_traitsIwEENS_9allocatorIwEEE5eraseEmm");
extern void *CFStringCreateWithBytes(void *,const unsigned char *,long,unsigned,unsigned char);
extern void *CFStringCreateMutableCopy(void *,long,void *);
extern void CFStringNormalize(void *,int);
extern int CFStringIsEncodingAvailable(unsigned);
extern void *wassignz(void *,const unsigned *) __asm__("__ZNSt3__112basic_stringIwNS_11char_traitsIwEENS_9allocatorIwEEE6assignEPKw");
extern void *wappend(void *,const unsigned *,U) __asm__("__ZNSt3__112basic_stringIwNS_11char_traitsIwEENS_9allocatorIwEEE6appendEPKwm");
extern void wreserve(void *,U) __asm__("__ZNSt3__112basic_stringIwNS_11char_traitsIwEENS_9allocatorIwEEE7reserveEm");
extern U wrfind(void *,unsigned,U) __asm__("__ZNKSt3__112basic_stringIwNS_11char_traitsIwEENS_9allocatorIwEEE5rfindEwm");
extern int wcompare(void *,const unsigned *) __asm__("__ZNKSt3__112basic_stringIwNS_11char_traitsIwEENS_9allocatorIwEEE7compareEPKw");
extern int __cxa_atexit(void (*)(void *),void *,void *);
static void finalizer(void *p) { (void)p; }
extern int wcscasecmp(const unsigned *,const unsigned *);
extern unsigned *wcscpy(unsigned *,const unsigned *);
extern U malloc_size(const void *);
extern void *malloc_default_zone(void), *malloc_zone_malloc(void *,U);
extern void malloc_zone_free(void *,void *);
extern void *malloc_zone_realloc(void *,void *,U);
extern int posix_memalign(void **,U,U);
extern const char *zlibVersion(void);
extern U crc32(U,const unsigned char *,unsigned int);
extern float logf(float);
extern double exp(double), fmod(double,double);
extern int __fpclassifyd(double), __fpclassifyf(float);
struct zs { const unsigned char *next_in; unsigned avail_in; U total_in;
  unsigned char *next_out; unsigned avail_out; U total_out;
  void *msg,*state,*zalloc,*zfree,*opaque; int data_type; U adler,reserved; };
extern int inflateInit_(struct zs *,const char *,int), inflate(struct zs *,int), inflateEnd(struct zs *);
struct rect { double x,y,w,h; };
extern struct rect CTFontGetBoundingRectsForGlyphs(void *,int,const unsigned short *,struct rect *,long);
extern void *kCGColorSpaceGenericRGB,*kCGColorSpaceSRGB;
extern void *CGColorSpaceCreateWithName(void *), *CGBitmapContextCreate(void *,U,U,U,U,void *,unsigned);
extern U CGBitmapContextGetWidth(void *), CGBitmapContextGetHeight(void *), CGBitmapContextGetBytesPerRow(void *), CGBitmapContextGetAlphaInfo(void *), CGBitmapContextGetBitmapInfo(void *);
extern void *CGBitmapContextGetData(void *);
extern void *bitmap_flags_upper(void *,U,U,U,U,void *,unsigned);
__asm__(".globl _bitmap_flags_upper\n_bitmap_flags_upper:\n movabsq $0x400000006, %rax\n movq %rax, 8(%rsp)\n jmp _CGBitmapContextCreate\n");
extern void CGColorSpaceRelease(void *), CGContextRelease(void *), CGContextSetRGBFillColor(void *,double,double,double,double), CGContextFillRect(void *,struct rect);
extern void *objc_getClass(const char *), *sel_registerName(const char *);
extern void *objc_msgSend(void *,void *,...);
extern void *objc_retain(void *);
extern void objc_release(void *);
extern void *objc_autoreleasePoolPush(void), *objc_autorelease(void *);
extern void objc_autoreleasePoolPop(void *);
extern int pthread_mutex_init(void *,void *), pthread_mutex_lock(void *),
           pthread_mutex_trylock(void *), pthread_mutex_unlock(void *),
           pthread_mutex_destroy(void *), pthread_create(U *,void *,void *(*)(void *),void *),
           pthread_join(U,void **), pthread_cond_init(void *,void *),
           pthread_cond_destroy(void *), pthread_cond_timedwait(void *,void *,const void *);
extern void thread_detach(U *) __asm__("__ZNSt3__16thread6detachEv");
extern void thread_destroy(U *) __asm__("__ZNSt3__16threadD1Ev");
extern char kCFTypeDictionaryKeyCallBacks[],kCFTypeDictionaryValueCallBacks[];
extern void *CFDictionaryCreateMutable(void *,long,const void *,const void *);
extern void CFDictionarySetValue(void *,const void *,const void *);
extern void *CFDictionaryGetValue(void *,const void *);
extern long CFStringGetLength(void *);
struct range { long location,length; };
extern void *CFStringCreateWithCharacters(void *,const unsigned short *,long);
extern long CFStringGetBytes(void *,struct range,unsigned,unsigned char,unsigned char,unsigned char *,long,long *);
extern void CFRelease(void *);
extern void *CTFontCreateUIFontForLanguage(unsigned,double,void *);
extern double CTFontGetSize(void *);
extern double CTFontGetAscent(void *), CTFontGetDescent(void *), CTFontGetLeading(void *), CTFontGetUnderlinePosition(void *), CTFontGetUnderlineThickness(void *);
extern int CTFontGetGlyphsForCharacters(void *,const unsigned short *,unsigned short *,long);
struct size2 { double width,height; };
extern double CTFontGetAdvancesForGlyphs(void *,int,const unsigned short *,struct size2 *,long);
extern void *CTFontCopyFontDescriptor(void *), *CTFontDescriptorCopyAttribute(void *,void *), *CTFontCreateWithFontDescriptor(void *,double,void *);
extern void *kCTFontSizeAttribute,*kCTFontFamilyNameAttribute,*kCTFontTraitsAttribute,*kCTFontWeightTrait,*kCTFontSymbolicTrait,*kCTFontLanguagesAttribute,*kCTFontStyleNameAttribute;
extern int CFNumberGetValue(void *,int,void *);
extern void *kCTFontAttributeName;
extern void *CFAttributedStringCreate(void *,void *,void *);
extern void *CTLineCreateWithAttributedString(void *);
extern double CTLineGetTypographicBounds(void *,double *,double *,double *);
extern void *wassign(void *,const unsigned *,U) __asm__("__ZNSt3__112basic_stringIwNS_11char_traitsIwEENS_9allocatorIwEEE6assignEPKwm");
extern void *wcopy(void *,const void *) __asm__("__ZNSt3__112basic_stringIwNS_11char_traitsIwEENS_9allocatorIwEEEaSERKS5_");
extern U wfind(const void *,unsigned,U) __asm__("__ZNKSt3__112basic_stringIwNS_11char_traitsIwEENS_9allocatorIwEEE4findEwm");
extern U *thread_local_data(void) __asm__("__ZNSt3__119__thread_local_dataEv");
extern void thread_struct_init(void *) __asm__("__ZNSt3__115__thread_structC1Ev");
extern void thread_struct_destroy(void *) __asm__("__ZNSt3__115__thread_structD1Ev");
extern int pthread_setspecific(U,void *);
extern void *pthread_getspecific(U);
static void *child_struct;
static void *tls_child(void *value) {
  U *key=thread_local_data();
  if (!key || pthread_getspecific(*key)) return (void *)1;
  child_struct=malloc(8);
  if (!child_struct) return (void *)2;
  thread_struct_init(child_struct);
  if (pthread_setspecific(*key,child_struct) || pthread_getspecific(*key)!=child_struct) return (void *)3;
  return value;
}
extern int chdir(const char *), open(const char *,int,...), mkdir(const char *,unsigned), close(int), unlink(const char *);
extern long getxattr(const char *,const char *,void *,U,unsigned,int);
extern int setxattr(const char *,const char *,const void *,U,unsigned,int), removexattr(const char *,const char *,int);

struct guest_statfs { unsigned bsize, iosize; U blocks,bfree,bavail,files,ffree;
  unsigned fsid[2],owner,type,flags,subtype; char name[16],mount[1024],from[1024];
  unsigned flags_ext,reserved[7]; };
extern int guest_statfs(const char *,struct guest_statfs *) __asm__("_statfs$INODE64");
extern char *getcwd(char *,U);
extern int execve(const char *,char *const *,char *const *);
extern int *__error(void);
extern int ftok(const char *,int), shmget(int,U,int), semget(int,int,int), semop(int,const void *,U), semctl(int,int,int,...);
extern void *shmat(int,const void *,int);
extern int shmdt(const void *), shmctl(int,int,void *);
extern int setjmp(void *) __attribute__((returns_twice));
extern void longjmp(void *,int) __attribute__((noreturn));
extern int sigprocmask(int,const void *,void *), pthread_sigmask(int,const void *,void *);
extern int _setjmp(void *) __attribute__((returns_twice));
extern void _longjmp(void *,int) __attribute__((noreturn));
extern int sigsetjmp(void *,int) __attribute__((returns_twice));
extern void siglongjmp(void *,int) __attribute__((noreturn));
static U jumpbuf[20];
static U pattern[2]={0x123456789abcdef0UL,0xfedcba9876543210UL}, vector_out[2];
static void *simple_thread(void *x) { return x; }
static void *crossjump(void *x) { _longjmp(jumpbuf, 2); }
__attribute__((noinline)) static void dojump(int n) { _longjmp(jumpbuf,n); }
struct timespec { long sec, nsec; };
static U condition[6];
static U lock[8];
static int busy, forbidden;
static void *other(void *x) {
  busy=pthread_mutex_trylock(lock);
  forbidden=pthread_mutex_unlock(lock);
  return x;
}
int main(int argc, char **argv) {
  if (argc>1 && argv[1][0]=='e') {
    char *badargs[]={"bad",0}, *env[]={"YX_TEST=abc",0};
    if (execve("/etc/passwd",badargs,env)!=-1 || *__error()!=13) return 54;
    char path[1024]; U i=0,last=0;
    while (argv[0][i] && i<1000) { path[i]=argv[0][i]; if (path[i]=='/') last=i; i++; }
    path[last+1]='N'; path[last+2]='e'; path[last+3]='x'; path[last+4]='t'; path[last+5]=0;
    char *av[]={"custom-argv0","argument",0};
    execve(path,av,env);
    return 56;
  }
  if (argc>1 && argv[1][0]=='i') {
    if (mkdir("/Users/guest/fork-exec-volume",0700)) return 190;
    int fds[2],status=0; if (pipe(fds)) return 185;
    int child=fork(); if (child<0) return 186;
    if (!child) {
      char path[1024]; U n=0,last=0; while(argv[0][n] && n<1020) { path[n]=argv[0][n]; if(path[n]=='/') last=n; n++; }
      path[last+1]='N'; path[last+2]='e'; path[last+3]='x'; path[last+4]='t'; path[last+5]=0;
      close(fds[0]); char fdname[4]={(char)('0'+fds[1]),0}; char *av[]={"pipe-write",fdname,0}; char *env[]={"YX_TEST=abc",0};
      execve(path,av,env); return 187;
    }
    close(fds[1]); char ch=0; if (read(fds[0],&ch,1)!=1 || ch!='K') return 188;
    close(fds[0]); if (waitpid(child,&status,0)!=child || status!=(56<<8)) return 189;
    int signalpipe[2], resultpipe[2]; if (pipe(signalpipe) || pipe(resultpipe)) return 212;
    child=fork(); if (child<0) return 213;
    if (!child) {
      int grand=fork(); if (grand<0) return 214;
      if (!grand) { char b=0; close(signalpipe[1]); close(resultpipe[0]); if (write(resultpipe[1],"R",1)!=1) return 229; if (read(signalpipe[0],&b,1)!=1 || b!='S') return 215; return write(resultpipe[1],"G",1)==1 ? 0 : 216; }
      return 0;
    }
    close(signalpipe[0]); close(resultpipe[1]);
    if (read(resultpipe[0],&ch,1)!=1 || ch!='R') return 230;
    if (waitpid(child,&status,0)!=child || status) return 217;
    if (write(signalpipe[1],"S",1)!=1) return 224;
    long got=read(resultpipe[0],&ch,1); if (got!=1) return got==0 ? 225 : 231;
    if (ch!='G') return 226;
    close(signalpipe[1]); close(resultpipe[0]);
    return 0;
  }
  if (argc>1 && argv[1][0]=='p') { void *cs=CGColorSpaceCreateWithName(kCGColorSpaceSRGB); for (int i=0;i<513;i++) CGBitmapContextCreate(0,1,1,8,4,cs,6); return 118; }
  if (argc>1 && argv[1][0]=='g') { U s[3]={0}; wgrow(s,4,1,0,1,0,0); return 114; }
  if (argc>1 && argv[1][0]=='n') { CFStringNormalize((void *)0,2); return 112; }
  if (argc>1 && argv[1][0]=='y') { U s[3]={0}; werase(s,1,1); return 108; }
  if (argc>1 && argv[1][0]=='q') { for (int i=0;i<4097;i++) __cxa_atexit(finalizer,0,0); return 103; }
  if (argc>1 && argv[1][0]=='h') { U a[2]={0},b[2]={0},vt[3]={0,(U)a,0},obj=(U)(vt+2); dynamic_cast_abi(&obj,a,b,0); return 101; }
  if (argc>1 && argv[1][0]=='z') { bzero((void *)0,4); return 99; }
  if (argc>1 && argv[1][0]=='b') { void *cs=CGColorSpaceCreateWithName(kCGColorSpaceGenericRGB); CGBitmapContextCreate(0,2,2,8,7,cs,6); return 98; }
  if (argc>1 && argv[1][0]=='v') { strdup((void *)0); return 97; }
  if (argc>1 && argv[1][0]=='w') { U string[3]={0}; wassign(string,(void *)1,524289); return 96; }
  if (argc>1 && argv[1][0]=='f') { CTFontCreateUIFontForLanguage(5,0,0); return 95; }
  if (argc>1 && argv[1][0]=='c') { CFDictionaryCreateMutable(0,1,(void *)7,(void *)9); return 94; }
  if (argc>1 && argv[1][0]=='t') { U empty=0; thread_detach(&empty); return 92; }
  if (argc>1 && argv[1][0]=='j') { _longjmp(jumpbuf,2); }
  if (argc>1 && argv[1][0]=='x') { U t; if (!_setjmp(jumpbuf)) { pthread_create(&t,0,crossjump,0); pthread_join(t,0); } return 93; }
  if (argc>1 && argv[1][0]=='r') { objc_retain((void *)0x172239b4); return 90; }
  if (argc>1 && argv[1][0]=='d') { objc_release((void *)0x172239b4); return 91; }
  /* Real guest ABI: popping an outer boundary also drains its nested pool. */
  void *outer=objc_autoreleasePoolPush();
  void *inner=objc_autoreleasePoolPush();
  void *pooled=objc_msgSend(objc_getClass("NSObject"),sel_registerName("alloc"));
  pooled=objc_msgSend(pooled,sel_registerName("init"));
  if (!outer || !inner || !pooled || objc_autorelease(pooled)!=pooled) return 232;
  objc_autoreleasePoolPop(outer);
  void *again=objc_autoreleasePoolPush();
  if (!again) return 233;
  objc_autoreleasePoolPop(again);
  if (vm_page_size!=4096 || vm_page_mask!=4095 || vm_page_shift!=12 ||
      vm_kernel_page_size!=4096 || vm_kernel_page_mask!=4095 || vm_kernel_page_shift!=12) return 234;
  U entry_size=4096; unsigned entry_port=0x12345678;
  if (mach_make_memory_entry_64(1,&entry_size,0,3,&entry_port,0)!=46 ||
      entry_size!=4096 || entry_port!=0x12345678) return 235;
  if (mach_make_memory_entry_64(2,&entry_size,0,3,&entry_port,0)!=16) return 236;
  int ft1=ftok("/Users/guest",1), ft2=ftok("/Users/guest",2);
  if (ft1==-1 || ft1!=ftok("/Users/guest",257) || ft1==ft2 ||
      ftok("/Users/guest/no-such-ftok-file",1)!=-1 || *__error()!=2) return 231;
  if (shmget(1,4,0)!=-1 || *__error()!=78 ||
      shmat(1,0,0)!=(void *)-1 || *__error()!=78 || shmdt(0)!=-1 || *__error()!=78 ||
      shmctl(1,0,0)!=-1 || *__error()!=78 || semget(1,1,0)!=-1 || *__error()!=78 ||
      semop(1,0,0)!=-1 || *__error()!=78 || semctl(1,0,0)!=-1 || *__error()!=78) return 230;
  if (open("",0)!=-1 || *__error()!=2 || open("",0x200,0600)!=-1 || *__error()!=2) return 71;
  int noctl=open("/Users/guest/open-noctty-test",0x1020a02,0600);
  if (noctl<0 || ftruncate(noctl,20) || lseek(noctl,0,2)!=20 || ftruncate(noctl,5) || lseek(noctl,0,2)!=5) return 139;
  if (ftruncate(noctl,-1)!=-1 || *__error()!=22 || ftruncate(noctl,17L<<20)!=-1 || *__error()!=28 || lseek(noctl,0,2)!=5) return 150;
  if (close(noctl) || ftruncate(noctl,1)!=-1 || *__error()!=9 || open("/Users/guest/open-noctty-test",0x1020a02,0600)!=-1 || *__error()!=17) return 151;
  char pf[32]={0};
  if (vformat(pf,sizeof(pf),"%s.%s","org","name")!=8 || pf[0]!='o' || pf[3]!='.' || pf[7]!='e' || pf[8]) return 153;
  if (vformat(pf,4,"%s", "hello")!=5 || pf[2]!='l' || pf[3] || vformat(0,0,"%s", "hello")!=5) return 154;
  if (snprintf(pf,sizeof(pf),"%s %d", "x",42)!=4 || pf[0]!='x' || pf[2]!='4' || pf[3]!='2' || pf[4]) return 155;
  int wf[32]={0};
  if (wformat(wf,32,L"%ls:%s:%d",L"wide","abc",42)!=11 || wf[0]!='w' || wf[4]!=':' || wf[8]!=':' || wf[9]!='4' || wf[10]!='2' || wf[11]) return 157;
  if (wformat(wf,3,L"%ls",L"wide")!=-1 || wformat(0,0,L"test")!=-1) return 158;
  int randomfd=open("/dev/urandom",0x1000000); unsigned char randomdata[32]={0};
  if (randomfd<0 || fcntl(randomfd,1)!=1 || read(randomfd,randomdata,32)!=32 || close(randomfd)) return 191;
  if (open("/dev/urandom",1)!=-1 || *__error()!=13) return 192;
  char *const exargs[]={(char *)"outside",0};
  if (execvp("",exargs)!=-1 || *__error()!=2 || execvp("outside",exargs)!=-1 || *__error()!=45 || execvp("/bin/sh",exargs)!=-1 || *__error()!=13) return 156;
  unsigned char uuid[16]={0}; uuid_generate(uuid);
  if ((uuid[6]&0xf0)!=0x40 || (uuid[8]&0xc0)!=0x80) return 152;
  const char *xp="/Users/guest/open-noctty-test"; char xv[4]={0};
  if (getxattr(xp,"user.test",0,0,0,0)!=-1 || *__error()!=93) return 146;
  if (setxattr(xp,"user.test","abc",3,0,2) || getxattr(xp,"user.test",0,0,0,0)!=3) return 147;
  if (getxattr(xp,"user.test",xv,2,0,0)!=-1 || *__error()!=34 || getxattr(xp,"user.test",xv,4,0,0)!=3 || xv[2]!='c') return 148;
  if (setxattr(xp,"user.test","x",1,0,2)!=-1 || *__error()!=17 || removexattr(xp,"user.test",0) || removexattr(xp,"user.test",0)!=-1 || *__error()!=93 || unlink(xp)) return 149;

  char before[128],after[128];
  if (!getcwd(before,sizeof(before)) || chdir("")!=-1 || *__error()!=2 || !getcwd(after,sizeof(after))) return 67;
  for (U i=0;i<sizeof(before);i++) { if (before[i]!=after[i]) return 68; if (!before[i]) break; }
  if (chdir("/System/Library/CoreServices/SystemVersion.plist")!=-1 || *__error()!=20) return 69;
  if (chdir("/Users/guest")) return 70;
  unsigned short chars[]={65,0xd83d,0xde00,66};
  void *cf=CFStringCreateWithCharacters(0,chars,4);
  unsigned wide[4]={9,9,9,9}; long used=-1;
  if (!cf || CFStringGetBytes(cf,(struct range){0,4},0x1c000100,0,0,(unsigned char *)wide,12,&used)!=4 || used!=12 || wide[0]!=65 || wide[1]!=0x1f600 || wide[2]!=66) return 64;
  used=-1;
  if (CFStringGetBytes(cf,(struct range){0,4},0x1c000100,0,0,(unsigned char *)wide,4,&used)!=1 || used!=4) return 65;
  used=-1;
  if (CFStringGetBytes(cf,(struct range){0,4},0x1c000100,0,0,0,0,&used)!=4 || used!=12) return 66;
  void *dict=CFDictionaryCreateMutable(0,0,kCFTypeDictionaryKeyCallBacks,kCFTypeDictionaryValueCallBacks);
  if (!dict) return 72;
  CFDictionarySetValue(dict,cf,cf);
  if (CFDictionaryGetValue(dict,cf)!=cf) return 73;
  CFRelease(cf);
  void *retained=CFDictionaryGetValue(dict,cf);
  if (!retained || CFStringGetLength(retained)!=4) return 74;
  CFRelease(dict);
  void *font=CTFontCreateUIFontForLanguage(2,13.5,0);
  if (!font || CTFontGetSize(font)!=13.5) return 75;
  if (CTFontGetAscent(font)<=0 || CTFontGetDescent(font)<=0 || CTFontGetLeading(font)<0 || CTFontGetUnderlineThickness(font)<=0 || CTFontGetUnderlinePosition(font)>0) return 175;
  unsigned short glyphchars[]={65,66}, glyphout[]={0,0};
  if (!CTFontGetGlyphsForCharacters(font,glyphchars,glyphout,2) || !glyphout[0] || !glyphout[1] || glyphout[0]==glyphout[1]) return 167;
  unsigned short missingchars[]={0xffff,0xd800}, missingglyphs[]={1,1};
  if (CTFontGetGlyphsForCharacters(font,missingchars,missingglyphs,2) || missingglyphs[0] || missingglyphs[1]) return 168;
  if (!CTFontGetGlyphsForCharacters(font,0,0,0)) return 169;
  struct size2 adv[2]={{0,0},{0,0}};
  double sum=CTFontGetAdvancesForGlyphs(font,1,glyphout,adv,2);
  if (adv[0].width<=0 || adv[1].width<=0 || adv[0].height || adv[1].height || sum != adv[0].width+adv[1].width || CTFontGetAdvancesForGlyphs(font,0,glyphout,0,2)!=sum) return 170;
  struct rect glyphrects[2];
  struct rect bbox=CTFontGetBoundingRectsForGlyphs(font,1,glyphout,glyphrects,2);
  if (glyphrects[0].w<=0 || glyphrects[0].h<=0 || glyphrects[1].w<=0 || bbox.w<=0 || bbox.h<=0) return 171;
  struct rect bbox2=CTFontGetBoundingRectsForGlyphs(font,0,glyphout,0,2);
  if (bbox.x!=bbox2.x || bbox.y!=bbox2.y || bbox.w!=bbox2.w || bbox.h!=bbox2.h) return 172;
  void *descriptor=CTFontCopyFontDescriptor(font);
  void *sizeattr=CTFontDescriptorCopyAttribute(descriptor,kCTFontSizeAttribute);
  void *familyattr=CTFontDescriptorCopyAttribute(descriptor,kCTFontFamilyNameAttribute);
  void *traits=CTFontDescriptorCopyAttribute(descriptor,kCTFontTraitsAttribute);
  if (!kCTFontLanguagesAttribute || CTFontDescriptorCopyAttribute(descriptor,kCTFontLanguagesAttribute)) return 157;
  if (!kCTFontStyleNameAttribute || CTFontDescriptorCopyAttribute(descriptor,kCTFontStyleNameAttribute)) return 158;
  double font_size=0, weight=2; int symbolic=-1;
  if (!descriptor || !sizeattr || !familyattr || !traits || CFStringGetLength(familyattr)<1 ||
      !CFNumberGetValue(sizeattr,6,&font_size) || font_size!=13.5 ||
      !CFNumberGetValue(CFDictionaryGetValue(traits,kCTFontWeightTrait),6,&weight) || weight < -1 || weight > 1 ||
      !CFNumberGetValue(CFDictionaryGetValue(traits,kCTFontSymbolicTrait),3,&symbolic) || symbolic<0) return 78;
  CFRelease(sizeattr); CFRelease(familyattr); CFRelease(traits); CFRelease(descriptor);
  void *defaultfont=CTFontCreateUIFontForLanguage(2,0,0);
  if (!defaultfont || CTFontGetSize(defaultfont)!=12.0) return 76;
  void *attrs=CFDictionaryCreateMutable(0,0,kCFTypeDictionaryKeyCallBacks,kCFTypeDictionaryValueCallBacks);
  CFDictionarySetValue(attrs,kCTFontAttributeName,font);
  unsigned short label[]={72,101,108,108,111};
  void *labelstring=CFStringCreateWithCharacters(0,label,5);
  void *attributed=CFAttributedStringCreate(0,labelstring,attrs);
  void *line=CTLineCreateWithAttributedString(attributed);
  double asc=0,desc=0,lead=0;
  if (!line || CTLineGetTypographicBounds(line,&asc,&desc,&lead)<=0 || asc<=0 || desc<0) return 77;
  CFRelease(line); CFRelease(attributed); CFRelease(attrs); CFRelease(font); CFRelease(defaultfont); CFRelease(labelstring);
  void *smallfont=CTFontCreateUIFontForLanguage(4,0,0);
  if (!smallfont || CTFontGetSize(smallfont)!=10.0) return 79;
  CFRelease(smallfont);
  void *menufont=CTFontCreateUIFontForLanguage(12,0,0);
  if (!menufont || CTFontGetSize(menufont)!=12.0) return 159;
  CFRelease(menufont);
  void *boldfont=CTFontCreateUIFontForLanguage(3,0,0), *bolddesc=CTFontCopyFontDescriptor(boldfont);
  void *boldtraits=CTFontDescriptorCopyAttribute(bolddesc,kCTFontTraitsAttribute); int boldsymbol=0;
  if (!boldfont || !bolddesc || !boldtraits || !CFNumberGetValue(CFDictionaryGetValue(boldtraits,kCTFontSymbolicTrait),3,&boldsymbol) || !(boldsymbol & 2)) return 160;
  double identity[6]={1,0,0,1,0,0};
  void *boldcopy=CTFontCreateWithFontDescriptor(bolddesc,14,identity), *boldcopydesc=CTFontCopyFontDescriptor(boldcopy);
  void *boldcopytraits=CTFontDescriptorCopyAttribute(boldcopydesc,kCTFontTraitsAttribute); int copy_symbol=0;
  if (!boldcopy || CTFontGetSize(boldcopy)!=14 || !boldcopytraits || !CFNumberGetValue(CFDictionaryGetValue(boldcopytraits,kCTFontSymbolicTrait),3,&copy_symbol) || !(copy_symbol & 2)) return 161;
  CFRelease(boldcopytraits); CFRelease(boldcopydesc); CFRelease(boldcopy);
  CFRelease(boldtraits); CFRelease(bolddesc); CFRelease(boldfont);
  void *tooltipfont=CTFontCreateUIFontForLanguage(25,0,0);
  if (!tooltipfont || CTFontGetSize(tooltipfont)!=12) return 162;
  CFRelease(tooltipfont);
  int roles[]={1,6,8,15,16,22};
  for (int i=0;i<6;i++) { void *rolefont=CTFontCreateUIFontForLanguage(roles[i],0,0); if (!rolefont || CTFontGetSize(rolefont)!=(roles[i]==6 ? 9 : roles[i]==22 ? 10 : 12)) return 163; CFRelease(rolefont); }
  for (int i=0;i<1100;i++) if (__cxa_atexit(finalizer,0,0)) return 104;
  if (!test_rtti(0) || !test_rtti(1)) return 102;
  unsigned char zero_buf[]={1,2,3,4,5};
  bzero(zero_buf+1,3); bzero((void *)0,0);
  if (zero_buf[0]!=1 || zero_buf[1] || zero_buf[2] || zero_buf[3] || zero_buf[4]!=5) return 100;
  char source_bytes[]={ (char)0xff, 'x', 0 };
  char *dup=strdup(source_bytes);
  if (!dup || dup==source_bytes || (unsigned char)dup[0]!=255 || dup[1]!='x' || dup[2] || malloc_size(dup)!=3) return 85;
  source_bytes[1]='y'; if (dup[1]!='x') return 86; free(dup);
  unsigned char pixels[24]={1,0,0,0,2,0,0,0,9,9,9,9,3,0,0,0,4,0,0,0,8,8,8,8};
  void *srgb=CGColorSpaceCreateWithName(kCGColorSpaceSRGB);
  if (!srgb || kCGColorSpaceSRGB==kCGColorSpaceGenericRGB) return 89;
  CGColorSpaceRelease(srgb);
  void *space=CGColorSpaceCreateWithName(kCGColorSpaceGenericRGB);
  void *bitmap=CGBitmapContextCreate(pixels,2,2,8,12,space,6);
  if (!bitmap || CGBitmapContextGetData(bitmap)!=pixels || CGBitmapContextGetWidth(bitmap)!=2 || CGBitmapContextGetHeight(bitmap)!=2 || CGBitmapContextGetBytesPerRow(bitmap)!=12 || CGBitmapContextGetAlphaInfo(bitmap)!=6 || CGBitmapContextGetBitmapInfo(bitmap)!=6) return 87;
  CGContextSetRGBFillColor(bitmap,1,0,0,1);
  CGContextFillRect(bitmap,(struct rect){0,0,2,2});
  if (pixels[0]!=1 || pixels[1]!=255 || pixels[2] || pixels[3] || pixels[5]!=255 || pixels[9]!=9 || pixels[12]!=3 || pixels[13]!=255 || pixels[21]!=8) return 88;
  CGContextRelease(bitmap);
  unsigned char argb[4]={0,0,0,0};
  bitmap=CGBitmapContextCreate(argb,1,1,8,4,space,2);
  if (!bitmap || CGBitmapContextGetAlphaInfo(bitmap)!=2) return 227;
  CGContextSetRGBFillColor(bitmap,1,0,0,1); CGContextFillRect(bitmap,(struct rect){0,0,1,1});
  if (argb[0]!=255 || argb[1]!=255 || argb[2] || argb[3]) return 228;
  CGContextRelease(bitmap);
  unsigned char bgrx[4]={1,2,3,77};
  bitmap=CGBitmapContextCreate(bgrx,1,1,8,4,space,0x2006);
  if (!bitmap) return 164;
  CGContextSetRGBFillColor(bitmap,1,0,0,1); CGContextFillRect(bitmap,(struct rect){0,0,1,1});
  if (bgrx[0] || bgrx[1] || bgrx[2]!=255 || bgrx[3]!=77) return 165;
  CGContextRelease(bitmap);
  bitmap=bitmap_flags_upper(pixels,2,2,8,12,space,6);
  if (!bitmap || CGBitmapContextGetData(bitmap)!=pixels) return 117;
  CGContextRelease(bitmap);
  void *icons[40];
  for (int i=0;i<40;i++) { icons[i]=CGBitmapContextCreate(0,1,1,8,4,space,6); if (!icons[i]) return 119; }
  for (int i=0;i<40;i++) CGContextRelease(icons[i]);
  CGColorSpaceRelease(space);
  unsigned input[]={65,66,67,68,69,70,71,72};
  U wide_a[3]={0},wide_b[3]={0};
  if (wassign(wide_a,input,3)!=wide_a || ((unsigned char *)wide_a)[0]!=6 || ((unsigned *)wide_a)[1]!=65 || ((unsigned *)wide_a)[4]!=0) return 80;
  if (wassign(wide_a,input,8)!=wide_a || !(wide_a[0]&1) || wide_a[1]!=8 || ((unsigned *)wide_a[2])[7]!=72 || ((unsigned *)wide_a[2])[8]!=0) return 81;
  if (wcopy(wide_b,wide_a)!=wide_b || wide_b[1]!=8 || ((unsigned *)wide_b[2])[1]!=66) return 82;
  if (wassign(wide_a,((unsigned *)wide_a[2])+1,3)!=wide_a || wide_a[1]!=3 || ((unsigned *)wide_a[2])[0]!=66 || ((unsigned *)wide_a[2])[3]!=0) return 83;
  if (wcopy(wide_b,wide_b)!=wide_b || wide_b[1]!=8) return 84;
  free((void *)wide_a[2]); free((void *)wide_b[2]);
  unsigned char cs[24]={8,'a','b','c','b',0};
  if (cfind(cs,'b',0)!=1 || cfind(cs,'z',0)!=(U)-1 || cfind(cs,'a',4)!=(U)-1 || crfind(cs,'b',~0UL)!=3 || crfind(cs,'z',~0UL)!=(U)-1) return 120;
  if (ccompare(cs,"abcb") || ccompare(cs,"abc")<=0 || ccompare(cs,"z")>=0) return 121;
  if (cerase(cs,1,2)!=cs || cs[0]!=4 || cs[1]!='a' || cs[2]!='b' || cs[3]) return 122;
  cresize(cs,4,'x'); cpush(cs,'z');
  if (cs[0]!=10 || cs[1]!='a' || cs[2]!='b' || cs[3]!='x' || cs[4]!='x' || cs[5]!='z' || cs[6]) return 135;
  cresize(cs,1,'q'); if (cs[0]!=2 || cs[1]!='a' || cs[2]) return 136;

  if (!strstr(mach_error_string(46),"not supported") || !strstr(mach_error_string(-1),"unknown")) return 145;
  unsigned port=0, extracted=0, right=0, notify=0, previous=99;
  if (mach_port_allocate(1,1,&port) || mach_port_extract_right(1,port,20,&extracted,&right) || extracted!=port || right!=17) return 140;
  extracted=99; right=99;
  if (mach_port_extract_right(2,port,20,&extracted,&right)!=16 || extracted!=99 || right!=99) return 141;
  if (mach_port_extract_right(1,port,99,&extracted,&right)!=17 || extracted!=99 || right!=99) return 142;
  if (mach_port_allocate(1,1,&notify) || mach_port_request_notification(1,port,69,0,notify,21,&previous)!=46 || previous!=99) return 143;
  if (mach_port_deallocate(1,port) || mach_port_mod_refs(1,port,1,-1) || mach_port_mod_refs(1,notify,1,-1)) return 144;
  if (!bootstrap_strerror(1102) || !strstr(bootstrap_strerror(1102),"Unknown service") || !bootstrap_strerror(-1)) return 211;
  unsigned service=0, found=0, unchanged=99;
  const char *service_name="org.yunx.abi011.checkin";
  if (bootstrap_check_in(bootstrap_port,service_name,&service) || !service) return 197;
  if (bootstrap_check_in(bootstrap_port,service_name,&unchanged)!=1103 || unchanged!=99) return 198;
  if (bootstrap_look_up(bootstrap_port,service_name,&found) || found!=service) return 199;
  if (mach_port_deallocate(1,found) || mach_port_mod_refs(1,service,1,-1)) return 200;
  if (bootstrap_look_up(bootstrap_port,service_name,&unchanged)!=1102 || unchanged!=99) return 201;
  unsigned ps=0, pp=0, sx=0, st=0; unsigned msg[8]={0};
  if (mach_port_allocate(1,3,&ps) || mach_port_allocate(1,1,&pp) || mach_port_extract_right(1,pp,20,&sx,&st)) return 202;
  if (mach_port_insert_member(1,pp,ps) || mach_port_insert_member(1,pp,ps)!=11) return 203;
  int q=kqueue(); struct kev changes={ps,-8,33,0,0,0}, event={0}; long timeout[2]={0,0};
  if (q<0 || kevent(q,&changes,1,0,0,0) || mach_port_extract_member(1,pp,ps)!=46) return 208;
  msg[0]=19; msg[1]=24; msg[2]=pp; msg[5]=1234;
  if (mach_msg(msg,1,24,0,0,0,0)) return 204;
  if (kevent(q,0,0,&event,1,timeout)!=1 || event.ident!=ps || event.filter!=-8 || event.data!=pp) return 209;
  changes.flags=2; if (kevent(q,&changes,1,0,0,0) || close(q)) return 210;
  if (mach_msg(msg,0x102,0,32,pp,0,0)!=0x1000400a) return 205;
  if (mach_msg(msg,0x102,0,32,ps,0,0) || msg[3]!=pp || msg[5]!=1234) return 206;
  if (mach_port_extract_member(1,pp,ps) || mach_port_extract_member(1,pp,ps)!=12 || mach_port_deallocate(1,pp) || mach_port_mod_refs(1,pp,1,-1) || mach_port_mod_refs(1,ps,3,-1)) return 207;
  unsigned dest=0, carried=0, ds=0, dr=0, cs2=0, cr=0;
  struct { unsigned h[6], count, name, pad; unsigned short pad2; unsigned char disposition, type; unsigned trailer[2]; } move={0};
  if (mach_port_allocate(1,1,&dest) || mach_port_allocate(1,1,&carried) || mach_port_extract_right(1,dest,20,&ds,&dr) || mach_port_extract_right(1,carried,20,&cs2,&cr)) return 219;
  move.h[0]=0x80000013; move.h[1]=6; move.h[2]=dest; move.count=1; move.name=carried; move.disposition=16;
  if (mach_msg(&move,1,40,0,0,0,0) || mach_msg(&move,0x102,0,sizeof(move),dest,0,0)) return 220;
  unsigned received=move.name; if (!received || received==carried || move.disposition!=16 || move.h[1]!=40) return 221;
  unsigned ping[8]={19,24,carried,0,0,456};
  if (mach_msg(ping,1,24,0,0,0,0) || mach_msg(ping,0x102,0,sizeof(ping),received,0,0) || ping[5]!=456) return 222;
  if (mach_port_deallocate(1,carried) || mach_port_mod_refs(1,received,1,-1) || mach_port_deallocate(1,dest) || mach_port_mod_refs(1,dest,1,-1)) return 223;
  int optflag=0, optindex=-1;
  struct getopt_option options[]={{"database",1,0,300},{"handshake-fd",1,0,301},{"enable",0,&optflag,7},{0,0,0,0}};
  char *optargv[]={"app","--database=abc","--handshake-fd","4","--enable","-abvalue","--", "tail",0};
  optind=1; optreset=1;
  if (getopt_long(8,optargv,"ab:",options,&optindex)!=300 || optindex!=0 || !optarg || optarg[0]!='a' || optarg[2]!='c') return 190;
  if (getopt_long(8,optargv,"ab:",options,&optindex)!=301 || optindex!=1 || !optarg || optarg[0]!='4') return 191;
  if (getopt_long(8,optargv,"ab:",options,&optindex)!=0 || optflag!=7 || optarg) return 192;
  if (getopt_long(8,optargv,"ab:",options,&optindex)!='a' || getopt_long(8,optargv,"ab:",options,&optindex)!='b' || !optarg || optarg[0]!='v') return 193;
  if (getopt_long(8,optargv,"ab:",options,&optindex)!=-1 || optind!=7) return 194;
  char *perm[]={"app","first","--handshake-fd","4","second","--database=abc",0}; optind=1; optreset=1;
  if (getopt_long(6,perm,"ab:",options,&optindex)!=301 || !optarg || optarg[0]!='4' || getopt_long(6,perm,"ab:",options,&optindex)!=300 || getopt_long(6,perm,"ab:",options,&optindex)!=-1 || optind!=4 || perm[4][0]!='f' || perm[5][0]!='s') return 196;
  char *badargv[]={"app","--database",0}; optind=1; optreset=1;
  if (getopt_long(2,badargv,":",options,&optindex)!=':' || optopt!=300) return 195;
  int nums[]={4,-1,0,-2147483647-1,4,2147483647,3}; char cmp=0;
  sort_int(nums,nums+7,&cmp); sort_int(nums,nums,&cmp);
  if (nums[0]!=(-2147483647-1) || nums[1]!=-1 || nums[2]!=0 || nums[3]!=3 || nums[4]!=4 || nums[5]!=4 || nums[6]!=2147483647) return 178;
  long input_number=-123456789, number_out=0; double input_double=3.25, double_out=0;
  void *number=CFNumberCreate(0,4,&input_number), *number2=CFNumberCreate(0,6,&input_double);
  if (!number || !number2 || !CFNumberGetValue(number,4,&number_out) || number_out!=input_number || !CFNumberGetValue(number2,6,&double_out) || double_out!=input_double) return 176;
  unsigned short prefchars[]={'y','u','n','x','_','p','r','o','b','e'};
  void *prefkey=CFStringCreateWithCharacters(0,prefchars,10);
  CFPreferencesSetValue(prefkey,number,kCFPreferencesCurrentApplication,kCFPreferencesCurrentUser,kCFPreferencesAnyHost);
  void *stored=CFPreferencesCopyValue(prefkey,kCFPreferencesCurrentApplication,kCFPreferencesCurrentUser,kCFPreferencesAnyHost); long saved=0;
  if (!stored || !CFNumberGetValue(stored,4,&saved) || saved!=input_number || !CFPreferencesSynchronize(kCFPreferencesCurrentApplication,kCFPreferencesCurrentUser,kCFPreferencesAnyHost)) return 179;
  CFPreferencesSetValue(prefkey,number2,kCFPreferencesCurrentApplication,kCFPreferencesCurrentUser,kCFPreferencesCurrentHost);
  void *hostval=CFPreferencesCopyValue(prefkey,kCFPreferencesCurrentApplication,kCFPreferencesCurrentUser,kCFPreferencesCurrentHost); double hostnumber=0; saved=0;
  void *anyval=CFPreferencesCopyValue(prefkey,kCFPreferencesCurrentApplication,kCFPreferencesCurrentUser,kCFPreferencesAnyHost);
  if (!hostval || !CFNumberGetValue(hostval,6,&hostnumber) || hostnumber!=input_double || !anyval || !CFNumberGetValue(anyval,4,&saved) || saved!=input_number) return 181;
  unsigned short suitechars[]={'s','u','i','t','e','.','p','r','o','b','e'};
  void *suite=CFStringCreateWithCharacters(0,suitechars,11);
  CFPreferencesSetValue(prefkey,number,kCFPreferencesCurrentApplication,kCFPreferencesCurrentUser,kCFPreferencesCurrentHost);
  CFPreferencesSetValue(prefkey,number2,suite,kCFPreferencesCurrentUser,kCFPreferencesCurrentHost);
  void *suiteval=CFPreferencesCopyValue(prefkey,suite,kCFPreferencesCurrentUser,kCFPreferencesCurrentHost);
  void *ownval=CFPreferencesCopyValue(prefkey,kCFPreferencesCurrentApplication,kCFPreferencesCurrentUser,kCFPreferencesCurrentHost);
  saved=0; hostnumber=0;
  if (!suiteval || !ownval || !CFNumberGetValue(suiteval,6,&hostnumber) || hostnumber!=input_double || !CFNumberGetValue(ownval,4,&saved) || saved!=input_number || !CFPreferencesSynchronize(suite,kCFPreferencesCurrentUser,kCFPreferencesCurrentHost)) return 182;
  CFPreferencesSetValue(prefkey,0,suite,kCFPreferencesCurrentUser,kCFPreferencesCurrentHost);
  CFPreferencesSetValue(prefkey,number2,kCFPreferencesAnyApplication,kCFPreferencesCurrentUser,kCFPreferencesCurrentHost);
  void *globalval=CFPreferencesCopyValue(prefkey,kCFPreferencesAnyApplication,kCFPreferencesCurrentUser,kCFPreferencesCurrentHost);
  hostnumber=0; if (!globalval || !CFNumberGetValue(globalval,6,&hostnumber) || hostnumber!=input_double) return 183;
  CFPreferencesSetValue(prefkey,0,kCFPreferencesAnyApplication,kCFPreferencesCurrentUser,kCFPreferencesCurrentHost);
  CFPreferencesSetValue(prefkey,number2,kCFPreferencesCurrentApplication,kCFPreferencesAnyUser,kCFPreferencesCurrentHost);
  void *anyuser=CFPreferencesCopyValue(prefkey,kCFPreferencesCurrentApplication,kCFPreferencesAnyUser,kCFPreferencesCurrentHost);
  saved=0; void *currentuser=CFPreferencesCopyValue(prefkey,kCFPreferencesCurrentApplication,kCFPreferencesCurrentUser,kCFPreferencesCurrentHost);
  hostnumber=0; if (!anyuser || !currentuser || !CFNumberGetValue(anyuser,6,&hostnumber) || hostnumber!=input_double || !CFNumberGetValue(currentuser,4,&saved) || saved!=input_number) return 184;
  CFPreferencesSetValue(prefkey,0,kCFPreferencesCurrentApplication,kCFPreferencesAnyUser,kCFPreferencesCurrentHost);
  CFRelease(anyuser); CFRelease(currentuser); CFRelease(globalval); CFRelease(suiteval); CFRelease(ownval); CFRelease(suite);
  CFRelease(hostval); CFRelease(anyval);
  CFPreferencesSetValue(prefkey,0,kCFPreferencesCurrentApplication,kCFPreferencesCurrentUser,kCFPreferencesCurrentHost);
  CFPreferencesSetValue(prefkey,0,kCFPreferencesCurrentApplication,kCFPreferencesCurrentUser,kCFPreferencesAnyHost);
  if (CFPreferencesCopyValue(prefkey,kCFPreferencesCurrentApplication,kCFPreferencesCurrentUser,kCFPreferencesAnyHost)) return 180;
  CFRelease(stored); CFRelease(prefkey); CFRelease(number); CFRelease(number2);
  void *ar=CFArrayCreateMutable(0,0,0), *br=CFArrayCreateMutable(0,0,0);
  CFArrayAppendValue(ar,(void *)11); CFArrayAppendValue(ar,(void *)22); CFArrayAppendValue(ar,(void *)33);
  CFArrayAppendArray(br,ar,(struct cfrange){1,2});
  CFArrayAppendArray(ar,ar,(struct cfrange){0,2});
  if (CFArrayGetCount(br)!=2 || CFArrayGetValueAtIndex(br,0)!=(void *)22 || CFArrayGetValueAtIndex(br,1)!=(void *)33 || CFArrayGetCount(ar)!=5 || CFArrayGetValueAtIndex(ar,3)!=(void *)11 || CFArrayGetValueAtIndex(ar,4)!=(void *)22) return 174;
  CFRelease(ar); CFRelease(br);
  U ios[20]={0}, vt[4]={0}, sentry[2]={0}, loc=0;
  vt[0]=0; ios[0]=(U)&vt[3]; ios_init(ios,(void *)1);
  if ((unsigned)ios[1]!=0x1002 || ios[2]!=6 || ios[4] || ios[5]!=1) return 126;
  ios_getloc(&loc,ios); void *facet=locale_facet(&loc,ctype_id);
  if (!facet) return 127;
  U *vtable=*(U **)facet; typedef int (*widenfn)(void *,int);
  if (((widenfn)vtable[7])(facet,' ')!=' ') return 128;
  sentry_init(sentry,ios); if (((unsigned char *)sentry)[0]!=1 || sentry[1]!=(U)ios) return 129;
  sentry_destroy(sentry);
  U loc2=0,loc3=0; locale_default(&loc2); locale_copy(&loc3,locale_classic());
  if (!loc2 || loc2!=loc || loc3!=loc || locale_assign(&loc2,&loc3)!=&loc2 || locale_facet(&loc3,ctype_id)!=facet) return 173;
  locale_destroy(&loc3); locale_destroy(&loc2); locale_destroy(&loc);
  ios_init(ios,0); sentry_init(sentry,ios); if (((unsigned char *)sentry)[0]) return 130;
  sentry_destroy(sentry);
  U sb[8]={0}, sv[14]={0}; stream_init(sb);
  if (!sb[0] || !sb[1] || sb[6] || sb[7]) return 131;
  sv[13]=(U)overflow_char; sb[0]=(U)sv;
  if (stream_put(sb,"abc",3)!=3 || stream_n!=3 || stream_capture[1]!='b') return 132;
  stream_n=32; if (stream_put(sb,"!",1)!=0) return 138;
  sv[12]=(U)capture_write; stream_n=0; ios_init(ios,sb);
  if (stream_int(ios,-42)!=ios || stream_n!=3 || stream_capture[0]!='-' || stream_capture[1]!='4' || stream_capture[2]!='2') return 133;
  stream_n=0; if (stream_uint64(ios,18446744073709551615UL)!=ios || stream_n!=20 || stream_capture[0]!='1' || stream_capture[19]!='5') return 137;
  ios_clear(ios,4); stream_n=0;
  if (stream_int(ios,7)!=ios || stream_n || (unsigned)ios[4]!=4) return 134;
  struct guest_statfs fs;
  if (guest_statfs("/Users/guest",&fs) || fs.bsize!=4096 || fs.blocks!=4096 || fs.bavail>fs.blocks || fs.files!=4096 || fs.name[0]!='y' || fs.mount[0]!='/') return 123;
  fs.bsize=17;
  if (guest_statfs("/not-present",&fs)!=-1 || *__error()!=2 || fs.bsize!=17) return 124;
  if (guest_statfs("",&fs)!=-1 || *__error()!=2 || fs.bsize!=17) return 125;
  if (mkdir("",0700)!=-1 || *__error()!=2) return 119;
  unsigned cv[4]={9,9,9,9}; char cb[4]={9,9,9,9};
  if (mbstowcs(0,"ab",0)!=2 || mbstowcs(cv,"ab",1)!=1 || cv[0]!=97 || cv[1]!=9) return 114;
  if (mbstowcs(cv,"ab",4)!=2 || cv[2] || wcstombs(0,cv,0)!=2 || wcstombs(cb,cv,1)!=1 || cb[1]!=9) return 115;
  if (wcstombs(cb,cv,4)!=2 || cb[2]) return 116;
  if (mbstowcs(cv,"\xff",4)!=(U)-1 || *__error()!=92) return 117;
  unsigned badwide[]={128,0};
  if (wcstombs(cb,badwide,4)!=(U)-1 || *__error()!=92) return 118;
  unsigned wz[]={65,66,0}, padded[]={9,9,9,9};
  if (wcslen(wz)!=2 || wcsncpy(padded,wz,4)!=padded || padded[0]!=65 || padded[1]!=66 || padded[2] || padded[3] || wmemchr(wz,66,2)!=wz+1 || wmemchr(wz,67,2)) return 105;
  if (strstr("abcd","bc")!=("abcd"+1) || strstr("abcd","zz")) return 109;
  unsigned char utf[]={0x41,0xf0,0x9f,0x98,0x80};
  void *frombytes=CFStringCreateWithBytes(0,utf,5,0x08000100,0);
  if (!frombytes || CFStringGetLength(frombytes)!=3 || CFStringCreateWithBytes(0,utf+1,1,0x08000100,0)) return 110;
  CFRelease(frombytes);
  unsigned short decomposed[]={0x65,0x301};
  void *original=CFStringCreateWithCharacters(0,decomposed,2);
  void *normalized=CFStringCreateMutableCopy(0,0,original);
  CFStringNormalize(normalized,2);
  unsigned char encoded[4]={0}; long converted=0;
  if (CFStringGetLength(original)!=2 || CFStringGetLength(normalized)!=1 ||
      CFStringGetBytes(normalized,(struct range){0,1},0x08000100,0,0,encoded,4,&converted)!=1 ||
      converted!=2 || encoded[0]!=0xc3 || encoded[1]!=0xa9 ||
      !CFStringIsEncodingAvailable(0x1c000100) || CFStringIsEncodingAvailable(12345)) return 113;
  CFRelease(normalized); CFRelease(original);
  U growstr[3]={0}; unsigned abc[]={65,66,67}; wassign(growstr,abc,3);
  wgrow(growstr,4,4,3,1,1,2);
  if (!(growstr[0]&1) || ((unsigned *)growstr[2])[0]!=65 || ((unsigned *)growstr[2])[3]!=67) return 115;
  growstr[1]=4; ((unsigned *)growstr[2])[1]=88; ((unsigned *)growstr[2])[2]=89; ((unsigned *)growstr[2])[4]=0;
  if (wfind(growstr,67,0)!=3) return 116; free((void *)growstr[2]);
  U wide_c[3]={0}; wassignz(wide_c,wz); wreserve(wide_c,20);
  if (!(wide_c[0]&1) || wide_c[1]!=2) return 106;
  if (wappend(wide_c,wz,2)!=wide_c || wide_c[1]!=4 || wrfind(wide_c,65,~0UL)!=2 || wcompare(wide_c,wz)<=0) return 107;
  werase(wide_c,1,2);
  if (wide_c[1]!=2 || ((unsigned *)wide_c[2])[0]!=65 || ((unsigned *)wide_c[2])[1]!=66 || ((unsigned *)wide_c[2])[2]) return 111;
  free((void *)wide_c[2]);
  U detached=0;
  if (pthread_create(&detached,0,simple_thread,(void *)42)) return 62;
  thread_detach(&detached);
  if (detached) return 63;
  thread_destroy(&detached);
  struct wide_short { unsigned char size,pad[3]; unsigned data[5]; } ws={6,{0}, {65,66,65,0,0}};
  if (wfind(&ws,65,0)!=0 || wfind(&ws,65,1)!=2 || wfind(&ws,66,2)!=~0UL || wfind(&ws,0,0)!=~0UL) return 58;
  unsigned wide_data[8]={0x10000,66,0,65,66,0x10000,67,0};
  struct wide_long { U cap,size; unsigned *data; } wl={9,7,wide_data};
  if (wfind(&wl,0x10000,1)!=5 || wfind(&wl,0,0)!=2 || wfind(&wl,67,7)!=~0UL) return 59;
  U *key=thread_local_data();
  if (!key || key!=thread_local_data() || pthread_getspecific(*key)) return 49;
  U thread_key; void *thread_result=0;
  if (pthread_create(&thread_key,0,tls_child,(void *)93) || pthread_join(thread_key,&thread_result)) return 50;
  if (thread_result!=(void *)93 || pthread_getspecific(*key) || malloc_size(child_struct)) return 51;
  void *local=malloc(8);
  thread_struct_init(local);
  if (!*(U *)local) return 52;
  thread_struct_destroy(local);
  if (*(U *)local) return 53;
  free(local);
  const char *version=zlibVersion();
  if (!version || version!=zlibVersion() || version[0]<'0' || version[0]>'9') return 60;
  U dots=0;
  for (U i=0; version[i] && i<64; i++) if (version[i]=='.') dots++;
  if (dots<1) return 61;
  static const unsigned char crc_input[]="123456789";
  if (crc32(123,0,9)!=0 || crc32(0,crc_input,9)!=0xcbf43926UL) return 25;
  if (crc32(crc32(0,crc_input,4),crc_input+4,5)!=0xcbf43926UL) return 26;
  static const unsigned char compressed[] = {120,156,51,52,50,54,49,53,51,183,176,4,0,9,30,1,222};
  unsigned char decoded[10] = {0}; struct zs z = {0};
  if (inflateInit_(&z,"1.2.13",sizeof(z))) return 27;
  z.next_in=compressed; z.avail_in=sizeof(compressed); z.next_out=decoded; z.avail_out=4;
  if (inflate(&z,0) || z.total_out!=4 || z.avail_out) return 28;
  z.next_out=decoded+4; z.avail_out=6;
  if (inflate(&z,0)!=1 || z.total_out!=9 || z.total_in!=sizeof(compressed)) return 29;
  for (unsigned i=0; i<9; i++) if (decoded[i]!=crc_input[i]) return 30;
  if (inflateEnd(&z) || z.state || inflateEnd(&z)!=-2) return 31;
  union { U bits; double d; } nan = { .bits=0x7ff8000000000001UL }, tiny = { .bits=1 };
  if (logf(1.0f)!=0.0f || exp(0.0)!=1.0 || fmod(5.5,2.0)!=1.5) return 32;
  if (__fpclassifyd(nan.d)!=1 || __fpclassifyd(0.0)!=3 || __fpclassifyd(1.0)!=4 || __fpclassifyd(tiny.d)!=5) return 33;
  union { unsigned bits; float f; } fnan={.bits=0x7fc00001U}, ftiny={.bits=1U}, finf={.bits=0x7f800000U}, fnegzero={.bits=0x80000000U};
  if (__fpclassifyf(fnan.f)!=1 || __fpclassifyf(finf.f)!=2 || __fpclassifyf(fnegzero.f)!=3 || __fpclassifyf(1.0f)!=4 || __fpclassifyf(ftiny.f)!=5) return 177;
  unsigned wa[]={65,98,0}, wb[]={97,66,0}, wc[]={97,67,0}, wd[4]={0};
  if (wcscasecmp(wa,wb) || wcscasecmp(wa,wc)>=0 || wcscasecmp(wc,wa)<=0 || wcscpy(wd,wa)!=wd || wd[0]!=65 || wd[1]!=98 || wd[2]) return 229;
  void *zone_allocation=malloc_zone_malloc(malloc_default_zone(), 37);
  if (!zone_allocation || malloc_size(zone_allocation)!=37) return 227;
  U (*zone_size)(void *,const void *)=*(U (**)(void *,const void *))((char *)malloc_default_zone()+16);
  if (!zone_size || zone_size(malloc_default_zone(),zone_allocation)!=37) return 232;
  ((unsigned char *)zone_allocation)[36]=42;
  void *zone_larger=malloc_zone_realloc(malloc_default_zone(),zone_allocation,80);
  if (!zone_larger || ((unsigned char *)zone_larger)[36]!=42 || zone_size(malloc_default_zone(),zone_larger)!=80) return 233;
  malloc_zone_free(malloc_default_zone(),zone_larger);
  if (malloc_size(zone_larger)) return 228;
  void *zone=malloc_default_zone();
  void *(*zone_malloc)(void *,U)=*(void *(**)(void *,U))((char *)zone+24);
  void *(*zone_calloc)(void *,U,U)=*(void *(**)(void *,U,U))((char *)zone+32);
  void (*zone_free)(void *,void *)=*(void (**)(void *,void *))((char *)zone+48);
  void *(*zone_realloc)(void *,void *,U)=*(void *(**)(void *,void *,U))((char *)zone+56);
  if (!zone_malloc || !zone_calloc || !zone_free || !zone_realloc) return 234;
  unsigned char *indirect=zone_malloc(zone,11);
  if (!indirect || zone_size(zone,indirect)!=11) return 235;
  indirect[10]=91; indirect=zone_realloc(zone,indirect,20);
  if (!indirect || indirect[10]!=91 || zone_size(zone,indirect)!=20) return 236;
  zone_free(zone,indirect); if (zone_size(zone,indirect)) return 237;
  indirect=zone_calloc(zone,4,7);
  if (!indirect || zone_size(zone,indirect)!=28 || indirect[0] || indirect[27]) return 238;
  zone_free(zone,indirect);
  unsigned char *large=malloc(3UL<<20);
  if (!large || malloc_size(large)!=(3UL<<20)) return 34;
  large[0]=17; large[(3UL<<20)-1]=43;
  unsigned char *larger=realloc(large,4UL<<20);
  if (!larger || larger[0]!=17 || larger[(3UL<<20)-1]!=43) return 35;
  free(larger);
  large=calloc(3,1UL<<20);
  if (!large || large[0] || large[(3UL<<20)-1]) return 36;
  free(large);
  if (malloc((16UL<<20)+1) || calloc(~0UL,2)) return 37;
  if (!NSPDFPboardType || !NSURLPboardType || !NSInkTextPboardType ||
      NSPDFPboardType==NSURLPboardType) return 38;
  void *fm=objc_msgSend(objc_getClass("NSFileManager"),sel_registerName("defaultManager"));
  void *url=objc_msgSend(fm,sel_registerName("URLForDirectory:inDomain:appropriateForURL:create:error:"),14UL,1UL,0,0UL,0);
  void *path=objc_msgSend(url,sel_registerName("path"));
  const char *pathstr=objc_msgSend(path,sel_registerName("UTF8String"));
  if (!pathstr || !strstr(pathstr,"/Users/guest/Library/Application Support")) return 110;
  if (objc_msgSend(fm,sel_registerName("URLForDirectory:inDomain:appropriateForURL:create:error:"),999UL,1UL,0,0UL,0)) return 111;
  if (objc_msgSend(fm,sel_registerName("URLForDirectory:inDomain:appropriateForURL:create:error:"),14UL,2UL,0,0UL,0)) return 112;
  void *bundle=objc_msgSend(objc_getClass("NSBundle"),sel_registerName("mainBundle"));
  path=objc_msgSend(bundle,sel_registerName("resourcePath"));
  pathstr=objc_msgSend(path,sel_registerName("UTF8String"));
  if (!pathstr || !strstr(pathstr,"/Contents/Resources")) return 113;
  void *windowclass=objc_getClass("NSWindow");
  void *window=objc_msgSend(windowclass,sel_registerName("alloc"));
  struct rect rect={0,0,100,80};
  typedef void *(*window_init)(void *,void *,struct rect,U,U,U,void *);
  window=((window_init)objc_msgSend)(window,sel_registerName("initWithContentRect:styleMask:backing:defer:screen:"),rect,0,2,0,0);
  if (!window || !objc_msgSend(window,sel_registerName("contentView"))) return 39;
  objc_release(window);
  void *view=objc_msgSend(objc_getClass("NSView"),sel_registerName("alloc"));
  typedef void *(*view_init)(void *,void *,struct rect);
  view=((view_init)objc_msgSend)(view,sel_registerName("initWithFrame:"),rect);
  void *rects=(void *)1; U count=17;
  objc_msgSend(view,sel_registerName("getRectsBeingDrawn:count:"),&rects,&count);
  if (rects || count) return 40;
  objc_release(view);
  void *aligned=(void *)1;
  if (posix_memalign(&aligned,32,405632) || !aligned || ((U)aligned&31) || malloc_size(aligned)!=405632) return 41;
  free(aligned); aligned=(void *)1;
  if (posix_memalign(&aligned,3,32)!=22 || aligned!=(void *)1) return 42;
  if (posix_memalign(&aligned,4096,3UL<<20) || !aligned || ((U)aligned&4095)) return 43;
  ((unsigned char *)aligned)[(3UL<<20)-1]=99; free(aligned);
  aligned=(void *)1;
  if (posix_memalign(&aligned,32,(64UL<<20)+1)!=12 || aligned!=(void *)1) return 44;
  if (posix_memalign(&aligned,32,(32UL<<20)+32768) || !aligned || ((U)aligned&31) || malloc_size(aligned)!=(32UL<<20)+32768) return 166;
  free(aligned);
  U opaque=0x123456789abcdef0UL;
  if (objc_retain(&opaque)!=&opaque) return 1;
  objc_release(&opaque);
  if (opaque!=0x123456789abcdef0UL || objc_retain((void *)0)!=(void *)0) return 2;
  objc_release((void *)0);
  if (pthread_mutex_init(lock,0) || pthread_mutex_trylock(lock)) return 3;
  if (pthread_mutex_trylock(lock)!=16) return 4;
  U thread; void *result=0;
  if (pthread_create(&thread,0,other,(void *)42) || pthread_join(thread,&result)) return 5;
  if (result!=(void *)42 || busy!=16 || forbidden!=1) return 6;
  if (pthread_mutex_unlock(lock) || pthread_mutex_unlock(lock)!=1) return 7;
  if (pthread_mutex_trylock(lock)) return 8;
  if (pthread_cond_init(condition,0)) return 9;
  struct timespec invalid={0,1000000000}, expired={0,0};
  if (pthread_cond_timedwait(condition,lock,&invalid)!=22) return 10;
  if (pthread_mutex_trylock(lock)!=16) return 11; /* invalid time retains ownership */
  if (pthread_cond_timedwait(condition,lock,&expired)!=60) return 12;
  if (pthread_mutex_trylock(lock)!=16) return 13; /* timeout reacquired mutex */
  if (pthread_cond_destroy(condition) || pthread_mutex_unlock(lock) || pthread_mutex_destroy(lock)) return 14;
  __asm__ volatile("movdqu %0, %%xmm7" : : "m"(pattern) : "xmm7");
  int v=_setjmp(jumpbuf);
  if (!v) { __asm__ volatile("pxor %%xmm7, %%xmm7" : : : "xmm7"); dojump(7); }
  __asm__ volatile("movdqu %%xmm7, %0" : "=m"(vector_out));
  if (v!=7 || vector_out[0]!=pattern[0] || vector_out[1]!=pattern[1]) return 15;
  v=sigsetjmp(jumpbuf,0);
  if (!v) siglongjmp(jumpbuf,0);
  if (v!=1) return 16;
  unsigned mask=2, changed=4, observed=0;
  if (sigprocmask(3,&mask,0)) return 17;
  v=setjmp(jumpbuf);
  if (!v) { if (sigprocmask(3,&changed,0)) return 18; longjmp(jumpbuf,9); }
  if (v!=9 || sigprocmask(1,0,&observed) || observed!=mask) return 19;
  v=sigsetjmp(jumpbuf,1);
  if (!v) { if (pthread_sigmask(3,&changed,0)) return 20; siglongjmp(jumpbuf,3); }
  if (v!=3 || pthread_sigmask(1,0,&observed) || observed!=mask) return 21;
  v=sigsetjmp(jumpbuf,0);
  if (!v) { if (sigprocmask(3,&changed,0)) return 22; siglongjmp(jumpbuf,4); }
  if (v!=4 || sigprocmask(1,0,&observed) || observed!=changed) return 23;
  if (pthread_sigmask(99,&mask,0)!=22) return 24;
  return 0;
}
