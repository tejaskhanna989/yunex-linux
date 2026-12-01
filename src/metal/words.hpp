#pragma once
#include <cstddef>
#include <vulkan/vulkan.h>
int yx_run_words(VkPhysicalDevice, VkDevice, VkQueue, uint32_t, const void *,
                 void *, uint32_t, uint32_t, char *, size_t) noexcept;
