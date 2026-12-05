#include "API.h"
int load_steps;
@implementation InkBase
+(void)load{load_steps=1;}
-(int)scaleValue:(int)x{return x*3;}
@end
@implementation InkBase (Badge)
+(void)load{load_steps=load_steps*10+2;}
-(int)accent:(int)x{return x^0x35;}
@end
