#include "../Surface-source/API.h"
@interface NSApplication (RunRestart)
-(void)setDelegate:(id)d;-(void)stop:(id)sender;-(void)terminate:(id)sender;@end
static int terminationAsked;
@interface LaunchStop:NSObject @end
@implementation LaunchStop
-(long)applicationShouldTerminate:(id)sender {(void)sender;terminationAsked++;return 0;}
-(void)applicationDidFinishLaunching:(id)note {(void)note;NSApplication *app=[NSApplication sharedApplication];[app terminate:0];[app stop:0];}
@end
@interface NSPanel:NSWindow @end
@interface NSView (Backing)
-(void)setLayer:(id)p;-(id)window;@end
@interface NSColor:NSObject
+(id)colorWithDeviceRed:(double)r green:(double)g blue:(double)b alpha:(double)a;-(Ref)CGColor;@end
@interface CALayer:NSObject
+(id)layer;-(void)setBackgroundColor:(Ref)p;@end
@interface CABackdropLayer:CALayer @end
@interface NSEvent (Scrolling)
-(double)scrollingDeltaY;@end
@interface NSPasteboard:NSObject
+(id)generalPasteboard;-(long)clearContents;-(signed char)setString:(id)s forType:(id)t;-(id)stringForType:(id)t;@end
extern id NSPasteboardTypeString;extern Ref MTLCreateSystemDefaultDevice(void),MTLCopyAllDevices(void),CGWindowListCopyWindowInfo(unsigned,unsigned);extern long CFArrayGetCount(Ref);
@interface TestPaper:NSView{CALayer *paper;}-(void)begin;@end
@implementation TestPaper
-(void)begin {paper=[CABackdropLayer layer];[paper setBackgroundColor:[[NSColor colorWithDeviceRed:1 green:0 blue:0 alpha:1] CGColor]];[self setLayer:paper];}
-(void)scrollWheel:(NSEvent*)ev {if([ev scrollingDeltaY]>0){[paper setBackgroundColor:[[NSColor colorWithDeviceRed:0 green:1 blue:0 alpha:1] CGColor]];[[self window] setTitle:@"Scrolled"];}}
-(void)copy:(id)sender {(void)sender;NSPasteboard*b=[NSPasteboard generalPasteboard];[b clearContents];[b setString:@"From guest paper" forType:NSPasteboardTypeString];}
-(void)paste:(id)sender {(void)sender;NSString*s=[[NSPasteboard generalPasteboard] stringForType:NSPasteboardTypeString];if(s)[[self window] setTitle:s];}
@end
int main(void){Ref devices=MTLCopyAllDevices();if(!devices||CFArrayGetCount(devices)!=(MTLCreateSystemDefaultDevice()?1:0))return 2;CFRelease(devices);NSApplication *app=[NSApplication sharedApplication];LaunchStop *delegate=[[LaunchStop alloc] init];[app setDelegate:delegate];[app run];if(terminationAsked!=1)return 4;Rect r={{0,0},{240,120}};NSPanel *p=[[NSPanel alloc] initWithContentRect:r styleMask:3 backing:2 defer:0];TestPaper *v=[[TestPaper alloc] initWithFrame:r];[v begin];[p setContentView:v];if([v window]!=p)return 5;[p setContentView:0];if([v window])return 6;[p setContentView:v];if([v window]!=p)return 7;[p makeFirstResponder:v];[p setTitle:@"Paper"];[p makeKeyAndOrderFront:0];Ref list=CGWindowListCopyWindowInfo(0,0);if(!list||CFArrayGetCount(list)!=1)return 3;CFRelease(list);[app run];return 0;}
