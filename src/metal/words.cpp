// A closed compute profile: one invocation per UInt32, two storage buffers,
// one UInt32 push constant, trusted embedded SPIR-V, synchronous completion.
#include "words.hpp"
#include <array>
#include <cstdio>
#include <cstring>
namespace {
struct Error {
  const char *what;
  VkResult r;
};
void check(VkResult r, const char *op) {
  if (r != VK_SUCCESS)
    throw Error{op, r};
}
template <class T> T init(VkStructureType s) {
  T v{};
  v.sType = s;
  return v;
}
constexpr uint32_t shader[] = {
#include "shaders/add.inc"
};
struct Run {
  VkPhysicalDevice pd;
  VkDevice d;
  VkQueue q;
  uint32_t family;
  Run(VkPhysicalDevice phys, VkDevice dev, VkQueue queue, uint32_t f)
      : pd(phys), d(dev), q(queue), family(f) {}
  VkBuffer buf[2]{};
  VkDeviceMemory mem[2]{};
  bool coherent[2]{};
  VkDescriptorSetLayout dsl{};
  VkPipelineLayout layout{};
  VkShaderModule module{};
  VkPipeline pipeline{};
  VkDescriptorPool descriptors{};
  VkCommandPool commands{};
  bool pending{};
  ~Run() {
    if (pending)
      vkQueueWaitIdle(q);
    if (commands)
      vkDestroyCommandPool(d, commands, nullptr);
    if (descriptors)
      vkDestroyDescriptorPool(d, descriptors, nullptr);
    if (pipeline)
      vkDestroyPipeline(d, pipeline, nullptr);
    if (module)
      vkDestroyShaderModule(d, module, nullptr);
    if (layout)
      vkDestroyPipelineLayout(d, layout, nullptr);
    if (dsl)
      vkDestroyDescriptorSetLayout(d, dsl, nullptr);
    for (int i : {0, 1}) {
      if (buf[i])
        vkDestroyBuffer(d, buf[i], nullptr);
      if (mem[i])
        vkFreeMemory(d, mem[i], nullptr);
    }
  }
  void buffer(int i, VkDeviceSize size) {
    auto b = init<VkBufferCreateInfo>(VK_STRUCTURE_TYPE_BUFFER_CREATE_INFO);
    b.size = size;
    b.usage = VK_BUFFER_USAGE_STORAGE_BUFFER_BIT;
    check(vkCreateBuffer(d, &b, nullptr, &buf[i]), "compute buffer");
    VkMemoryRequirements r{};
    vkGetBufferMemoryRequirements(d, buf[i], &r);
    VkPhysicalDeviceMemoryProperties props{};
    vkGetPhysicalDeviceMemoryProperties(pd, &props);
    uint32_t ix = UINT32_MAX;
    for (uint32_t j = 0; j < props.memoryTypeCount; j++) {
      auto f = props.memoryTypes[j].propertyFlags;
      if ((r.memoryTypeBits & (1u << j)) &&
          (f & VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT)) {
        ix = j;
        coherent[i] = f & VK_MEMORY_PROPERTY_HOST_COHERENT_BIT;
        if (coherent[i])
          break;
      }
    }
    if (ix == UINT32_MAX)
      throw Error{"no visible compute memory", VK_ERROR_FEATURE_NOT_PRESENT};
    auto ai =
        init<VkMemoryAllocateInfo>(VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO);
    ai.allocationSize = r.size;
    ai.memoryTypeIndex = ix;
    check(vkAllocateMemory(d, &ai, nullptr, &mem[i]), "compute memory");
    check(vkBindBufferMemory(d, buf[i], mem[i], 0), "bind compute memory");
  }
  void transfer(int i, void *host, size_t n, bool in) {
    void *map{};
    check(vkMapMemory(d, mem[i], 0, VK_WHOLE_SIZE, 0, &map), "map compute");
    auto range =
        init<VkMappedMemoryRange>(VK_STRUCTURE_TYPE_MAPPED_MEMORY_RANGE);
    range.memory = mem[i];
    range.size = VK_WHOLE_SIZE;
    VkResult r = VK_SUCCESS;
    if (in) {
      memcpy(map, host, n);
      if (!coherent[i])
        r = vkFlushMappedMemoryRanges(d, 1, &range);
    } else {
      if (!coherent[i])
        r = vkInvalidateMappedMemoryRanges(d, 1, &range);
      if (r == VK_SUCCESS)
        memcpy(host, map, n);
    }
    vkUnmapMemory(d, mem[i]);
    check(r, "visibility of compute buffer");
  }
  void execute(const void *src, void *dst, uint32_t n, uint32_t add) {
    VkPhysicalDeviceProperties props{};
    vkGetPhysicalDeviceProperties(pd, &props);
    if (!src || !dst || !n || n > 65535 ||
        n > props.limits.maxComputeWorkGroupCount[0])
      throw Error{"compute bounds", VK_ERROR_FEATURE_NOT_PRESENT};
    const auto bytes = size_t(n) * 4;
    buffer(0, bytes);
    buffer(1, bytes);
    transfer(0, const_cast<void *>(src), bytes, true);
    VkDescriptorSetLayoutBinding binds[2]{};
    for (uint32_t i : {0u, 1u})
      binds[i] = {i, VK_DESCRIPTOR_TYPE_STORAGE_BUFFER, 1,
                  VK_SHADER_STAGE_COMPUTE_BIT, nullptr};
    auto li = init<VkDescriptorSetLayoutCreateInfo>(
        VK_STRUCTURE_TYPE_DESCRIPTOR_SET_LAYOUT_CREATE_INFO);
    li.bindingCount = 2;
    li.pBindings = binds;
    check(vkCreateDescriptorSetLayout(d, &li, nullptr, &dsl),
          "compute set layout");
    auto lay = init<VkPipelineLayoutCreateInfo>(
        VK_STRUCTURE_TYPE_PIPELINE_LAYOUT_CREATE_INFO);
    lay.setLayoutCount = 1;
    lay.pSetLayouts = &dsl;
    VkPushConstantRange range{VK_SHADER_STAGE_COMPUTE_BIT, 0, 4};
    lay.pushConstantRangeCount = 1;
    lay.pPushConstantRanges = &range;
    check(vkCreatePipelineLayout(d, &lay, nullptr, &layout), "compute layout");
    auto sm = init<VkShaderModuleCreateInfo>(
        VK_STRUCTURE_TYPE_SHADER_MODULE_CREATE_INFO);
    sm.codeSize = sizeof shader;
    sm.pCode = shader;
    check(vkCreateShaderModule(d, &sm, nullptr, &module),
          "fixed shader module");
    auto pipe = init<VkComputePipelineCreateInfo>(
        VK_STRUCTURE_TYPE_COMPUTE_PIPELINE_CREATE_INFO);
    pipe.layout = layout;
    pipe.stage = init<VkPipelineShaderStageCreateInfo>(
        VK_STRUCTURE_TYPE_PIPELINE_SHADER_STAGE_CREATE_INFO);
    pipe.stage.stage = VK_SHADER_STAGE_COMPUTE_BIT;
    pipe.stage.module = module;
    pipe.stage.pName = "main";
    check(vkCreateComputePipelines(d, VK_NULL_HANDLE, 1, &pipe, nullptr,
                                   &pipeline),
          "compute pipeline");
    VkDescriptorPoolSize ps{VK_DESCRIPTOR_TYPE_STORAGE_BUFFER, 2};
    auto pi = init<VkDescriptorPoolCreateInfo>(
        VK_STRUCTURE_TYPE_DESCRIPTOR_POOL_CREATE_INFO);
    pi.maxSets = 1;
    pi.poolSizeCount = 1;
    pi.pPoolSizes = &ps;
    check(vkCreateDescriptorPool(d, &pi, nullptr, &descriptors),
          "compute descriptor pool");
    auto ai = init<VkDescriptorSetAllocateInfo>(
        VK_STRUCTURE_TYPE_DESCRIPTOR_SET_ALLOCATE_INFO);
    ai.descriptorPool = descriptors;
    ai.descriptorSetCount = 1;
    ai.pSetLayouts = &dsl;
    VkDescriptorSet set{};
    check(vkAllocateDescriptorSets(d, &ai, &set), "compute descriptor set");
    VkDescriptorBufferInfo bis[2]{};
    VkWriteDescriptorSet ws[2]{};
    for (uint32_t i : {0u, 1u}) {
      bis[i] = {buf[i], 0, bytes};
      ws[i] =
          init<VkWriteDescriptorSet>(VK_STRUCTURE_TYPE_WRITE_DESCRIPTOR_SET);
      ws[i].dstSet = set;
      ws[i].dstBinding = i;
      ws[i].descriptorCount = 1;
      ws[i].descriptorType = VK_DESCRIPTOR_TYPE_STORAGE_BUFFER;
      ws[i].pBufferInfo = &bis[i];
    }
    vkUpdateDescriptorSets(d, 2, ws, 0, nullptr);
    auto pool = init<VkCommandPoolCreateInfo>(
        VK_STRUCTURE_TYPE_COMMAND_POOL_CREATE_INFO);
    pool.queueFamilyIndex = family;
    check(vkCreateCommandPool(d, &pool, nullptr, &commands),
          "compute command pool");
    auto ci = init<VkCommandBufferAllocateInfo>(
        VK_STRUCTURE_TYPE_COMMAND_BUFFER_ALLOCATE_INFO);
    ci.commandPool = commands;
    ci.commandBufferCount = 1;
    ci.level = VK_COMMAND_BUFFER_LEVEL_PRIMARY;
    VkCommandBuffer cb{};
    check(vkAllocateCommandBuffers(d, &ci, &cb), "compute command buffer");
    auto begin = init<VkCommandBufferBeginInfo>(
        VK_STRUCTURE_TYPE_COMMAND_BUFFER_BEGIN_INFO);
    begin.flags = VK_COMMAND_BUFFER_USAGE_ONE_TIME_SUBMIT_BIT;
    check(vkBeginCommandBuffer(cb, &begin), "begin compute");
    vkCmdBindPipeline(cb, VK_PIPELINE_BIND_POINT_COMPUTE, pipeline);
    vkCmdBindDescriptorSets(cb, VK_PIPELINE_BIND_POINT_COMPUTE, layout, 0, 1,
                            &set, 0, nullptr);
    vkCmdPushConstants(cb, layout, VK_SHADER_STAGE_COMPUTE_BIT, 0, 4, &add);
    vkCmdDispatch(cb, n, 1, 1);
    auto barrier = init<VkMemoryBarrier>(VK_STRUCTURE_TYPE_MEMORY_BARRIER);
    barrier.srcAccessMask = VK_ACCESS_SHADER_WRITE_BIT;
    barrier.dstAccessMask = VK_ACCESS_HOST_READ_BIT;
    vkCmdPipelineBarrier(cb, VK_PIPELINE_STAGE_COMPUTE_SHADER_BIT,
                         VK_PIPELINE_STAGE_HOST_BIT, 0, 1, &barrier, 0, nullptr,
                         0, nullptr);
    check(vkEndCommandBuffer(cb), "end compute");
    auto sub = init<VkSubmitInfo>(VK_STRUCTURE_TYPE_SUBMIT_INFO);
    sub.commandBufferCount = 1;
    sub.pCommandBuffers = &cb;
    check(vkQueueSubmit(q, 1, &sub, VK_NULL_HANDLE), "submit compute");
    pending = true;
    check(vkQueueWaitIdle(q), "wait compute");
    pending = false;
    transfer(1, dst, bytes, false);
  }
};
} // namespace
int yx_run_words(VkPhysicalDevice pd, VkDevice d, VkQueue q, uint32_t fam,
                 const void *src, void *dst, uint32_t n, uint32_t add,
                 char *err, size_t cap) noexcept {
  try {
    Run r(pd, d, q, fam);
    r.execute(src, dst, n, add);
    return 1;
  } catch (Error e) {
    if (err && cap)
      std::snprintf(err, cap, "%s (%d)", e.what, int(e.r));
    return 0;
  } catch (...) {
    return 0;
  }
}
