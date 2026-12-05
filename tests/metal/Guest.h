/* Headerless, clean-room declarations of just the guest calls exercised. */
extern id MTLCreateSystemDefaultDevice(void);
extern Ref MTLCopyAllDevices(void);
@interface MTLTextureDescriptor : NSObject
+ (id)texture2DDescriptorWithPixelFormat:(U)f
                                   width:(U)w
                                  height:(U)h
                               mipmapped:(char)m;
@end
@interface MTLRenderPassDescriptor : NSObject
+ (id)renderPassDescriptor;
@end
typedef struct {
  U x, y, z;
} YXGrid;
typedef struct {
  double r, g, b, a;
} YXClear;
@interface NSObject (MetalTransfer)
- (id)colorAttachments;
- (id)objectAtIndexedSubscript:(U)i;
- (void)setTexture:(id)t;
- (void)setLoadAction:(U)a;
- (void)setStoreAction:(U)a;
- (void)setClearColor:(YXClear)c;
- (void)setBuffer:(id)b offset:(U)o atIndex:(U)i;
- (void)setComputePipelineState:(id)p;
- (void)dispatchThreads:(YXGrid)g threadsPerThreadgroup:(YXGrid)s;
- (void)setDevice:(id)d;
- (id)device;
- (id)nextDrawable;
- (id)texture;
- (U)width;
- (U)height;
- (Ref)iosurface;
- (id)newCommandQueue;
- (id)commandBuffer;
- (id)renderCommandEncoderWithDescriptor:(id)d;
- (id)computeCommandEncoder;
- (id)blitCommandEncoder;
- (void)endEncoding;
- (void)copyFromBuffer:(id)a
          sourceOffset:(U)x
              toBuffer:(id)b
     destinationOffset:(U)y
                  size:(U)n;
- (void)presentDrawable:(id)d;
- (void)commit;
- (void)waitUntilCompleted;
- (U)status;
- (id)newTextureWithDescriptor:(id)d;
- (id)newTextureWithDescriptor:(id)d iosurface:(Ref)s plane:(U)p;
- (id)newBufferWithBytes:(Ref)p length:(U)n options:(U)o;
- (id)newBufferWithLength:(U)n options:(U)o;
- (Ref)contents;
- (U)length;
- (id)newLibraryWithSource:(id)s options:(id)o error:(id *)e;
- (id)newFunctionWithName:(id)n;
- (id)newComputePipelineStateWithFunction:(id)f error:(id *)e;
@end

static id device, queue, layer;
static int resources(Ref surface) {
  device = MTLCreateSystemDefaultDevice();
  Ref devices = MTLCopyAllDevices();
  if (!device || CFArrayGetCount(devices) != 1 ||
      CFArrayGetValueAtIndex(devices, 0) != device)
    return 61;
  CFRelease(devices);
  queue = [device newCommandQueue];
  if (!queue || [queue device] != device)
    return 62;
  U word = 0x1234010203048765ul;
  id a = [device newBufferWithBytes:&word length:8 options:0],
     b = [device newBufferWithLength:16 options:0];
  if ([b length] != 16 || !a || *(U *)[b contents])
    return 63;
  id cb = [queue commandBuffer], enc = [cb blitCommandEncoder];
  [enc copyFromBuffer:a sourceOffset:0 toBuffer:b destinationOffset:8 size:8];
  [enc endEncoding];
  if (((U *)[b contents])[1])
    return 64; // deferred execution, no write on encode
  [a release];
  [cb commit];
  [cb waitUntilCompleted];
  if ([cb status] != 4 || ((U *)[b contents])[1] != word || *(U *)[b contents])
    return 65;
  [b release];
  id desc = [MTLTextureDescriptor texture2DDescriptorWithPixelFormat:80
                                                               width:80
                                                              height:48
                                                           mipmapped:0];
  id t = [device newTextureWithDescriptor:desc],
     u = [device newTextureWithDescriptor:desc iosurface:surface plane:0];
  if (!t || !u || [u iosurface] != surface || [t width] != 80 ||
      [t height] != 48 ||
      [device newTextureWithDescriptor:desc iosurface:surface plane:1])
    return 66;
  id rp = [MTLRenderPassDescriptor renderPassDescriptor],
     at = [[rp colorAttachments] objectAtIndexedSubscript:0];
  [at setTexture:t];
  [at setLoadAction:2];
  [at setStoreAction:1];
  [at setClearColor:(YXClear){1., 0., 1., 1.}];
  id clear = [queue commandBuffer];
  id render = [clear renderCommandEncoderWithDescriptor:rp];
  [render endEncoding];
  I *pixels = IOSurfaceGetBaseAddress([t iosurface]);
  if (!pixels || pixels[0])
    return 73;
  [clear commit];
  [clear waitUntilCompleted];
  if (pixels[0] != 0xffff00ffu || pixels[80 * 48 - 1] != 0xffff00ffu)
    return 74;
  [t release];
  [u release];
  id err = 0, lib = [device newLibraryWithSource:@"kernel void testKernel() {}"
                                         options:0
                                           error:&err];
  id fn = [lib newFunctionWithName:@"testKernel"];
  if (err || !fn || [lib newFunctionWithName:@"notInLibrary"] ||
      [device newComputePipelineStateWithFunction:fn error:&err] || !err)
    return 67;
  [fn release];
  [lib release];
  lib = [device newLibraryWithSource:
                    @"kernel void shift(device const uint *x [[buffer(0)]], "
                    @"device uint *y [[buffer(1)]], uint lane "
                    @"[[thread_position_in_grid]]) { y[lane] = x[lane] + 17; }"
                             options:0
                               error:&err];
  fn = [lib newFunctionWithName:@"shift"];
  id pipe = [device newComputePipelineStateWithFunction:fn error:&err];
  if (!pipe || err)
    return 75;
  I words[18];
  for (I i = 0; i < 18; i++)
    words[i] = 0xfffffff0u + i;
  a = [device newBufferWithBytes:words length:sizeof words options:0];
  b = [device newBufferWithLength:sizeof words options:0];
  cb = [queue commandBuffer];
  enc = [cb computeCommandEncoder];
  [enc setComputePipelineState:pipe];
  [enc setBuffer:a offset:4 atIndex:0];
  [enc setBuffer:b offset:4 atIndex:1];
  [enc dispatchThreads:(YXGrid){16, 1, 1}
      threadsPerThreadgroup:(YXGrid){1, 1, 1}];
  [enc endEncoding];
  I *res = [b contents];
  if (!res || res[1])
    return 76;
  [a release];
  [cb commit];
  [cb waitUntilCompleted];
  if (res[0] || res[17])
    return 77;
  for (I i = 1; i <= 16; i++)
    if (res[i] != words[i] + 17u)
      return 78;
  [b release];
  [pipe release];
  [fn release];
  [lib release];
  return 0;
}
static int show_frame(void) {
  id cb = [queue commandBuffer], d = [layer nextDrawable];
  if (!cb || !d || ![[d texture] iosurface] || [cb status])
    return 68;
  id r = [cb renderCommandEncoderWithDescriptor:[MTLRenderPassDescriptor
                                                    renderPassDescriptor]];
  [r endEncoding];
  id c = [cb computeCommandEncoder];
  [c endEncoding];
  if (!c || !r)
    return 70;
  [cb presentDrawable:d];
  [cb commit];
  [cb waitUntilCompleted];
  return [cb status] != 4 ? 71 : 0;
}
