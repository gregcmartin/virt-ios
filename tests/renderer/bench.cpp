// Offscreen compositor probe for the Linux VM. No WSI, iOS display or shared guest memory.
#include <vulkan/vulkan.hpp>
#include <chrono>
#include <cstdio>
#include <fstream>
#include <stdexcept>
#include <string>
#include <vector>

constexpr unsigned W=860, H=1864;
constexpr vk::Format format=vk::Format::eB8G8R8A8Unorm;
constexpr auto color=vk::ImageAspectFlagBits::eColor;

int main() try {
    using namespace vk;
    ApplicationInfo app{"VIOS offscreen",1,nullptr,0,VK_API_VERSION_1_3};
    auto instance=createInstanceUnique(InstanceCreateInfo({},&app));
    auto gpu=instance->enumeratePhysicalDevices().at(0);
    auto properties=gpu.getProperties();
    if (properties.deviceType!=PhysicalDeviceType::eCpu ||
        std::string(properties.deviceName.data()).find("llvmpipe")==std::string::npos)
        throw std::runtime_error("Expected Mesa software renderer");
    const float priority=1;
    DeviceQueueCreateInfo qi({},0,1,&priority);
    PhysicalDeviceDynamicRenderingFeatures dyn(true);
    DeviceCreateInfo di({},qi);
    di.pNext=&dyn;
    auto dev=gpu.createDeviceUnique(di);
    auto queue=dev->getQueue(0,0);
    auto allocate=[&](MemoryRequirements req,MemoryPropertyFlags flags){
        auto props=gpu.getMemoryProperties();
        for (unsigned i=0; i<props.memoryTypeCount; ++i)
            if ((req.memoryTypeBits&(1u<<i)) && (props.memoryTypes[i].propertyFlags&flags)==flags)
                return dev->allocateMemoryUnique({req.size,i});
        throw std::runtime_error("No suitable memory");
    };
    UniqueDeviceMemory backing, readback;
    auto image=dev->createImageUnique(ImageCreateInfo({},ImageType::e2D,format,{W,H,1},1,1,
        SampleCountFlagBits::e1,ImageTiling::eOptimal,
        ImageUsageFlagBits::eColorAttachment|ImageUsageFlagBits::eTransferSrc));
    backing=allocate(dev->getImageMemoryRequirements(*image),MemoryPropertyFlagBits::eDeviceLocal);
    dev->bindImageMemory(*image,*backing,0);
    ImageSubresourceRange range(color,0,1,0,1);
    auto view=dev->createImageViewUnique(ImageViewCreateInfo({},*image,ImageViewType::e2D,format,{},range));
    auto buffer=dev->createBufferUnique(BufferCreateInfo({},W*H*4,BufferUsageFlagBits::eTransferDst));
    readback=allocate(dev->getBufferMemoryRequirements(*buffer),
                      MemoryPropertyFlagBits::eHostVisible|MemoryPropertyFlagBits::eHostCoherent);
    dev->bindBufferMemory(*buffer,*readback,0);
    auto shader=[&](const char *file){
        std::ifstream f(file,std::ios::binary|std::ios::ate);
        if (!f || f.tellg()<=0 || f.tellg()%4) throw std::runtime_error("Invalid shader");
        std::vector<uint32_t> data(size_t(f.tellg())/4);
        if (!f.seekg(0).read(reinterpret_cast<char*>(data.data()),data.size()*4))
            throw std::runtime_error("Short shader");
        return dev->createShaderModuleUnique(ShaderModuleCreateInfo({},data.size()*4,data.data()));
    };
    auto vert=shader("layer.vert.spv"), frag=shader("layer.frag.spv");
    PipelineShaderStageCreateInfo stages[]={{ {},ShaderStageFlagBits::eVertex,*vert,"main" },
                                             { {},ShaderStageFlagBits::eFragment,*frag,"main" }};
    PipelineVertexInputStateCreateInfo vi;
    PipelineInputAssemblyStateCreateInfo ia({},PrimitiveTopology::eTriangleList);
    Rect2D rect({0,0},{W,H});
    Viewport vp(0,0,W,H,0,1);
    PipelineViewportStateCreateInfo vs({},vp,rect);
    PipelineRasterizationStateCreateInfo raster;
    raster.lineWidth=1;
    PipelineMultisampleStateCreateInfo ms;
    PipelineColorBlendAttachmentState blend(true,BlendFactor::eSrcAlpha,
        BlendFactor::eOneMinusSrcAlpha,BlendOp::eAdd,BlendFactor::eOne,
        BlendFactor::eOneMinusSrcAlpha,BlendOp::eAdd,ColorComponentFlags(15));
    PipelineColorBlendStateCreateInfo bs({},false,LogicOp::eCopy,blend);
    PushConstantRange pc(ShaderStageFlagBits::eFragment,0,8);
    auto layout=dev->createPipelineLayoutUnique(PipelineLayoutCreateInfo({}, {},pc));
    PipelineRenderingCreateInfo rendering(0,format);
    GraphicsPipelineCreateInfo pi({},stages,&vi,&ia,nullptr,&vs,&raster,&ms,nullptr,&bs,nullptr,*layout);
    pi.pNext=&rendering;
    auto pipeline=dev->createGraphicsPipelineUnique({},pi).value;
    auto pool=dev->createCommandPoolUnique({CommandPoolCreateFlagBits::eResetCommandBuffer,0});
    auto cb=dev->allocateCommandBuffersUnique({*pool,CommandBufferLevel::ePrimary,1});
    CommandBuffer cmd=*cb.front();
    auto submit=[&]{
        cmd.end();
        SubmitInfo info;
        info.setCommandBuffers(cmd);
        queue.submit(info);
        queue.waitIdle();
    };
    for (int frame=-8; frame<48; ++frame) {
        using Clock=std::chrono::steady_clock;
        auto start=Clock::now();
        cmd.reset();
        cmd.begin(CommandBufferBeginInfo{});
        ImageMemoryBarrier barrier({},AccessFlagBits::eColorAttachmentWrite,
            ImageLayout::eUndefined,ImageLayout::eColorAttachmentOptimal,
            VK_QUEUE_FAMILY_IGNORED,VK_QUEUE_FAMILY_IGNORED,*image,range);
        cmd.pipelineBarrier(PipelineStageFlagBits::eTopOfPipe,PipelineStageFlagBits::eColorAttachmentOutput,
                            {},{},{},barrier);
        RenderingAttachmentInfo att(*view,ImageLayout::eColorAttachmentOptimal);
        att.loadOp=AttachmentLoadOp::eDontCare;
        att.storeOp=AttachmentStoreOp::eStore;
        RenderingInfo draw({},rect,1,0,att);
        cmd.beginRendering(draw);
        cmd.bindPipeline(PipelineBindPoint::eGraphics,*pipeline);
        for (int layer=0;layer<3;layer++) {
            int args[2]={layer,(frame+8)*7};
            cmd.pushConstants(*layout,ShaderStageFlagBits::eFragment,0,8,args);
            cmd.draw(3,1,0,0);
        }
        cmd.endRendering();
        submit();
        if (frame>=0) std::printf("%.4f ",std::chrono::duration<double,std::milli>(Clock::now()-start).count());
    }
    // Read back just once, outside the timed region, and reject an empty result.
    cmd.reset();
    cmd.begin(CommandBufferBeginInfo{});
    ImageMemoryBarrier barrier(AccessFlagBits::eColorAttachmentWrite,AccessFlagBits::eTransferRead,
        ImageLayout::eColorAttachmentOptimal,ImageLayout::eTransferSrcOptimal,
        VK_QUEUE_FAMILY_IGNORED,VK_QUEUE_FAMILY_IGNORED,*image,range);
    cmd.pipelineBarrier(PipelineStageFlagBits::eColorAttachmentOutput,PipelineStageFlagBits::eTransfer,
                        {},{},{},barrier);
    BufferImageCopy copy(0,0,0,{color,0,0,1},{0,0,0},{W,H,1});
    cmd.copyImageToBuffer(*image,ImageLayout::eTransferSrcOptimal,*buffer,copy);
    MemoryBarrier host(AccessFlagBits::eTransferWrite,AccessFlagBits::eHostRead);
    cmd.pipelineBarrier(PipelineStageFlagBits::eTransfer,PipelineStageFlagBits::eHost,{},host,{},{});
    submit();
    auto pixels=static_cast<const uint32_t*>(dev->mapMemory(*readback,0,W*H*4));
    uint64_t hash=14695981039346656037ULL;
    unsigned changed=0;
    for (unsigned i=0; i<W*H; i++) {
        changed+=pixels[i]!=pixels[0];
        hash=(hash^pixels[i])*1099511628211ULL;
    }
    dev->unmapMemory(*readback);
    if (changed<W*H/8) throw std::runtime_error("No visible layers");
    std::printf("\n%016llx\n",static_cast<unsigned long long>(hash));
} catch (const std::exception &e) {
    std::fprintf(stderr,"%s\n",e.what());
    return 1;
}
