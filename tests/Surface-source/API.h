// Minimal public ABI declarations for a headerless Intel macOS conformance build.
typedef unsigned long U;typedef signed long L;typedef struct {double x,y;} Point;typedef struct {Point origin;struct {double w,h;} size;} Rect;typedef void *Ref;
@interface NSObject
+(id)alloc;+(id)new;-(id)init;-(void)release;@end
@interface NSString:NSObject
+(id)stringWithUTF8String:(const char*)s;-(const char*)UTF8String;-(id)stringByAppendingString:(id)s;@end
@interface NSBundle:NSObject
+(id)mainBundle;-(NSString*)executablePath;@end
@interface NSApplication:NSObject
+(id)sharedApplication;-(void)run;@end
@interface NSView:NSObject
-(id)initWithFrame:(Rect)r;-(void)setNeedsDisplay:(signed char)yes;@end
@interface NSWindow:NSObject
-(id)initWithContentRect:(Rect)r styleMask:(U)m backing:(U)b defer:(signed char)d;-(void)setContentView:(id)v;-(signed char)makeFirstResponder:(id)v;-(void)setTitle:(id)s;-(void)makeKeyAndOrderFront:(id)p;@end
@interface NSGraphicsContext:NSObject
+(id)currentContext;-(Ref)CGContext;@end
@interface NSEvent:NSObject
-(NSString*)characters;-(Point)locationInWindow;@end
@interface InkBase:NSView
-(int)scaleValue:(int)x;@end
@interface InkBase (Badge)
-(int)accent:(int)x;@end
extern int load_steps;
extern int pipe(int f[2]),close(int fd),posix_spawn(int*,const char*,void*,void*,char*const*,char*const*),posix_spawn_file_actions_init(void**),posix_spawn_file_actions_destroy(void**),posix_spawn_file_actions_adddup2(void**,int,int),posix_spawn_file_actions_addclose(void**,int),waitpid(int,int*,int);extern L read(int,void*,U),write(int,const void*,U);
extern void CGContextFillRect(Ref,Rect),CGContextSetRGBFillColor(Ref,double,double,double,double),CGContextSetTextPosition(Ref,double,double),CTLineDraw(Ref,Ref),CFRelease(Ref);
extern const Ref kCTFontAttributeName;extern Ref CTFontCreateWithName(id,double,void*),CFDictionaryCreate(void*,const void**,const void**,L,void*,void*),CFAttributedStringCreate(Ref,id,Ref),CTLineCreateWithAttributedString(Ref);extern double CTLineGetTypographicBounds(Ref,double*,double*,double*);
extern unsigned mach_task_self_,bootstrap_port;extern int mach_port_allocate(unsigned,int,unsigned*),bootstrap_register(unsigned,const char*,unsigned),mach_msg(void*,unsigned,unsigned,unsigned,unsigned,unsigned,unsigned);
extern Ref CGColorSpaceCreateDeviceRGB(void),CGBitmapContextCreate(void*,U,U,U,U,Ref,unsigned),CGBitmapContextGetData(Ref);extern void CGColorSpaceRelease(Ref),CGContextRelease(Ref);
