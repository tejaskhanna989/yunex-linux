"""Build the SDK-free Intel ABI probe in runner scratch with clang/ld64.lld."""
from pathlib import Path
import plistlib, shutil, subprocess, sys, tempfile
src=Path(__file__).resolve().parent
app=Path(sys.argv[1]); mac=app/'Contents/MacOS'; mac.mkdir(parents=True)
with tempfile.TemporaryDirectory() as tmp:
    tmp=Path(tmp)
    def stub(name, symbols, path):
        p=tmp/(name+'.tbd')
        p.write_text("--- !tapi-tbd-v3\narchs: [ x86_64 ]\nplatform: macosx\ninstall-name: '"+path+"'\nexports:\n  - archs: [ x86_64 ]\n    symbols: [ "+', '.join("'"+v+"'" for v in symbols.split())+" ]\n...\n")
        return p
    system=stub('system','_execve ___error _chdir _getcwd _open _strdup _bzero _wcslen _wcsncpy ___cxa_atexit _malloc _posix_memalign _calloc _realloc _free _malloc_size _logf _exp _fmod ___fpclassifyd __setjmp __longjmp _setjmp _longjmp _sigsetjmp _siglongjmp _sigprocmask _pthread_sigmask _pthread_mutex_init _pthread_mutex_lock _pthread_mutex_trylock _pthread_mutex_unlock _pthread_mutex_destroy _pthread_cond_init _pthread_cond_timedwait _pthread_cond_destroy _pthread_create _pthread_join _pthread_getspecific _pthread_setspecific dyld_stub_binder','/usr/lib/libSystem.B.dylib')
    zlib=stub('zlib','_zlibVersion _crc32 _inflateInit_ _inflate _inflateEnd','/usr/lib/libz.1.dylib')
    appkit=stub('appkit','_NSPDFPboardType _NSURLPboardType _NSInkTextPboardType','/System/Library/Frameworks/AppKit.framework/Versions/C/AppKit')
    cf=stub('cf','_CFStringCreateWithCharacters _CFStringGetBytes _CFStringGetLength _CFDictionaryCreateMutable _CFDictionarySetValue _CFDictionaryGetValue _CFAttributedStringCreate _CFNumberGetValue _kCFTypeDictionaryKeyCallBacks _kCFTypeDictionaryValueCallBacks _CFRelease','/System/Library/Frameworks/CoreFoundation.framework/Versions/A/CoreFoundation')
    cg=stub('cg','_CGColorSpaceCreateWithName _CGColorSpaceRelease _kCGColorSpaceGenericRGB _kCGColorSpaceSRGB _CGBitmapContextCreate _CGBitmapContextGetData _CGContextSetRGBFillColor _CGContextFillRect _CGContextRelease','/System/Library/Frameworks/CoreGraphics.framework/Versions/A/CoreGraphics')
    ct=stub('ct','_CTFontCreateUIFontForLanguage _CTFontGetSize _CTFontCopyFontDescriptor _CTFontDescriptorCopyAttribute _kCTFontSizeAttribute _kCTFontFamilyNameAttribute _kCTFontTraitsAttribute _kCTFontWeightTrait _kCTFontSymbolicTrait _CTLineCreateWithAttributedString _CTLineGetTypographicBounds _kCTFontAttributeName','/System/Library/Frameworks/CoreText.framework/Versions/A/CoreText')
    cxx=stub('cxx','___dynamic_cast __ZTVN10__cxxabiv117__class_type_infoE __ZTVN10__cxxabiv120__si_class_type_infoE __ZNSt3__119__thread_local_dataEv __ZNSt3__115__thread_structC1Ev __ZNSt3__115__thread_structD1Ev __ZNSt3__16thread6detachEv __ZNSt3__16threadD1Ev __ZNSt3__112basic_stringIwNS_11char_traitsIwEENS_9allocatorIwEEE6assignEPKw __ZNSt3__112basic_stringIwNS_11char_traitsIwEENS_9allocatorIwEEE6assignEmw __ZNSt3__112basic_stringIwNS_11char_traitsIwEENS_9allocatorIwEEEaSEw __ZNSt3__112basic_stringIwNS_11char_traitsIwEENS_9allocatorIwEEE6assignERKS5_mm __ZNSt3__112basic_stringIwNS_11char_traitsIwEENS_9allocatorIwEEE6appendEPKwm __ZNSt3__112basic_stringIwNS_11char_traitsIwEENS_9allocatorIwEEE6appendEPKw __ZNSt3__112basic_stringIwNS_11char_traitsIwEENS_9allocatorIwEEE6appendEmw __ZNSt3__112basic_stringIwNS_11char_traitsIwEENS_9allocatorIwEEE9push_backEw __ZNSt3__112basic_stringIwNS_11char_traitsIwEENS_9allocatorIwEEE7reserveEm __ZNKSt3__112basic_stringIwNS_11char_traitsIwEENS_9allocatorIwEEE5rfindEwm __ZNKSt3__112basic_stringIwNS_11char_traitsIwEENS_9allocatorIwEEE7compareEPKw __ZNSt3__112basic_stringIwNS_11char_traitsIwEENS_9allocatorIwEEE6assignEPKwm __ZNSt3__112basic_stringIwNS_11char_traitsIwEENS_9allocatorIwEEEaSERKS5_ __ZNKSt3__112basic_stringIwNS_11char_traitsIwEENS_9allocatorIwEEE4findEwm','/usr/lib/libc++.1.dylib')
    objc=stub('objc','_objc_retain _objc_release _objc_getClass _sel_registerName _objc_msgSend','/usr/lib/libobjc.A.dylib')
    cc=shutil.which('clang'); ld=shutil.which('ld64.lld')
    if not cc or not ld: raise RuntimeError('Intel ABI probe requires clang and ld64.lld')
    subprocess.run([cc,'-target','x86_64-apple-macos12','-O1','-nostdinc','-ffreestanding','-fno-builtin','-fno-stack-protector','-c',src/'probe.c','-o',tmp/'probe.o'],check=True)
    rtti=tmp/'rtti.cpp'
    rtti.write_text('class Base { public: virtual int value(){return 1;} }; class Mid: public Base {}; class Derived: public Mid { public: int value() override {return 2;} }; class Other: public Base {}; __attribute__((noinline)) Derived *cast(Base *p) { return dynamic_cast<Derived *>(p); } __attribute__((noinline)) Mid *cast_mid(Base *p) { return dynamic_cast<Mid *>(p); } extern "C" int test_rtti(int fail) { Derived d; Other o; Base *p=fail ? static_cast<Base *>(&o) : static_cast<Base *>(&d); if (fail) return cast(p)==0; return cast(p)==&d && cast_mid(p)==&d; }')
    subprocess.run([cc,'-x','c++','-target','x86_64-apple-macos12','-O1','-nostdinc','-ffreestanding','-fno-exceptions','-fno-stack-protector','-c',rtti,'-o',tmp/'rtti.o'],check=True)
    subprocess.run([ld,'-arch','x86_64','-platform_version','macos','12','12','-no_uuid','-fixup_chains',tmp/'probe.o',tmp/'rtti.o',system,objc,zlib,appkit,cxx,cf,ct,cg,'-o',mac/'Probe'],check=True)
    next_src=tmp/'next.c'
    next_src.write_text('static int eq(const char *a,const char *b) { while (*a && *a==*b) { ++a; ++b; } return *a==*b; } int main(int argc,char **argv,char **env) { return argc==2 && eq(argv[0],"custom-argv0") && eq(argv[1],"argument") && env && env[0] && eq(env[0],"YX_TEST=abc") && !env[1] ? 55 : 57; }')
    subprocess.run([cc,'-target','x86_64-apple-macos12','-O1','-nostdinc','-ffreestanding','-fno-stack-protector','-c',next_src,'-o',tmp/'next.o'],check=True)
    subprocess.run([ld,'-arch','x86_64','-platform_version','macos','12','12','-no_uuid','-fixup_chains',tmp/'next.o',system,'-o',mac/'Next'],check=True)
(app/'Contents/Info.plist').write_bytes(plistlib.dumps(dict(CFBundlePackageType='APPL',CFBundleExecutable='Probe',CFBundleIdentifier='org.yunx.abi011',LSMinimumSystemVersion='12.0')))
