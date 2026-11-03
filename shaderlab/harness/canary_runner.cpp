// BK-001: two exact FP32 ADD recurrences with an independent integer oracle.
#include <array>
#include <cmath>
#include <cstdint>
#include <cstdlib>
#include <cstdio>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <limits>
#include <memory>
#include <sstream>
#include <stdexcept>
#include <string>
#include <vector>
#include "volk.h"

namespace {
using Vec = std::array<float, 4>;
struct Push { uint32_t count, iterations; };
constexpr uint64_t FENCE_NS = 5000000000ull;

void require(bool ok, const std::string &message) {
    if (!ok) throw std::runtime_error(message);
}
void checked(VkResult result, const char *name) {
    require(result == VK_SUCCESS, std::string(name) + " returned " + std::to_string(result));
}
#define VK_CHECK(call) checked((call), #call)

std::string quote(const std::string &text) {
    std::ostringstream s;
    s << '"';
    for (unsigned char ch : text) {
        if (ch == '"' || ch == '\\') s << '\\' << ch;
        else if (ch < 32) s << "\\u" << std::hex << std::setw(4) << std::setfill('0') << unsigned(ch);
        else s << ch;
    }
    return s.str() + '"';
}
void save(const std::string &path, const void *data, size_t size) {
    auto closer = [](FILE* f) { fclose(f); };
    std::unique_ptr<FILE, decltype(closer)> file(fopen(path.c_str(), "wx"), closer);
    require(bool(file), "cannot create fresh artifact: " + path);
    require(fwrite(data, 1, size, file.get()) == size && fflush(file.get()) == 0,
            "artifact write failed: " + path);
}
uint32_t number(const std::string &s, uint32_t minimum, uint32_t maximum) {
    require(!s.empty() && s.find_first_not_of("0123456789") == std::string::npos,
            "invalid unsigned integer: " + s);
    auto n = std::stoull(s);
    require(n >= minimum && n <= maximum, "argument outside permitted range: " + s);
    return uint32_t(n);
}
Vec input(uint32_t i) {
    return {float(1 + i % 251), float(3 + (17 * i) % 251),
            float(1 + i % 3), float(1 + (7 * i) % 5)};
}
Vec expected(uint32_t i, uint32_t n) {
    // Closed-form integer evaluation is independent of the shader's FP32 loop.
    return {float(1 + i % 251 + n * (1 + i % 3)),
            float(3 + (17 * i) % 251 + n * (1 + (7 * i) % 5)),
            float(1 + i % 3), float(1 + (7 * i) % 5)};
}
bool equal(const Vec &a, const Vec &b) {
    for (size_t k = 0; k < 4; k++)
        if (!std::isfinite(a[k]) || !std::isfinite(b[k]) ||
            std::memcmp(&a[k], &b[k], sizeof(float))) return false;
    return true;
}
void self_test() {
    require(equal(expected(0, 7), Vec{8, 10, 1, 1}), "oracle i=0");
    require(equal(expected(1, 7), Vec{16, 41, 2, 3}), "oracle i=1");
    Vec good = expected(64, 7), bad = good;
    bad[3] += 1;
    require(!equal(good, bad), "last-component corruption escaped");
    bad = good; bad[0] = std::numeric_limits<float>::quiet_NaN();
    require(!equal(bad, good), "NaN escaped");
    bad[0] = std::numeric_limits<float>::infinity();
    require(!equal(bad, good), "infinity escaped");
    require(!equal(input(64), expected(64, 7)), "zero-work output escaped");
    for (uint32_t i : {0u, 1u, 64u, 65535u}) {
        Vec v = input(i);
        for (uint32_t n = 0; n < 1048576; n++) { v[0] += v[2]; v[1] += v[3]; }
        require(equal(v, expected(i, 1048576)), "exact-range bound failed");
    }
    std::puts("canary self-test: exact oracle, corruption, nonfinite, zero work and range PASS");
}
std::vector<uint32_t> read_spv(const std::string &path) {
    std::ifstream f(path, std::ios::binary | std::ios::ate);
    require(bool(f), "cannot open SPIR-V: " + path);
    const auto bytes = f.tellg();
    require(bytes >= 20 && bytes <= 16 * 1024 * 1024 && bytes % 4 == 0, "invalid SPIR-V byte size");
    std::vector<uint32_t> words(size_t(bytes) / 4);
    f.seekg(0); f.read(reinterpret_cast<char *>(words.data()), bytes);
    require(bool(f) && words[0] == 0x07230203, "invalid SPIR-V content");
    return words;
}

struct Vulkan {
    VkInstance instance = VK_NULL_HANDLE;
    VkDevice device = VK_NULL_HANDLE;
    VkShaderModule shader = VK_NULL_HANDLE;
    VkDescriptorSetLayout layout = VK_NULL_HANDLE;
    VkPipelineLayout pipeline_layout = VK_NULL_HANDLE;
    VkPipeline pipeline = VK_NULL_HANDLE;
    VkDescriptorPool descriptors = VK_NULL_HANDLE;
    VkCommandPool commands = VK_NULL_HANDLE;
    VkQueryPool queries = VK_NULL_HANDLE;
    VkFence fence = VK_NULL_HANDLE;
    std::array<VkBuffer, 2> buffers{};
    std::array<VkDeviceMemory, 2> memory{};
    std::array<void *, 2> mapped{};
    ~Vulkan() {
        if (device) {
            if (fence) vkDestroyFence(device, fence, nullptr);
            if (queries) vkDestroyQueryPool(device, queries, nullptr);
            if (commands) vkDestroyCommandPool(device, commands, nullptr);
            if (descriptors) vkDestroyDescriptorPool(device, descriptors, nullptr);
            for (size_t i = 0; i < 2; i++) {
                if (mapped[i]) vkUnmapMemory(device, memory[i]);
                if (buffers[i]) vkDestroyBuffer(device, buffers[i], nullptr);
                if (memory[i]) vkFreeMemory(device, memory[i], nullptr);
            }
            if (pipeline) vkDestroyPipeline(device, pipeline, nullptr);
            if (pipeline_layout) vkDestroyPipelineLayout(device, pipeline_layout, nullptr);
            if (layout) vkDestroyDescriptorSetLayout(device, layout, nullptr);
            if (shader) vkDestroyShaderModule(device, shader, nullptr);
            vkDestroyDevice(device, nullptr);
        }
        if (instance) vkDestroyInstance(instance, nullptr);
    }
};

std::string inspect_pipeline(Vulkan &v, const std::string &prefix, uint32_t &wave) {
    VkPipelineInfoKHR info{VK_STRUCTURE_TYPE_PIPELINE_INFO_KHR}; info.pipeline = v.pipeline;
    uint32_t count = 0;
    VK_CHECK(vkGetPipelineExecutablePropertiesKHR(v.device, &info, &count, nullptr));
    require(count == 1, "ADD canary requires one reported compute executable");
    VkPipelineExecutablePropertiesKHR prop{VK_STRUCTURE_TYPE_PIPELINE_EXECUTABLE_PROPERTIES_KHR};
    VK_CHECK(vkGetPipelineExecutablePropertiesKHR(v.device, &info, &count, &prop));
    wave = prop.subgroupSize;
    require(wave == 32 || wave == 64, "unsupported pipeline subgroup size");
    VkPipelineExecutableInfoKHR exe{VK_STRUCTURE_TYPE_PIPELINE_EXECUTABLE_INFO_KHR};
    exe.pipeline = v.pipeline; exe.executableIndex = 0;
    VK_CHECK(vkGetPipelineExecutableStatisticsKHR(v.device, &exe, &count, nullptr));
    std::vector<VkPipelineExecutableStatisticKHR> stats(count, {VK_STRUCTURE_TYPE_PIPELINE_EXECUTABLE_STATISTIC_KHR});
    VK_CHECK(vkGetPipelineExecutableStatisticsKHR(v.device, &exe, &count, stats.data()));
    std::ostringstream out;
    out << "\"executable_name\":" << quote(prop.name) << ",\"statistics\":{";
    for (uint32_t i = 0; i < count; i++) {
        if (i) out << ',';
        out << quote(stats[i].name) << ':';
        switch (stats[i].format) {
        case VK_PIPELINE_EXECUTABLE_STATISTIC_FORMAT_BOOL32_KHR: out << (stats[i].value.b32 ? "true" : "false"); break;
        case VK_PIPELINE_EXECUTABLE_STATISTIC_FORMAT_INT64_KHR: out << stats[i].value.i64; break;
        case VK_PIPELINE_EXECUTABLE_STATISTIC_FORMAT_UINT64_KHR: out << stats[i].value.u64; break;
        case VK_PIPELINE_EXECUTABLE_STATISTIC_FORMAT_FLOAT64_KHR:
            require(std::isfinite(stats[i].value.f64), "nonfinite executable statistic"); out << stats[i].value.f64; break;
        default: throw std::runtime_error("unknown statistic format");
        }
    }
    out << "},\"representations\":[";
    VK_CHECK(vkGetPipelineExecutableInternalRepresentationsKHR(v.device, &exe, &count, nullptr));
    require(count > 0, "no executable representations");
    std::vector<VkPipelineExecutableInternalRepresentationKHR> ir(count, {VK_STRUCTURE_TYPE_PIPELINE_EXECUTABLE_INTERNAL_REPRESENTATION_KHR});
    VK_CHECK(vkGetPipelineExecutableInternalRepresentationsKHR(v.device, &exe, &count, ir.data()));
    std::vector<std::vector<char>> data(count);
    for (uint32_t i = 0; i < count; i++) {
        require(ir[i].dataSize > 0 && ir[i].dataSize <= 16 * 1024 * 1024, "invalid representation size");
        data[i].resize(ir[i].dataSize); ir[i].pData = data[i].data();
    }
    VK_CHECK(vkGetPipelineExecutableInternalRepresentationsKHR(v.device, &exe, &count, ir.data()));
    for (uint32_t i = 0; i < count; i++) {
        require(ir[i].dataSize <= data[i].size(), "representation grew while reading");
        std::string file = prefix + ".ir" + std::to_string(i) + (ir[i].isText ? ".txt" : ".bin");
        save(file, data[i].data(), ir[i].dataSize);
        if (i) out << ',';
        out << "{\"name\":" << quote(ir[i].name) << ",\"file\":" << quote(file) << '}';
    }
    return out.str() + ']';
}

int run(int argc, char **argv) {
    if (argc == 2 && std::string(argv[1]) == "--self-test") { self_test(); return 0; }
    std::string spv_path, output, mode = "validate", control = "normal";
    uint32_t count = 4096, iterations = 100, warmup = 1, repetitions = 2;
    for (int i = 1; i < argc; i++) {
        std::string key = argv[i];
        if (key == "--help") { std::puts("tcc-canary --spv FILE --out FILE --mode compile|validate|time --control normal|zero-work|partial-write|corrupt-output --count N --iterations N --warmup N --repetitions N; --self-test is CPU only"); return 0; }
        require(i + 1 < argc, "missing value for " + key);
        std::string value = argv[++i];
        if (key == "--spv") spv_path = value;
        else if (key == "--out") output = value;
        else if (key == "--mode") mode = value;
        else if (key == "--control") control = value;
        else if (key == "--count") count = number(value, 1, 65536);
        else if (key == "--iterations") iterations = number(value, 1, 1048576);
        else if (key == "--warmup") warmup = number(value, 0, 100);
        else if (key == "--repetitions") repetitions = number(value, 1, 100);
        else throw std::runtime_error("unknown option " + key);
    }
    require(!output.empty() && !spv_path.empty(), "--out and --spv are required");
    require(mode == "compile" || mode == "validate" || mode == "time", "unknown mode");
    require(control == "normal" || control == "zero-work" || control == "partial-write" || control == "corrupt-output", "unknown control");
    require(control == "normal" || mode == "validate", "negative controls require validate mode");
    require(uint64_t(count) * iterations <= 268435456, "work budget exceeds bound");
    require(!std::filesystem::exists(output), "refusing existing output");
    const auto spv = read_spv(spv_path);
    VK_CHECK(volkInitialize());
    Vulkan v;
    VkApplicationInfo app{VK_STRUCTURE_TYPE_APPLICATION_INFO}; app.pApplicationName = "tcc-canary-bk001-add"; app.apiVersion = VK_API_VERSION_1_3;
    VkInstanceCreateInfo ici{VK_STRUCTURE_TYPE_INSTANCE_CREATE_INFO}; ici.pApplicationInfo = &app;
    VK_CHECK(vkCreateInstance(&ici, nullptr, &v.instance)); volkLoadInstance(v.instance);
    uint32_t n = 0; VK_CHECK(vkEnumeratePhysicalDevices(v.instance, &n, nullptr));
    std::vector<VkPhysicalDevice> devices(n); VK_CHECK(vkEnumeratePhysicalDevices(v.instance, &n, devices.data()));
    VkPhysicalDevice gpu = VK_NULL_HANDLE;
    for (auto candidate : devices) {
        VkPhysicalDeviceProperties p; vkGetPhysicalDeviceProperties(candidate, &p);
        if (p.vendorID == 0x1002 && p.deviceID == 0x747e) {
            require(!gpu, "ambiguous target device"); gpu = candidate;
        }
    }
    require(gpu, "gfx1101 RX 7800 XT (1002:747e) not found");
    VkPhysicalDeviceDriverProperties driver{VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_DRIVER_PROPERTIES};
    VkPhysicalDeviceProperties2 props{VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_PROPERTIES_2}; props.pNext = &driver;
    vkGetPhysicalDeviceProperties2(gpu, &props);
    require(driver.driverID == VK_DRIVER_ID_MESA_RADV, "qualification requires RADV");
    uint32_t qn = 0; vkGetPhysicalDeviceQueueFamilyProperties(gpu, &qn, nullptr);
    std::vector<VkQueueFamilyProperties> queues(qn); vkGetPhysicalDeviceQueueFamilyProperties(gpu, &qn, queues.data());
    uint32_t qi = qn;
    for (uint32_t i = 0; i < qn; i++) if (queues[i].queueCount && (queues[i].queueFlags & VK_QUEUE_COMPUTE_BIT)) { qi = i; break; }
    require(qi < qn, "compute queue missing");
    auto bits = queues[qi].timestampValidBits; auto period = props.properties.limits.timestampPeriod;
    if (mode == "time") require(bits > 0 && bits <= 64 && std::isfinite(period) && period > 0 &&
        std::ldexp(double(period), bits) > double(FENCE_NS), "timestamp support/range insufficient");
    require((count + 63) / 64 <= props.properties.limits.maxComputeWorkGroupCount[0] &&
        props.properties.limits.maxComputeWorkGroupInvocations >= 64 && props.properties.limits.maxComputeWorkGroupSize[0] >= 64, "workgroup exceeds device limits");
    uint32_t extn = 0; VK_CHECK(vkEnumerateDeviceExtensionProperties(gpu, nullptr, &extn, nullptr));
    std::vector<VkExtensionProperties> exts(extn); VK_CHECK(vkEnumerateDeviceExtensionProperties(gpu, nullptr, &extn, exts.data()));
    bool supported = false;
    for (const auto &e : exts) if (!std::strcmp(e.extensionName, VK_KHR_PIPELINE_EXECUTABLE_PROPERTIES_EXTENSION_NAME)) supported = true;
    require(supported, "pipeline executable properties extension missing");
    VkPhysicalDevicePipelineExecutablePropertiesFeaturesKHR features{VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_PIPELINE_EXECUTABLE_PROPERTIES_FEATURES_KHR};
    VkPhysicalDeviceFeatures2 f2{VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_FEATURES_2}; f2.pNext = &features; vkGetPhysicalDeviceFeatures2(gpu, &f2);
    require(features.pipelineExecutableInfo, "pipelineExecutableInfo feature unavailable");
    float priority = 1; VkDeviceQueueCreateInfo qci{VK_STRUCTURE_TYPE_DEVICE_QUEUE_CREATE_INFO}; qci.queueFamilyIndex = qi; qci.queueCount = 1; qci.pQueuePriorities = &priority;
    const char *extension = VK_KHR_PIPELINE_EXECUTABLE_PROPERTIES_EXTENSION_NAME;
    VkDeviceCreateInfo dci{VK_STRUCTURE_TYPE_DEVICE_CREATE_INFO}; dci.pNext = &features; dci.queueCreateInfoCount = 1; dci.pQueueCreateInfos = &qci; dci.enabledExtensionCount = 1; dci.ppEnabledExtensionNames = &extension;
    VK_CHECK(vkCreateDevice(gpu, &dci, nullptr, &v.device)); volkLoadDevice(v.device);
    VkQueue queue; vkGetDeviceQueue(v.device, qi, 0, &queue);
    VkShaderModuleCreateInfo sci{VK_STRUCTURE_TYPE_SHADER_MODULE_CREATE_INFO}; sci.codeSize = spv.size() * 4; sci.pCode = spv.data(); VK_CHECK(vkCreateShaderModule(v.device, &sci, nullptr, &v.shader));
    VkDescriptorSetLayoutBinding bindings[2]{};
    for (uint32_t i = 0; i < 2; i++) bindings[i] = {i, VK_DESCRIPTOR_TYPE_STORAGE_BUFFER, 1, VK_SHADER_STAGE_COMPUTE_BIT, nullptr};
    VkDescriptorSetLayoutCreateInfo lci{VK_STRUCTURE_TYPE_DESCRIPTOR_SET_LAYOUT_CREATE_INFO}; lci.bindingCount = 2; lci.pBindings = bindings; VK_CHECK(vkCreateDescriptorSetLayout(v.device, &lci, nullptr, &v.layout));
    VkPushConstantRange range{VK_SHADER_STAGE_COMPUTE_BIT, 0, sizeof(Push)};
    VkPipelineLayoutCreateInfo plci{VK_STRUCTURE_TYPE_PIPELINE_LAYOUT_CREATE_INFO}; plci.setLayoutCount = 1; plci.pSetLayouts = &v.layout; plci.pushConstantRangeCount = 1; plci.pPushConstantRanges = &range; VK_CHECK(vkCreatePipelineLayout(v.device, &plci, nullptr, &v.pipeline_layout));
    VkComputePipelineCreateInfo pci{VK_STRUCTURE_TYPE_COMPUTE_PIPELINE_CREATE_INFO}; pci.layout = v.pipeline_layout;
    pci.flags = VK_PIPELINE_CREATE_CAPTURE_STATISTICS_BIT_KHR | VK_PIPELINE_CREATE_CAPTURE_INTERNAL_REPRESENTATIONS_BIT_KHR;
    pci.stage = {VK_STRUCTURE_TYPE_PIPELINE_SHADER_STAGE_CREATE_INFO}; pci.stage.stage = VK_SHADER_STAGE_COMPUTE_BIT; pci.stage.module = v.shader; pci.stage.pName = "main";
    VK_CHECK(vkCreateComputePipelines(v.device, VK_NULL_HANDLE, 1, &pci, nullptr, &v.pipeline));
    uint32_t wave = 0; std::string inspected = inspect_pipeline(v, output, wave);
    std::ostringstream json;
    json << std::setprecision(17) << "{\"schema_version\":2,\"specimen\":\"bk001-add\",\"mode\":" << quote(mode) << ",\"control\":" << quote(control)
         << ",\"device\":" << quote(props.properties.deviceName) << ",\"device_id\":29822,\"vendor_id\":4098,\"driver_info\":" << quote(driver.driverInfo)
         << ",\"subgroup_size\":" << wave << ",\"subgroup_source\":\"pipeline executable properties\",\"timestamp_valid_bits\":" << bits
         << ",\"timestamp_period_ns\":" << period << ",\"count\":" << count << ",\"iterations\":" << iterations << ",\"warmup\":" << warmup
         << ",\"repetitions\":" << repetitions << ',' << inspected;
    if (mode == "compile") { json << ",\"status\":\"compiled\",\"oracle_passed\":null,\"reps_ns\":[]}\n"; auto s = json.str(); save(output, s.data(), s.size()); return 0; }
    VkDeviceSize bytes = VkDeviceSize(count) * sizeof(Vec);
    require(bytes <= props.properties.limits.maxStorageBufferRange, "buffer exceeds storage range");
    VkPhysicalDeviceMemoryProperties mp; vkGetPhysicalDeviceMemoryProperties(gpu, &mp);
    for (size_t i = 0; i < 2; i++) {
        VkBufferCreateInfo bci{VK_STRUCTURE_TYPE_BUFFER_CREATE_INFO}; bci.size = bytes; bci.usage = VK_BUFFER_USAGE_STORAGE_BUFFER_BIT; bci.sharingMode = VK_SHARING_MODE_EXCLUSIVE;
        VK_CHECK(vkCreateBuffer(v.device, &bci, nullptr, &v.buffers[i]));
        VkMemoryRequirements req; vkGetBufferMemoryRequirements(v.device, v.buffers[i], &req);
        uint32_t type = mp.memoryTypeCount;
        VkMemoryPropertyFlags flags = VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT | VK_MEMORY_PROPERTY_HOST_COHERENT_BIT;
        for (uint32_t j = 0; j < mp.memoryTypeCount; j++) if ((req.memoryTypeBits & (1u << j)) && (mp.memoryTypes[j].propertyFlags & flags) == flags) { type = j; break; }
        require(type < mp.memoryTypeCount, "host coherent memory unavailable");
        VkMemoryAllocateInfo mai{VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO}; mai.allocationSize = req.size; mai.memoryTypeIndex = type;
        VK_CHECK(vkAllocateMemory(v.device, &mai, nullptr, &v.memory[i])); VK_CHECK(vkBindBufferMemory(v.device, v.buffers[i], v.memory[i], 0));
        VK_CHECK(vkMapMemory(v.device, v.memory[i], 0, bytes, 0, &v.mapped[i]));
    }
    auto in = static_cast<Vec *>(v.mapped[0]); auto out = static_cast<Vec *>(v.mapped[1]);
    for (uint32_t i = 0; i < count; i++) in[i] = input(i);
    save(output + ".input.bin", in, size_t(bytes));
    VkDescriptorPoolSize ps{VK_DESCRIPTOR_TYPE_STORAGE_BUFFER, 2}; VkDescriptorPoolCreateInfo dp{VK_STRUCTURE_TYPE_DESCRIPTOR_POOL_CREATE_INFO}; dp.maxSets = 1; dp.poolSizeCount = 1; dp.pPoolSizes = &ps; VK_CHECK(vkCreateDescriptorPool(v.device, &dp, nullptr, &v.descriptors));
    VkDescriptorSetAllocateInfo da{VK_STRUCTURE_TYPE_DESCRIPTOR_SET_ALLOCATE_INFO}; da.descriptorPool = v.descriptors; da.descriptorSetCount = 1; da.pSetLayouts = &v.layout;
    VkDescriptorSet ds; VK_CHECK(vkAllocateDescriptorSets(v.device, &da, &ds));
    VkDescriptorBufferInfo bi[2] = {{v.buffers[0], 0, bytes}, {v.buffers[1], 0, bytes}};
    VkWriteDescriptorSet writes[2]{};
    for (uint32_t i = 0; i < 2; i++) { writes[i] = {VK_STRUCTURE_TYPE_WRITE_DESCRIPTOR_SET}; writes[i].dstSet = ds; writes[i].dstBinding = i; writes[i].descriptorCount = 1; writes[i].descriptorType = VK_DESCRIPTOR_TYPE_STORAGE_BUFFER; writes[i].pBufferInfo = &bi[i]; }
    vkUpdateDescriptorSets(v.device, 2, writes, 0, nullptr);
    VkCommandPoolCreateInfo cpi{VK_STRUCTURE_TYPE_COMMAND_POOL_CREATE_INFO}; cpi.queueFamilyIndex = qi; cpi.flags = VK_COMMAND_POOL_CREATE_RESET_COMMAND_BUFFER_BIT; VK_CHECK(vkCreateCommandPool(v.device, &cpi, nullptr, &v.commands));
    VkCommandBufferAllocateInfo cba{VK_STRUCTURE_TYPE_COMMAND_BUFFER_ALLOCATE_INFO}; cba.commandPool = v.commands; cba.level = VK_COMMAND_BUFFER_LEVEL_PRIMARY; cba.commandBufferCount = 1;
    VkCommandBuffer cb; VK_CHECK(vkAllocateCommandBuffers(v.device, &cba, &cb));
    VkFenceCreateInfo fci{VK_STRUCTURE_TYPE_FENCE_CREATE_INFO}; VK_CHECK(vkCreateFence(v.device, &fci, nullptr, &v.fence));
    if (mode == "time") { VkQueryPoolCreateInfo qp{VK_STRUCTURE_TYPE_QUERY_POOL_CREATE_INFO}; qp.queryType = VK_QUERY_TYPE_TIMESTAMP; qp.queryCount = 2; VK_CHECK(vkCreateQueryPool(v.device, &qp, nullptr, &v.queries)); }
    std::vector<double> times;
    std::vector<uint32_t> mismatches;
    for (uint32_t r = 0; r < warmup + repetitions; r++) {
        for (uint32_t i = 0; i < count; i++) out[i].fill(std::numeric_limits<float>::quiet_NaN());
        VK_CHECK(vkResetCommandBuffer(cb, 0)); VkCommandBufferBeginInfo begin{VK_STRUCTURE_TYPE_COMMAND_BUFFER_BEGIN_INFO}; VK_CHECK(vkBeginCommandBuffer(cb, &begin));
        VkMemoryBarrier host{VK_STRUCTURE_TYPE_MEMORY_BARRIER}; host.srcAccessMask = VK_ACCESS_HOST_WRITE_BIT; host.dstAccessMask = VK_ACCESS_SHADER_READ_BIT | VK_ACCESS_SHADER_WRITE_BIT;
        vkCmdPipelineBarrier(cb, VK_PIPELINE_STAGE_HOST_BIT, VK_PIPELINE_STAGE_COMPUTE_SHADER_BIT, 0, 1, &host, 0, nullptr, 0, nullptr);
        vkCmdBindPipeline(cb, VK_PIPELINE_BIND_POINT_COMPUTE, v.pipeline); vkCmdBindDescriptorSets(cb, VK_PIPELINE_BIND_POINT_COMPUTE, v.pipeline_layout, 0, 1, &ds, 0, nullptr);
        Push push{control == "partial-write" ? count - 1 : count, iterations}; vkCmdPushConstants(cb, v.pipeline_layout, VK_SHADER_STAGE_COMPUTE_BIT, 0, sizeof(push), &push);
        bool timed = mode == "time" && r >= warmup;
        if (timed) { vkCmdResetQueryPool(cb, v.queries, 0, 2); vkCmdWriteTimestamp(cb, VK_PIPELINE_STAGE_TOP_OF_PIPE_BIT, v.queries, 0); }
        if (control != "zero-work") vkCmdDispatch(cb, (count + 63) / 64, 1, 1);
        if (timed) vkCmdWriteTimestamp(cb, VK_PIPELINE_STAGE_BOTTOM_OF_PIPE_BIT, v.queries, 1);
        VkMemoryBarrier readback{VK_STRUCTURE_TYPE_MEMORY_BARRIER}; readback.srcAccessMask = VK_ACCESS_SHADER_WRITE_BIT; readback.dstAccessMask = VK_ACCESS_HOST_READ_BIT;
        vkCmdPipelineBarrier(cb, VK_PIPELINE_STAGE_COMPUTE_SHADER_BIT, VK_PIPELINE_STAGE_HOST_BIT, 0, 1, &readback, 0, nullptr, 0, nullptr);
        VK_CHECK(vkEndCommandBuffer(cb)); VK_CHECK(vkResetFences(v.device, 1, &v.fence));
        VkSubmitInfo submit{VK_STRUCTURE_TYPE_SUBMIT_INFO}; submit.commandBufferCount = 1; submit.pCommandBuffers = &cb; VK_CHECK(vkQueueSubmit(queue, 1, &submit, v.fence));
        VkResult waited = vkWaitForFences(v.device, 1, &v.fence, VK_TRUE, FENCE_NS);
        if (waited == VK_TIMEOUT) { std::fputs("GPU fence timeout; terminating without destroying in-flight resources\n", stderr); std::fflush(stderr); std::_Exit(4); }
        checked(waited, "vkWaitForFences");
        if (control == "corrupt-output") out[count - 1][0] += 1;
        uint32_t wrong = 0;
        for (uint32_t i = 0; i < count; i++) if (!equal(out[i], expected(i, iterations))) wrong++;
        mismatches.push_back(wrong);
        if (wrong) break;
        if (timed) {
            uint64_t stamps[2]{}; VK_CHECK(vkGetQueryPoolResults(v.device, v.queries, 0, 2, sizeof(stamps), stamps, sizeof(uint64_t), VK_QUERY_RESULT_64_BIT));
            uint64_t mask = bits == 64 ? UINT64_MAX : (uint64_t(1) << bits) - 1;
            double ns = double((stamps[1] - stamps[0]) & mask) * double(period);
            require(std::isfinite(ns) && ns > 0 && ns < double(FENCE_NS), "invalid timestamp delta"); times.push_back(ns);
        }
    }
    save(output + ".output.bin", out, size_t(bytes));
    bool ok = mismatches.size() == warmup + repetitions && mismatches.back() == 0;
    json << ",\"status\":" << quote(ok ? "ok" : "mismatch") << ",\"oracle_kind\":\"exact_integer_closed_form\",\"oracle_passed\":" << (ok ? "true" : "false")
         << ",\"readbacks_checked\":" << mismatches.size() << ",\"mismatched_invocations\":[";
    for (size_t i = 0; i < mismatches.size(); i++) { if (i) json << ','; json << mismatches[i]; }
    json << "],\"reps_ns\":[";
    for (size_t i = 0; i < times.size(); i++) { if (i) json << ','; json << times[i]; }
    json << "]}\n";
    auto text = json.str(); save(output, text.data(), text.size()); return ok ? 0 : 3;
}
} // namespace
int main(int argc, char **argv) {
    try { return run(argc, argv); }
    catch (const std::exception &e) { std::fprintf(stderr, "canary: %s\n", e.what()); return 1; }
}
