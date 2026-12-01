// Synchronous transfer-only Vulkan profile. No guest pointer, external XID,
// shader blob, or guest command stream is ever passed to a host driver.
#define VK_USE_PLATFORM_XLIB_KHR
#include "words.hpp"
#include <X11/Xutil.h>
#include <algorithm>
#include <array>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <memory>
#include <vector>
#include <vulkan/vulkan.h>
namespace {
struct Error {
  const char *op;
  VkResult code;
};
void ok(VkResult r, const char *op) {
  if (r != VK_SUCCESS)
    throw Error{op, r};
}
void require(bool b, const char *op) {
  if (!b)
    throw Error{op, VK_ERROR_FEATURE_NOT_PRESENT};
}
template <class T> T info(VkStructureType ty) {
  T v{};
  v.sType = ty;
  return v;
}
template <class T, class F> std::vector<T> list(F f) {
  uint32_t n = 0;
  ok(f(&n, nullptr), "enumeration/count");
  require(n && n <= 4096, "empty/excessive enumeration");
  std::vector<T> v(n);
  ok(f(&n, v.data()), "enumeration/data");
  v.resize(n);
  return v;
}
void message(char *dst, size_t n, const char *s, int rc) {
  if (dst && n)
    std::snprintf(dst, n, "%s (%d)", s, rc);
}
struct Device {
  Display *x{};
  VkInstance instance{};
  VkSurfaceKHR surface{};
  VkPhysicalDevice phys{};
  VkDevice dev{};
  VkQueue queue{};
  uint32_t family{};
  VkPhysicalDeviceProperties prop{};
  VkSwapchainKHR chain{};
  VkExtent2D extent{};
  VkFormat fmt{};
  VkColorSpaceKHR colors{};
  VkSurfaceCapabilitiesKHR caps{};
  std::vector<VkImage> images;
  VkCommandPool pool{};
  VkCommandBuffer cmd{};
  VkSemaphore ready{};
  std::vector<VkSemaphore> done;
  bool compute{};
  VkBuffer buf{};
  VkDeviceMemory host{};
  VkImage src{};
  VkDeviceMemory local{};
  uint32_t sw{}, sh{};
  bool coherent{};
  ~Device() {
    drop();
    if (surface)
      vkDestroySurfaceKHR(instance, surface, nullptr);
    if (instance)
      vkDestroyInstance(instance, nullptr);
    if (x)
      XCloseDisplay(x);
  }
  void freeupload() {
    if (src)
      vkDestroyImage(dev, src, nullptr);
    if (local)
      vkFreeMemory(dev, local, nullptr);
    if (buf)
      vkDestroyBuffer(dev, buf, nullptr);
    if (host)
      vkFreeMemory(dev, host, nullptr);
    src = {};
    local = {};
    buf = {};
    host = {};
    sw = sh = 0;
  }
  void drop() {
    if (!dev)
      return;
    vkDeviceWaitIdle(dev);
    freeupload();
    if (pool)
      vkDestroyCommandPool(dev, pool, nullptr);
    if (ready)
      vkDestroySemaphore(dev, ready, nullptr);
    for (auto sem : done)
      if (sem)
        vkDestroySemaphore(dev, sem, nullptr);
    if (chain)
      vkDestroySwapchainKHR(dev, chain, nullptr);
    vkDestroyDevice(dev, nullptr);
    dev = {};
    queue = {};
    pool = {};
    chain = {};
    ready = {};
    done.clear();
  }
  void open(Window win) {
    x = XOpenDisplay(nullptr);
    require(x, "no X display");
    const char *ext[] = {VK_KHR_SURFACE_EXTENSION_NAME,
                         VK_KHR_XLIB_SURFACE_EXTENSION_NAME};
    auto ic =
        info<VkInstanceCreateInfo>(VK_STRUCTURE_TYPE_INSTANCE_CREATE_INFO);
    ic.enabledExtensionCount = 2;
    ic.ppEnabledExtensionNames = ext;
    ok(vkCreateInstance(&ic, nullptr, &instance), "vkCreateInstance");
    VisualID vis = XVisualIDFromVisual(DefaultVisual(x, DefaultScreen(x)));
    if (win) {
      XWindowAttributes a{};
      require(XGetWindowAttributes(x, win, &a) && a.map_state == IsViewable,
              "canvas not mapped");
      vis = XVisualIDFromVisual(a.visual);
      auto si = info<VkXlibSurfaceCreateInfoKHR>(
          VK_STRUCTURE_TYPE_XLIB_SURFACE_CREATE_INFO_KHR);
      si.dpy = x;
      si.window = win;
      ok(vkCreateXlibSurfaceKHR(instance, &si, nullptr, &surface),
         "vkCreateXlibSurfaceKHR");
    }
    auto ps = list<VkPhysicalDevice>([&](auto n, VkPhysicalDevice *v) {
      return vkEnumeratePhysicalDevices(instance, n, v);
    });
    auto rank = [](VkPhysicalDevice p) {
      VkPhysicalDeviceProperties a;
      vkGetPhysicalDeviceProperties(p, &a);
      switch (a.deviceType) {
      case VK_PHYSICAL_DEVICE_TYPE_DISCRETE_GPU:
        return 0;
      case VK_PHYSICAL_DEVICE_TYPE_INTEGRATED_GPU:
        return 1;
      case VK_PHYSICAL_DEVICE_TYPE_VIRTUAL_GPU:
        return 2;
      case VK_PHYSICAL_DEVICE_TYPE_CPU:
        return 4;
      default:
        return 3;
      }
    };
    std::stable_sort(ps.begin(), ps.end(),
                     [&](auto a, auto b) { return rank(a) < rank(b); });
    Error last{"no graphics/presentation device", VK_ERROR_FEATURE_NOT_PRESENT};
    for (auto p : ps) {
      phys = p;
      uint32_t n = 0;
      vkGetPhysicalDeviceQueueFamilyProperties(p, &n, nullptr);
      if (!n || n > 256)
        continue;
      std::vector<VkQueueFamilyProperties> qs(n);
      vkGetPhysicalDeviceQueueFamilyProperties(p, &n, qs.data());
      for (family = 0; family < n; ++family) {
        if (!qs[family].queueCount ||
            !(qs[family].queueFlags & VK_QUEUE_GRAPHICS_BIT) ||
            !vkGetPhysicalDeviceXlibPresentationSupportKHR(p, family, x, vis))
          continue;
        try {
          if (surface) {
            VkBool32 yes{};
            ok(vkGetPhysicalDeviceSurfaceSupportKHR(p, family, surface, &yes),
               "queue surface support");
            require(yes, "non-presenting queue");
            format();
          }
          float priority = 1;
          auto qi = info<VkDeviceQueueCreateInfo>(
              VK_STRUCTURE_TYPE_DEVICE_QUEUE_CREATE_INFO);
          qi.queueFamilyIndex = family;
          qi.queueCount = 1;
          qi.pQueuePriorities = &priority;
          const char *swap = VK_KHR_SWAPCHAIN_EXTENSION_NAME;
          auto di =
              info<VkDeviceCreateInfo>(VK_STRUCTURE_TYPE_DEVICE_CREATE_INFO);
          di.queueCreateInfoCount = 1;
          di.pQueueCreateInfos = &qi;
          di.enabledExtensionCount = 1;
          di.ppEnabledExtensionNames = &swap;
          ok(vkCreateDevice(p, &di, nullptr, &dev),
             "vkCreateDevice/swapchain extension");
          vkGetDeviceQueue(dev, family, 0, &queue);
          if (surface)
            swapchain();
          compute = qs[family].queueFlags & VK_QUEUE_COMPUTE_BIT;
          vkGetPhysicalDeviceProperties(p, &prop);
          return;
        } catch (Error e) {
          last = e;
          drop();
        }
      }
    }
    throw last;
  }
  void format() {
    ok(vkGetPhysicalDeviceSurfaceCapabilitiesKHR(phys, surface, &caps),
       "surface capabilities");
    require(caps.supportedUsageFlags & VK_IMAGE_USAGE_TRANSFER_DST_BIT,
            "no swapchain transfer dst");
    require(caps.supportedCompositeAlpha & VK_COMPOSITE_ALPHA_OPAQUE_BIT_KHR,
            "no opaque compositor");
    require(caps.currentTransform == VK_SURFACE_TRANSFORM_IDENTITY_BIT_KHR,
            "transformed surface");
    auto fs = list<VkSurfaceFormatKHR>([&](auto n, VkSurfaceFormatKHR *v) {
      return vkGetPhysicalDeviceSurfaceFormatsKHR(phys, surface, n, v);
    });
    for (auto wanted : {VK_FORMAT_B8G8R8A8_UNORM, VK_FORMAT_B8G8R8A8_SRGB})
      for (auto f : fs)
        if (f.format == wanted || f.format == VK_FORMAT_UNDEFINED) {
          VkFormatProperties pf{};
          vkGetPhysicalDeviceFormatProperties(phys, wanted, &pf);
          auto flags =
              VK_FORMAT_FEATURE_BLIT_SRC_BIT | VK_FORMAT_FEATURE_BLIT_DST_BIT;
          if ((pf.optimalTilingFeatures & flags) == uint32_t(flags)) {
            fmt = wanted;
            colors = f.colorSpace;
            return;
          }
        }
    throw Error{"no BGRA blit format", VK_ERROR_FORMAT_NOT_SUPPORTED};
  }
  void swapchain() {
    extent = caps.currentExtent;
    require(extent.width && extent.height && extent.width <= 4096 &&
                extent.height <= 4096,
            "unsupported X surface extent");
    auto ci = info<VkSwapchainCreateInfoKHR>(
        VK_STRUCTURE_TYPE_SWAPCHAIN_CREATE_INFO_KHR);
    ci.surface = surface;
    ci.minImageCount = caps.minImageCount + 1;
    if (caps.maxImageCount)
      ci.minImageCount = std::min(ci.minImageCount, caps.maxImageCount);
    ci.imageFormat = fmt;
    ci.imageColorSpace = colors;
    ci.imageExtent = extent;
    ci.imageArrayLayers = 1;
    ci.imageUsage = VK_IMAGE_USAGE_TRANSFER_DST_BIT;
    ci.imageSharingMode = VK_SHARING_MODE_EXCLUSIVE;
    ci.preTransform = caps.currentTransform;
    ci.compositeAlpha = VK_COMPOSITE_ALPHA_OPAQUE_BIT_KHR;
    ci.presentMode = VK_PRESENT_MODE_FIFO_KHR;
    ci.clipped = VK_TRUE;
    ok(vkCreateSwapchainKHR(dev, &ci, nullptr, &chain), "vkCreateSwapchainKHR");
    images = list<VkImage>([&](auto n, VkImage *v) {
      return vkGetSwapchainImagesKHR(dev, chain, n, v);
    });
    auto pi = info<VkCommandPoolCreateInfo>(
        VK_STRUCTURE_TYPE_COMMAND_POOL_CREATE_INFO);
    pi.flags = VK_COMMAND_POOL_CREATE_RESET_COMMAND_BUFFER_BIT;
    pi.queueFamilyIndex = family;
    ok(vkCreateCommandPool(dev, &pi, nullptr, &pool), "command pool");
    auto ai = info<VkCommandBufferAllocateInfo>(
        VK_STRUCTURE_TYPE_COMMAND_BUFFER_ALLOCATE_INFO);
    ai.commandPool = pool;
    ai.level = VK_COMMAND_BUFFER_LEVEL_PRIMARY;
    ai.commandBufferCount = 1;
    ok(vkAllocateCommandBuffers(dev, &ai, &cmd), "command buffer");
    auto si =
        info<VkSemaphoreCreateInfo>(VK_STRUCTURE_TYPE_SEMAPHORE_CREATE_INFO);
    ok(vkCreateSemaphore(dev, &si, nullptr, &ready), "acquire semaphore");
    done.resize(images.size());
    for (auto &sem : done)
      ok(vkCreateSemaphore(dev, &si, nullptr, &sem),
         "per-image present semaphore");
  }
  void memory(VkMemoryRequirements r, VkMemoryPropertyFlags must,
              VkMemoryPropertyFlags prefer, VkDeviceMemory *out) {
    VkPhysicalDeviceMemoryProperties m{};
    vkGetPhysicalDeviceMemoryProperties(phys, &m);
    uint32_t best = UINT32_MAX;
    for (uint32_t i = 0; i < m.memoryTypeCount; i++) {
      auto f = m.memoryTypes[i].propertyFlags;
      if ((r.memoryTypeBits & (1u << i)) && (f & must) == must) {
        best = i;
        if ((f & prefer) == prefer)
          break;
      }
    }
    require(best != UINT32_MAX, "no compatible memory type");
    auto ai =
        info<VkMemoryAllocateInfo>(VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO);
    ai.allocationSize = r.size;
    ai.memoryTypeIndex = best;
    ok(vkAllocateMemory(dev, &ai, nullptr, out), "vkAllocateMemory");
    if (out == &host)
      coherent = m.memoryTypes[best].propertyFlags &
                 VK_MEMORY_PROPERTY_HOST_COHERENT_BIT;
  }
  void upload(uint32_t w, uint32_t h) {
    if (sw == w && sh == h)
      return;
    freeupload();
    auto bi = info<VkBufferCreateInfo>(VK_STRUCTURE_TYPE_BUFFER_CREATE_INFO);
    bi.size = uint64_t(w) * h * 4;
    bi.usage = VK_BUFFER_USAGE_TRANSFER_SRC_BIT;
    ok(vkCreateBuffer(dev, &bi, nullptr, &buf), "staging buffer");
    VkMemoryRequirements r;
    vkGetBufferMemoryRequirements(dev, buf, &r);
    memory(r, VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT,
           VK_MEMORY_PROPERTY_HOST_COHERENT_BIT, &host);
    ok(vkBindBufferMemory(dev, buf, host, 0), "bind staging");
    auto ii = info<VkImageCreateInfo>(VK_STRUCTURE_TYPE_IMAGE_CREATE_INFO);
    ii.imageType = VK_IMAGE_TYPE_2D;
    ii.format = fmt;
    ii.extent = {w, h, 1};
    ii.mipLevels = 1;
    ii.arrayLayers = 1;
    ii.samples = VK_SAMPLE_COUNT_1_BIT;
    ii.tiling = VK_IMAGE_TILING_OPTIMAL;
    ii.usage =
        VK_IMAGE_USAGE_TRANSFER_SRC_BIT | VK_IMAGE_USAGE_TRANSFER_DST_BIT;
    ok(vkCreateImage(dev, &ii, nullptr, &src), "IOSurface upload image");
    vkGetImageMemoryRequirements(dev, src, &r);
    memory(r, 0, VK_MEMORY_PROPERTY_DEVICE_LOCAL_BIT, &local);
    ok(vkBindImageMemory(dev, src, local, 0), "bind image");
    sw = w;
    sh = h;
  }
  void barrier(VkImage im, VkImageLayout from, VkImageLayout to,
               VkAccessFlags a, VkAccessFlags b, VkPipelineStageFlags s,
               VkPipelineStageFlags d) {
    auto mb =
        info<VkImageMemoryBarrier>(VK_STRUCTURE_TYPE_IMAGE_MEMORY_BARRIER);
    mb.srcAccessMask = a;
    mb.dstAccessMask = b;
    mb.oldLayout = from;
    mb.newLayout = to;
    mb.srcQueueFamilyIndex = mb.dstQueueFamilyIndex = VK_QUEUE_FAMILY_IGNORED;
    mb.image = im;
    mb.subresourceRange = {VK_IMAGE_ASPECT_COLOR_BIT, 0, 1, 0, 1};
    vkCmdPipelineBarrier(cmd, s, d, 0, 0, nullptr, 0, nullptr, 1, &mb);
  }
  int draw(const unsigned char *raw, size_t len, uint32_t w, uint32_t h,
           size_t stride) {
    require(surface && raw && w && h && w <= 2048 && h <= 2048 &&
                stride >= 4 * w && stride <= 16384 && len >= stride * h,
            "invalid upload bounds");
    upload(w, h);
    void *dst{};
    ok(vkMapMemory(dev, host, 0, VK_WHOLE_SIZE, 0, &dst), "map staging");
    for (uint32_t y = 0; y < h; y++)
      std::memcpy(static_cast<unsigned char *>(dst) + size_t(y) * w * 4,
                  raw + stride * y, w * 4);
    VkResult flush = VK_SUCCESS;
    if (!coherent) {
      auto r = info<VkMappedMemoryRange>(VK_STRUCTURE_TYPE_MAPPED_MEMORY_RANGE);
      r.memory = host;
      r.size = VK_WHOLE_SIZE;
      flush = vkFlushMappedMemoryRanges(dev, 1, &r);
    }
    vkUnmapMemory(dev, host);
    ok(flush, "flush staging");
    uint32_t ix;
    auto ac = vkAcquireNextImageKHR(dev, chain, 2'000'000'000ULL, ready,
                                    VK_NULL_HANDLE, &ix);
    if (ac != VK_SUBOPTIMAL_KHR)
      ok(ac, "vkAcquireNextImageKHR");
    require(ix < images.size(), "invalid swap image index");
    auto out = images[ix];
    ok(vkResetCommandBuffer(cmd, 0), "reset command buffer");
    auto start = info<VkCommandBufferBeginInfo>(
        VK_STRUCTURE_TYPE_COMMAND_BUFFER_BEGIN_INFO);
    start.flags = VK_COMMAND_BUFFER_USAGE_ONE_TIME_SUBMIT_BIT;
    ok(vkBeginCommandBuffer(cmd, &start), "vkBeginCommandBuffer");
    constexpr VkPipelineStageFlags T = VK_PIPELINE_STAGE_TRANSFER_BIT;
    constexpr auto W = VK_ACCESS_TRANSFER_WRITE_BIT;
    constexpr auto R = VK_ACCESS_TRANSFER_READ_BIT;
    constexpr auto dest = VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL,
                   source = VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL,
                   undef = VK_IMAGE_LAYOUT_UNDEFINED;
    barrier(src, undef, dest, 0, W, VK_PIPELINE_STAGE_TOP_OF_PIPE_BIT, T);
    VkImageSubresourceLayers layer{VK_IMAGE_ASPECT_COLOR_BIT, 0, 0, 1};
    VkBufferImageCopy cp{};
    cp.imageSubresource = layer;
    cp.imageExtent = {w, h, 1};
    vkCmdCopyBufferToImage(cmd, buf, src, dest, 1, &cp);
    barrier(src, dest, source, W, R, T, T);
    // The first layout transition must be chained to the acquire semaphore's
    // transfer-stage wait, not merely to TOP_OF_PIPE. The prior presentation
    // engine read is external to our command buffer.
    barrier(out, undef, dest, 0, W, T, T);
    VkImageBlit blit{};
    blit.srcSubresource = blit.dstSubresource = layer;
    blit.srcOffsets[1] = {int32_t(w), int32_t(h), 1};
    blit.dstOffsets[1] = {int32_t(extent.width), int32_t(extent.height), 1};
    vkCmdBlitImage(cmd, src, source, out, dest, 1, &blit, VK_FILTER_NEAREST);
    barrier(out, dest, VK_IMAGE_LAYOUT_PRESENT_SRC_KHR, W, 0, T,
            VK_PIPELINE_STAGE_BOTTOM_OF_PIPE_BIT);
    ok(vkEndCommandBuffer(cmd), "vkEndCommandBuffer");
    auto sub = info<VkSubmitInfo>(VK_STRUCTURE_TYPE_SUBMIT_INFO);
    sub.waitSemaphoreCount = 1;
    sub.pWaitSemaphores = &ready;
    sub.pWaitDstStageMask = &T;
    sub.commandBufferCount = 1;
    sub.pCommandBuffers = &cmd;
    sub.signalSemaphoreCount = 1;
    sub.pSignalSemaphores = &done[ix];
    ok(vkQueueSubmit(queue, 1, &sub, VK_NULL_HANDLE), "vkQueueSubmit");
    auto pres = info<VkPresentInfoKHR>(VK_STRUCTURE_TYPE_PRESENT_INFO_KHR);
    pres.waitSemaphoreCount = 1;
    pres.pWaitSemaphores = &done[ix];
    pres.swapchainCount = 1;
    pres.pSwapchains = &chain;
    pres.pImageIndices = &ix;
    auto pr = vkQueuePresentKHR(queue, &pres);
    if (pr != VK_SUBOPTIMAL_KHR)
      ok(pr, "vkQueuePresentKHR");
    ok(vkQueueWaitIdle(queue), "vkQueueWaitIdle");
    return (pr == VK_SUBOPTIMAL_KHR || ac == VK_SUBOPTIMAL_KHR) ? 2 : 1;
  }
};
} // namespace
extern "C" void *yx_vk_open(unsigned long win, char *msg, size_t n) noexcept {
  try {
    auto d = std::make_unique<Device>();
    d->open(win);
    if (msg && n)
      std::snprintf(msg, n,
                    "%s | type=%u queue=%u image_count=%zu extent=%ux%u",
                    d->prop.deviceName, unsigned(d->prop.deviceType), d->family,
                    d->images.size(), d->extent.width, d->extent.height);
    return d.release();
  } catch (Error e) {
    message(msg, n, e.op, e.code);
  } catch (...) {
    message(msg, n, "host allocation", -1);
  }
  return nullptr;
}
extern "C" int yx_vk_present(Device *d, const unsigned char *raw, size_t len,
                             uint32_t w, uint32_t h, size_t stride, char *msg,
                             size_t n) noexcept {
  try {
    require(d, "no WSI device");
    return d->draw(raw, len, w, h, stride);
  } catch (Error e) {
    message(msg, n, e.op, e.code);
    return e.code == VK_ERROR_OUT_OF_DATE_KHR ? -2 : 0;
  } catch (...) {
    message(msg, n, "host upload allocation", -1);
    return 0;
  }
}
extern "C" void yx_vk_close(Device *d) noexcept { delete d; }

extern "C" int yx_vk_words(Device *d, const void *src, void *dst, uint32_t n,
                           uint32_t add, char *err, size_t cap) noexcept {
  if (!d || !d->compute) {
    message(err, cap, "no compute queue", VK_ERROR_FEATURE_NOT_PRESENT);
    return 0;
  }
  return yx_run_words(d->phys, d->dev, d->queue, d->family, src, dst, n, add,
                      err, cap);
}
