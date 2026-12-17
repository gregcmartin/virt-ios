// Native iPhoneOS render-and-wait test. Only pixels from our own offscreen
// texture are read. Match the 860x1864 Vulkan probe's three composited layers.
#import <Foundation/Foundation.h>
#import <Metal/Metal.h>
#include <chrono>
#include <cstdio>
#include <cstdint>
#include <vector>

static const char *shader = R"MSL(
#include <metal_stdlib>
using namespace metal;
vertex float4 layerVertex(uint id [[vertex_id]]) {
    float2 p = float2((id << 1) & 2, id & 2);
    return float4(p * 2.0 - 1.0, 0.0, 1.0);
}
fragment float4 layerFragment(float4 pos [[position]], constant int2 &pc [[buffer(0)]]) {
    float y = fmod(pos.y+float(pc.y),280.0f);
    if (pc.x==0) return float4(.92,.94,.96,1);
    if (pc.x==1) {
        float2 d=max(abs(float2(pos.x-430.0f,y-140.0f))-float2(372,98),float2(0));
        return float4(1,1,1,clamp(29.0f-length(d),0.0f,1.0f));
    }
    bool box=pos.x>=54 && pos.x<254 && y>40 && y<240;
    bool line=pos.x>282 && pos.x<690 && y>55 && y<165 && fmod(y,40.0f)<18;
    return box ? float4(.24,y/290.0f,.58,.94) : float4(.08,.14,.23,line ? .85 : 0.0);
}
)MSL";

static int fail(const char *step, NSInteger code=0) {
    printf("failed %s %ld\ndone\n",step,(long)code);
    fflush(stdout);
    return 1;
}

int main() {
    @autoreleasepool {
        constexpr NSUInteger width=860, height=1864;
        id<MTLDevice> device=MTLCreateSystemDefaultDevice();
        if (!device) return fail("device");
        id<MTLCommandQueue> queue=[device newCommandQueue];
        if (!queue) return fail("queue");
        NSError *error=nil;
        id<MTLLibrary> lib=[device newLibraryWithSource:[NSString stringWithUTF8String:shader]
                                               options:nil error:&error];
        if (!lib) return fail("compiler",error.code);
        MTLRenderPipelineDescriptor *pipeline=[MTLRenderPipelineDescriptor new];
        pipeline.vertexFunction=[lib newFunctionWithName:@"layerVertex"];
        pipeline.fragmentFunction=[lib newFunctionWithName:@"layerFragment"];
        auto blend=pipeline.colorAttachments[0];
        blend.pixelFormat=MTLPixelFormatBGRA8Unorm;
        blend.blendingEnabled=YES;
        blend.sourceRGBBlendFactor=MTLBlendFactorSourceAlpha;
        blend.destinationRGBBlendFactor=MTLBlendFactorOneMinusSourceAlpha;
        blend.sourceAlphaBlendFactor=MTLBlendFactorOne;
        blend.destinationAlphaBlendFactor=MTLBlendFactorOneMinusSourceAlpha;
        id<MTLRenderPipelineState> pso=[device newRenderPipelineStateWithDescriptor:pipeline error:&error];
        if (!pso) return fail("pipeline",error.code);
        auto desc=[MTLTextureDescriptor texture2DDescriptorWithPixelFormat:blend.pixelFormat
                                                 width:width height:height mipmapped:NO];
        desc.storageMode=MTLStorageModeShared;
        desc.usage=MTLTextureUsageRenderTarget;
        id<MTLTexture> surface=[device newTextureWithDescriptor:desc];
        if (!surface) return fail("surface");
        auto pass=[MTLRenderPassDescriptor renderPassDescriptor];
        pass.colorAttachments[0].texture=surface;
        pass.colorAttachments[0].loadAction=MTLLoadActionDontCare;
        pass.colorAttachments[0].storeAction=MTLStoreActionStore;
        double elapsed[48];
        for (int i=-8;i<48;++i) {
            @autoreleasepool {
                using namespace std::chrono;
                auto start=steady_clock::now();
                id<MTLCommandBuffer> cb=[queue commandBuffer];
                auto encoder=[cb renderCommandEncoderWithDescriptor:pass];
                if (!encoder) return fail("encoder");
                [encoder setRenderPipelineState:pso];
                for (int layer=0;layer<3;++layer) {
                    int data[2]={layer,(i+8)*7};
                    [encoder setFragmentBytes:data length:sizeof(data) atIndex:0];
                    [encoder drawPrimitives:MTLPrimitiveTypeTriangle vertexStart:0 vertexCount:3];
                }
                [encoder endEncoding];
                [cb commit];
                [cb waitUntilCompleted];
                if (cb.status!=MTLCommandBufferStatusCompleted) return fail("submit",cb.error.code);
                if (i>=0) elapsed[i]=duration<double,std::milli>(steady_clock::now()-start).count();
            }
        }
        std::vector<uint32_t> pixels(width*height);
        [surface getBytes:pixels.data() bytesPerRow:width*4
                fromRegion:MTLRegionMake2D(0,0,width,height) mipmapLevel:0];
        // Final row offset is 105. Check the background, tile, card and text.
        auto match=[&](NSUInteger x, NSUInteger y, int r,int g,int b) {
            uint32_t px=pixels[y*width+x];
            return abs(int(px>>16&255)-r)<=3 && abs(int(px>>8&255)-g)<=3 &&
                   abs(int(px&255)-b)<=3 && (px>>24)==255;
        };
        if (!match(0,0,235,240,245) || !match(100,0,73,102,154) ||
            !match(760,0,255,255,255) || !match(400,20,56,69,88)) return fail("pixels");
        uint64_t hash=14695981039346656037ULL;
        for (auto px:pixels) hash=(hash^px)*1099511628211ULL;
        printf("%016llx\n",(unsigned long long)hash);
        for (double ms:elapsed) printf("%.3f ",ms);
        puts("\ndone");
        fflush(stdout);
    }
    return 0;
}
