// MB-065's independently owned runner, copied from mechanisms on 2026-11-09.
// This copy has its own identity and is not GPU-qualified by the source runner.
//
// A copy of the reviewed BK-001 canary runner, owned from here by this
// directory. Fixes are NOT propagated in either direction with
// shaderlab/harness/canary_runner.cpp; each copy owns its own qualification.
//
// What it does, and the reason each check exists:
//  * refuses any device that is not the target gfx1101 part under RADV, because
//    a number from another device or driver is not this experiment's number;
//  * poisons the whole output buffer with NaN before EVERY dispatch, so a
//    dispatch that silently wrote nothing cannot pass by leaving a correct
//    buffer from the previous repetition behind;
//  * checks every readback against its own integer closed form, not just the
//    last one -- run.py then re-checks the same bytes with the independent
//    Python oracle;
//  * refuses to overwrite an existing artifact (fopen "wx"), so a rerun cannot
//    silently replace another case's baseline;
//  * exits on a bounded fence wait rather than blocking forever on a hung GPU.
//
// Timing is a separate mode and is gated outside this process: run.py passes
// --mode time only from the pinned entry point or from the exploratory,
// telemetry-recorded entry point (explore.py), which labels what it produces.
//
// Exploratory additions (2026-10-24), off by default so the qualified behavior
// is unchanged when they are not requested:
//  * --batch N records N serialized dispatches inside each timed repetition, so a
//    repetition lasts long enough for sysfs clock/activity telemetry to resolve;
//  * every timed repetition reports its host CLOCK_MONOTONIC window, the join key
//    to that telemetry;
//  * --mode counters reads every VK_KHR_performance_query counter the driver
//    exposes for one repetition (needs the telemetry-only RADV build).
#include <array>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <limits>
#include <memory>
#include <sstream>
#include <stdexcept>
#include <string>
#include <time.h>
#include <vector>
#include "volk.h"

namespace {
using Vec = std::array<float, 4>;
struct Push { uint32_t count, iterations; };
constexpr uint64_t FENCE_NS = 5000000000ull;
constexpr uint32_t LOCAL_SIZE = 64;
constexpr uint32_t BATCH_MAX = 4096;
constexpr uint32_t COUNT_MAX = 65536;
constexpr uint32_t ITERATIONS_MAX = 1048576;
constexpr uint64_t WORK_BUDGET_MAX = 268435456ull;
// 2**24: above this float32 stops representing every integer, so the exact
// comparison below would become a rounding test instead of a correctness test.
constexpr double EXACT_INTEGER_LIMIT = 16777216.0;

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
    auto closer = [](FILE *f) { fclose(f); };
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
// The specimen. Integer arithmetic, then one conversion to float32 -- never the
// shader's loop, so a defect in the loop shape cannot hide in both.
Vec input(uint32_t i) {
    return {float(1 + i % 251), float(3 + (17 * i) % 251),
            float(1 + i % 3), float(1 + (7 * i) % 5)};
}
Vec expected(uint32_t i, uint32_t n) {
    return {float(1 + i % 251 + uint64_t(n) * (1 + i % 3)),
            float(3 + (17 * i) % 251 + uint64_t(n) * (1 + (7 * i) % 5)),
            float(1 + i % 3), float(1 + (7 * i) % 5)};
}
uint32_t lcg_next(uint32_t i, uint32_t mask) {
    return (1664525u * i + 1013904223u) & mask;
}
uint32_t nonlinear_step(uint32_t x) {
    return (1664525u * x + 1013904223u) ^ (x >> 16u);
}
std::array<uint32_t, 4> integer_expected(uint32_t gid, uint32_t n, bool serial) {
    uint32_t seed = gid * 5u + 1u;
    std::array<uint32_t, 4> state{seed, seed + 17u, seed + 37u, seed + 71u};
    if (serial) {
        for (uint32_t i = 0; i < n; i++) state[0] = nonlinear_step(state[0]);
    } else {
        for (uint32_t i = 0; i < n / 4u; i++)
            for (uint32_t &x : state) x = nonlinear_step(x);
    }
    return state;
}
uint64_t monotonic_ns() {
    timespec ts{}; clock_gettime(CLOCK_MONOTONIC, &ts);
    return uint64_t(ts.tv_sec) * 1000000000ull + uint64_t(ts.tv_nsec);
}
bool equal(const Vec &a, const Vec &b) {
    for (size_t k = 0; k < 4; k++)
        if (!std::isfinite(a[k]) || !std::isfinite(b[k]) ||
            std::memcmp(&a[k], &b[k], sizeof(float))) return false;
    return true;
}
void validate_clock_row(const uint32_t *p, uint32_t wave, bool extended) {
    for (uint32_t j = 0; j < 7; ++j) require(p[j] != UINT32_MAX, "missing or ambiguous clock stamp");
    const uint64_t r0 = uint64_t(p[2]) | uint64_t(p[3]) << 32;
    const uint64_t r1 = uint64_t(p[4]) | uint64_t(p[5]) << 32;
    require(p[6] == wave, "invalid clock stamp subgroup width");
    require(r1 > r0, "clock realtime did not advance");
    if (extended) {
        for (uint32_t j = 8; j < 15; ++j)
            require(p[j] != UINT32_MAX, "missing or ambiguous empty-region stamp");
        const uint64_t e0 = uint64_t(p[10]) | uint64_t(p[11]) << 32;
        const uint64_t e1 = uint64_t(p[12]) | uint64_t(p[13]) << 32;
        require(p[7] == 0 && p[14] == wave && p[15] == 0xa5c30001u,
                "invalid extended clock stamp marker or subgroup");
        require(p[0] < (1u << 20) && p[1] < (1u << 20) &&
                p[8] < (1u << 20) && p[9] < (1u << 20), "extended cycle stamp exceeds 20 bits");
        // Equal quantized endpoints are raw evidence, not an exact zero duration.
        // Frequency calibration and the tick-inclusive wrap bound belong to analysis.
        require(e0 >= r1 && e1 >= e0, "empty-region realtime is unordered");
    }
}
void self_test() {
    std::array<uint32_t, 16> stamps{1, 2, 10, 0, 20, 0, 64, 0, 3, 4, 21, 0, 22, 0, 64, 0xa5c30001u};
    validate_clock_row(stamps.data(), 64, true);
    auto quantized_empty = stamps;
    quantized_empty[12] = quantized_empty[10];
    validate_clock_row(quantized_empty.data(), 64, true);
    quantized_empty[12] -= 1;
    bool reversed_rejected = false;
    try { validate_clock_row(quantized_empty.data(), 64, true); }
    catch (const std::exception &) { reversed_rejected = true; }
    require(reversed_rejected, "reversed empty REALTIME accepted");
    for (uint32_t index : {8u, 12u, 14u, 15u}) {
        auto bad_stamp = stamps; bad_stamp[index] = UINT32_MAX;
        bool rejected = false;
        try { validate_clock_row(bad_stamp.data(), 64, true); }
        catch (const std::runtime_error &) { rejected = true; }
        require(rejected, "invalid extended clock stamp escaped");
    }
    auto bad_order = stamps; bad_order[10] = 19;
    bool order_rejected = false;
    try { validate_clock_row(bad_order.data(), 64, true); }
    catch (const std::runtime_error &) { order_rejected = true; }
    require(order_rejected, "unordered extended clock stamp escaped");
    require(integer_expected(0, 64, true) == std::array<uint32_t, 4>{2038444844u, 18u, 38u, 72u},
            "serial uint32 oracle fixture");
    require(integer_expected(0, 64, false) == std::array<uint32_t, 4>{2744739477u, 2239448162u, 2120878746u, 596309600u},
            "independent uint32 oracle fixture");
    std::vector<bool> seen(4096, false);
    uint32_t current = 0;
    for (size_t i = 0; i < seen.size(); i++) {
        require(!seen[current], "LCG repeated before completing its cycle");
        seen[current] = true;
        current = lcg_next(current, 4095u);
    }
    require(current == 0, "LCG did not return to its start");
    // Hand-checked cases: study step 2 of the MN-001 findings gives i=2,n=7.
    require(equal(expected(2, 7), Vec{24, 72, 3, 5}), "oracle i=2 n=7");
    require(equal(expected(0, 7), Vec{8, 10, 1, 1}), "oracle i=0 n=7");
    require(equal(expected(1, 7), Vec{16, 41, 2, 3}), "oracle i=1 n=7");
    Vec good = expected(64, 7), bad = good;
    bad[3] += 1;
    require(!equal(good, bad), "last-component corruption escaped");
    bad = good; bad[0] = std::numeric_limits<float>::quiet_NaN();
    require(!equal(bad, good), "NaN escaped");
    bad[0] = std::numeric_limits<float>::infinity();
    require(!equal(bad, good), "infinity escaped");
    require(!equal(input(64), expected(64, 7)), "zero-work output escaped");
    // The exactness claim itself, checked by actually running the recurrence on
    // the host at the largest permitted iteration count.
    for (uint32_t i : {0u, 1u, 64u, 65535u}) {
        Vec v = input(i);
        for (uint32_t n = 0; n < ITERATIONS_MAX; n++) { v[0] += v[2]; v[1] += v[3]; }
        require(equal(v, expected(i, ITERATIONS_MAX)), "exact-range bound failed");
        Vec limit = expected(i, ITERATIONS_MAX);
        require(limit[0] < EXACT_INTEGER_LIMIT && limit[1] < EXACT_INTEGER_LIMIT,
                "specimen leaves the exactly-representable range");
    }
    std::puts("fma_operand self-test: exact oracle, corruption, nonfinite, zero work and range PASS");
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
    VkBuffer probe = VK_NULL_HANDLE;           // --probe-bytes only (working-set sweep)
    VkDeviceMemory probe_memory = VK_NULL_HANDLE;
    VkBuffer stamps = VK_NULL_HANDLE;
    VkDeviceMemory stamps_memory = VK_NULL_HANDLE;
    void *stamps_mapped = nullptr;
    ~Vulkan() {
        if (device) {
            if (fence) vkDestroyFence(device, fence, nullptr);
            if (queries) vkDestroyQueryPool(device, queries, nullptr);
            if (commands) vkDestroyCommandPool(device, commands, nullptr);
            if (descriptors) vkDestroyDescriptorPool(device, descriptors, nullptr);
            if (probe) vkDestroyBuffer(device, probe, nullptr);
            if (probe_memory) vkFreeMemory(device, probe_memory, nullptr);
            if (stamps_mapped) vkUnmapMemory(device, stamps_memory);
            if (stamps) vkDestroyBuffer(device, stamps, nullptr);
            if (stamps_memory) vkFreeMemory(device, stamps_memory, nullptr);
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

// Every executable statistic and internal representation is retained. analyze.py
// reads the ISA text out of these files; "the compiler flag was set" is not
// evidence that the emitted code changed.
std::string inspect_pipeline(Vulkan &v, const std::string &prefix, uint32_t &wave) {
    VkPipelineInfoKHR info{VK_STRUCTURE_TYPE_PIPELINE_INFO_KHR}; info.pipeline = v.pipeline;
    uint32_t count = 0;
    VK_CHECK(vkGetPipelineExecutablePropertiesKHR(v.device, &info, &count, nullptr));
    require(count == 1, "fma_operand requires exactly one reported compute executable");
    VkPipelineExecutablePropertiesKHR prop{VK_STRUCTURE_TYPE_PIPELINE_EXECUTABLE_PROPERTIES_KHR};
    VK_CHECK(vkGetPipelineExecutablePropertiesKHR(v.device, &info, &count, &prop));
    wave = prop.subgroupSize;
    require(wave == 32 || wave == 64, "unsupported pipeline subgroup size");
    VkPipelineExecutableInfoKHR exe{VK_STRUCTURE_TYPE_PIPELINE_EXECUTABLE_INFO_KHR};
    exe.pipeline = v.pipeline; exe.executableIndex = 0;
    VK_CHECK(vkGetPipelineExecutableStatisticsKHR(v.device, &exe, &count, nullptr));
    std::vector<VkPipelineExecutableStatisticKHR> stats(
        count, {VK_STRUCTURE_TYPE_PIPELINE_EXECUTABLE_STATISTIC_KHR});
    VK_CHECK(vkGetPipelineExecutableStatisticsKHR(v.device, &exe, &count, stats.data()));
    std::ostringstream out;
    out << "\"executable_name\":" << quote(prop.name) << ",\"statistics\":{";
    for (uint32_t i = 0; i < count; i++) {
        if (i) out << ',';
        out << quote(stats[i].name) << ':';
        switch (stats[i].format) {
        case VK_PIPELINE_EXECUTABLE_STATISTIC_FORMAT_BOOL32_KHR:
            out << (stats[i].value.b32 ? "true" : "false"); break;
        case VK_PIPELINE_EXECUTABLE_STATISTIC_FORMAT_INT64_KHR: out << stats[i].value.i64; break;
        case VK_PIPELINE_EXECUTABLE_STATISTIC_FORMAT_UINT64_KHR: out << stats[i].value.u64; break;
        case VK_PIPELINE_EXECUTABLE_STATISTIC_FORMAT_FLOAT64_KHR:
            require(std::isfinite(stats[i].value.f64), "nonfinite executable statistic");
            out << stats[i].value.f64; break;
        default: throw std::runtime_error("unknown statistic format");
        }
    }
    out << "},\"representations\":[";
    VK_CHECK(vkGetPipelineExecutableInternalRepresentationsKHR(v.device, &exe, &count, nullptr));
    require(count > 0, "no executable representations");
    std::vector<VkPipelineExecutableInternalRepresentationKHR> ir(
        count, {VK_STRUCTURE_TYPE_PIPELINE_EXECUTABLE_INTERNAL_REPRESENTATION_KHR});
    VK_CHECK(vkGetPipelineExecutableInternalRepresentationsKHR(v.device, &exe, &count, ir.data()));
    std::vector<std::vector<char>> data(count);
    for (uint32_t i = 0; i < count; i++) {
        require(ir[i].dataSize > 0 && ir[i].dataSize <= 16 * 1024 * 1024,
                "invalid representation size");
        data[i].resize(ir[i].dataSize); ir[i].pData = data[i].data();
    }
    VK_CHECK(vkGetPipelineExecutableInternalRepresentationsKHR(v.device, &exe, &count, ir.data()));
    for (uint32_t i = 0; i < count; i++) {
        require(ir[i].dataSize <= data[i].size(), "representation grew while reading");
        std::string file = prefix + ".ir" + std::to_string(i) + (ir[i].isText ? ".txt" : ".bin");
        save(file, data[i].data(), ir[i].dataSize);
        if (i) out << ',';
        out << "{\"name\":" << quote(ir[i].name) << ",\"file\":" << quote(file)
            << ",\"is_text\":" << (ir[i].isText ? "true" : "false") << '}';
    }
    return out.str() + ']';
}

int run(int argc, char **argv) {
    if (argc == 2 && std::string(argv[1]) == "--self-test") { self_test(); return 0; }
    std::string spv_path, output, mode = "validate", control = "normal", memory = "host", probe_pattern = "zero", output_oracle = "float";
    uint32_t count = 4096, iterations = 100, warmup = 1, repetitions = 2, batch = 1, preroll = 0;
    uint32_t probe_bytes = 0;
    uint32_t clock = 0;
    uint32_t full_subgroups = 0;
    // --heap H (MB-025, 2026-10-27): binding 2 becomes an array of H storage-buffer descriptors,
    // all of the zero probe, indexed by a dynamically uniform value as vkd3d indexes its
    // descriptor heap. Without it the layout is unchanged.
    uint32_t heap = 0;
    // --subgroup-size: RADV keeps a shader that uses subgroup operations at its advertised
    // subgroup size (64) even under RADV_PERFTEST=cswave32 (MB-019, 2026-10-25), so the
    // wave32/wave64 comparison of those shaders needs an explicit required size.
    uint32_t required_subgroup = 0;
    for (int i = 1; i < argc; i++) {
        std::string key = argv[i];
        if (key == "--help") {
            std::puts("tcc-fma-operand --spv FILE --out FILE "
                      "--mode compile|validate|time|counters "
                      "--control normal|zero-work|partial-write|corrupt-output "
                      "--count N --iterations N --warmup N --repetitions N [--batch N] [--preroll N] "
                      "[--memory host|vram] [--probe-bytes N] [--probe-pattern zero|index|lcg|impulse:N] [--oracle float|u32-serial|u32-independent] [--heap H] [--subgroup-size 32|64]; "
                      "--self-test is CPU only");
            return 0;
        }
        require(i + 1 < argc, "missing value for " + key);
        std::string value = argv[++i];
        if (key == "--spv") spv_path = value;
        else if (key == "--out") output = value;
        else if (key == "--mode") mode = value;
        else if (key == "--control") control = value;
        else if (key == "--count") count = number(value, 1, COUNT_MAX);
        else if (key == "--iterations") iterations = number(value, 1, ITERATIONS_MAX);
        else if (key == "--warmup") warmup = number(value, 0, 100);
        else if (key == "--repetitions") repetitions = number(value, 1, 100);
        else if (key == "--batch") batch = number(value, 1, BATCH_MAX);
        else if (key == "--preroll") preroll = number(value, 0, BATCH_MAX);
        else if (key == "--memory") memory = value;
        else if (key == "--probe-bytes") probe_bytes = number(value, 4096, 1u << 30);
        else if (key == "--probe-pattern") probe_pattern = value;
        else if (key == "--oracle") output_oracle = value;
        else if (key == "--subgroup-size") required_subgroup = number(value, 32, 64);
        else if (key == "--heap") heap = number(value, 1, 65536);
        else if (key == "--clock") clock = number(value, 0, 2);
        else if (key == "--full-subgroups") full_subgroups = number(value, 0, 1);
        else throw std::runtime_error("unknown option " + key);
    }
    require(!output.empty() && !spv_path.empty(), "--out and --spv are required");
    require(mode == "compile" || mode == "validate" || mode == "time" || mode == "counters",
            "unknown mode");
    // Clocked twins (2026-11-05): time mode is allowed so a twin is timed exactly like its
    // CLOCK=0 arm. Stamps are poisoned before and saved/checked after each repetition, outside
    // the timestamps; with a batch, the repetition's last dispatch leaves the stamps.
    require(!clock || ((mode == "compile" || mode == "validate" || (mode == "time" && control == "normal"))
                       && (mode == "time" || batch == 1)),
            "clock stamps support compile/validate (one dispatch) and time mode");
    require(!(clock || full_subgroups) || (required_subgroup != 0 && count % LOCAL_SIZE == 0),
            "full subgroups require an explicit subgroup size and full workgroups");
    require(control == "normal" || batch == 1, "negative controls run one dispatch per repetition");
    // --preroll N (2026-11-03): N untimed dispatches before the timed batch, in the same
    // command buffer, so the timed region starts on a clock that has left deep sleep. A
    // third timestamp brackets them: the pre-roll's own time per dispatch (from the nap)
    // against the timed batch's (warm) measures what the host gap costs the first dispatches.
    require(preroll == 0 || (mode == "time" && control == "normal" && !clock),
            "--preroll needs time mode, the normal control and no clock stamps");
    if (mode == "counters") repetitions = 1;
    require(memory == "host" || memory == "vram", "unknown memory placement");
    require(output_oracle == "float" || output_oracle == "u32-serial" || output_oracle == "u32-independent",
            "unknown output oracle");
    require(output_oracle == "float" || iterations % 4u == 0u, "integer oracle needs iterations divisible by four");
    bool impulse = probe_pattern.rfind("impulse:", 0) == 0;
    require(probe_pattern == "zero" || probe_pattern == "index" || probe_pattern == "lcg" || impulse, "unknown probe pattern");
    require(probe_pattern == "zero" || probe_bytes, "nonzero probe pattern needs --probe-bytes");
    uint32_t impulse_index = 0;
    if (impulse) {
        require(mode == "compile" || mode == "validate", "impulse probe is untimed");
        std::string suffix = probe_pattern.substr(8);
        impulse_index = number(suffix, 0, probe_bytes / 16u - 1u);
        require(suffix == std::to_string(impulse_index), "impulse index must be canonical");
    }
    require(required_subgroup == 0 || required_subgroup == 32 || required_subgroup == 64,
            "--subgroup-size must be 32 or 64");
    // The probe buffer is read by kernel_wset.comp through a power-of-two mask,
    // and zero-filled by the first (warmup) dispatch, so a timed repetition never
    // includes the fill.
    require(probe_bytes == 0 || (probe_bytes & (probe_bytes - 1)) == 0,
            "--probe-bytes must be a power of two");
    require(probe_bytes == 0 || (warmup >= 1 && control == "normal"),
            "--probe-bytes needs a warmup and the normal control");
    require(heap == 0 || (probe_bytes && (heap & (heap - 1)) == 0),
            "--heap needs --probe-bytes and a power of two");
    require(control == "normal" || control == "zero-work" || control == "partial-write" ||
            control == "corrupt-output", "unknown control");
    require(control == "normal" || mode == "validate", "negative controls require validate mode");
    require(uint64_t(count) * iterations <= WORK_BUDGET_MAX, "work budget exceeds bound");
    // partial-write needs a second invocation to leave unwritten; count 1 cannot
    // express the control and would silently degrade into a normal run.
    require(control != "partial-write" || count >= 2, "partial-write control needs count >= 2");
    require(!std::filesystem::exists(output), "refusing existing output");
    const auto spv = read_spv(spv_path);
    VK_CHECK(volkInitialize());
    Vulkan v;
    VkApplicationInfo app{VK_STRUCTURE_TYPE_APPLICATION_INFO};
    app.pApplicationName = "tcc-microbench-fma-operand"; app.apiVersion = VK_API_VERSION_1_3;
    VkInstanceCreateInfo ici{VK_STRUCTURE_TYPE_INSTANCE_CREATE_INFO}; ici.pApplicationInfo = &app;
    VK_CHECK(vkCreateInstance(&ici, nullptr, &v.instance)); volkLoadInstance(v.instance);
    uint32_t n = 0; VK_CHECK(vkEnumeratePhysicalDevices(v.instance, &n, nullptr));
    std::vector<VkPhysicalDevice> devices(n);
    VK_CHECK(vkEnumeratePhysicalDevices(v.instance, &n, devices.data()));
    VkPhysicalDevice gpu = VK_NULL_HANDLE;
    for (auto candidate : devices) {
        VkPhysicalDeviceProperties p; vkGetPhysicalDeviceProperties(candidate, &p);
        if (p.vendorID == 0x1002 && p.deviceID == 0x747e) {
            require(!gpu, "ambiguous target device"); gpu = candidate;
        }
    }
    require(gpu, "gfx1101 RX 7800 XT (1002:747e) not found");
    VkPhysicalDeviceDriverProperties driver{VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_DRIVER_PROPERTIES};
    VkPhysicalDeviceProperties2 props{VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_PROPERTIES_2};
    props.pNext = &driver;
    vkGetPhysicalDeviceProperties2(gpu, &props);
    require(driver.driverID == VK_DRIVER_ID_MESA_RADV, "qualification requires RADV");
    uint32_t qn = 0; vkGetPhysicalDeviceQueueFamilyProperties(gpu, &qn, nullptr);
    std::vector<VkQueueFamilyProperties> queues(qn);
    vkGetPhysicalDeviceQueueFamilyProperties(gpu, &qn, queues.data());
    uint32_t qi = qn;
    for (uint32_t i = 0; i < qn; i++)
        if (queues[i].queueCount && (queues[i].queueFlags & VK_QUEUE_COMPUTE_BIT)) { qi = i; break; }
    require(qi < qn, "compute queue missing");
    auto bits = queues[qi].timestampValidBits;
    auto period = props.properties.limits.timestampPeriod;
    if (mode == "time")
        require(bits > 0 && bits <= 64 && std::isfinite(period) && period > 0 &&
                std::ldexp(double(period), bits) > double(FENCE_NS),
                "timestamp support/range insufficient");
    require((count + LOCAL_SIZE - 1) / LOCAL_SIZE <= props.properties.limits.maxComputeWorkGroupCount[0] &&
            props.properties.limits.maxComputeWorkGroupInvocations >= LOCAL_SIZE &&
            props.properties.limits.maxComputeWorkGroupSize[0] >= LOCAL_SIZE,
            "workgroup exceeds device limits");
    uint32_t extn = 0; VK_CHECK(vkEnumerateDeviceExtensionProperties(gpu, nullptr, &extn, nullptr));
    std::vector<VkExtensionProperties> exts(extn);
    VK_CHECK(vkEnumerateDeviceExtensionProperties(gpu, nullptr, &extn, exts.data()));
    bool supported = false;
    for (const auto &e : exts)
        if (!std::strcmp(e.extensionName, VK_KHR_PIPELINE_EXECUTABLE_PROPERTIES_EXTENSION_NAME))
            supported = true;
    require(supported, "pipeline executable properties extension missing");
    VkPhysicalDevicePipelineExecutablePropertiesFeaturesKHR features{
        VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_PIPELINE_EXECUTABLE_PROPERTIES_FEATURES_KHR};
    VkPhysicalDeviceFeatures2 f2{VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_FEATURES_2};
    f2.pNext = &features; vkGetPhysicalDeviceFeatures2(gpu, &f2);
    require(features.pipelineExecutableInfo, "pipelineExecutableInfo feature unavailable");
    VkPhysicalDevicePerformanceQueryFeaturesKHR perf_features{
        VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_PERFORMANCE_QUERY_FEATURES_KHR};
    std::vector<const char *> enabled{VK_KHR_PIPELINE_EXECUTABLE_PROPERTIES_EXTENSION_NAME};
    if (mode == "counters") {
        bool has_perf = false;
        for (const auto &e : exts)
            if (!std::strcmp(e.extensionName, VK_KHR_PERFORMANCE_QUERY_EXTENSION_NAME)) has_perf = true;
        require(has_perf, "VK_KHR_performance_query missing: counters need the telemetry RADV build");
        features.pNext = &perf_features; vkGetPhysicalDeviceFeatures2(gpu, &f2);
        require(perf_features.performanceCounterQueryPools, "performanceCounterQueryPools unavailable");
        perf_features.performanceCounterMultipleQueryPools = VK_FALSE;
        enabled.push_back(VK_KHR_PERFORMANCE_QUERY_EXTENSION_NAME);
    }
    VkPhysicalDeviceSubgroupSizeControlFeatures size_control{
        VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_SUBGROUP_SIZE_CONTROL_FEATURES};
    if (required_subgroup) {
        if (mode == "counters") perf_features.pNext = &size_control; else features.pNext = &size_control;
        vkGetPhysicalDeviceFeatures2(gpu, &f2);
        require(size_control.subgroupSizeControl, "subgroupSizeControl feature unavailable");
        if (clock || full_subgroups) require(size_control.computeFullSubgroups, "full compute subgroups unavailable");
    }
    VkPhysicalDeviceShaderClockFeaturesKHR clock_features{VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_SHADER_CLOCK_FEATURES_KHR};
    if (clock) {
        bool has_clock = false;
        for (const auto &e : exts)
            if (!std::strcmp(e.extensionName, VK_KHR_SHADER_CLOCK_EXTENSION_NAME)) has_clock = true;
        require(has_clock, "VK_KHR_shader_clock missing");
        if (required_subgroup) size_control.pNext = &clock_features;
        else features.pNext = &clock_features;
        vkGetPhysicalDeviceFeatures2(gpu, &f2);
        require(clock_features.shaderSubgroupClock && clock_features.shaderDeviceClock,
                "both shader clock features are required");
        enabled.push_back(VK_KHR_SHADER_CLOCK_EXTENSION_NAME);
    }
    float priority = 1;
    VkDeviceQueueCreateInfo qci{VK_STRUCTURE_TYPE_DEVICE_QUEUE_CREATE_INFO};
    qci.queueFamilyIndex = qi; qci.queueCount = 1; qci.pQueuePriorities = &priority;
    VkPhysicalDeviceFeatures core{};
    if (heap) {
        VkPhysicalDeviceFeatures available; vkGetPhysicalDeviceFeatures(gpu, &available);
        require(available.shaderStorageBufferArrayDynamicIndexing,
                "shaderStorageBufferArrayDynamicIndexing unavailable");
        require(heap + 2 <= props.properties.limits.maxPerStageDescriptorStorageBuffers &&
                heap + 2 <= props.properties.limits.maxDescriptorSetStorageBuffers,
                "--heap exceeds the storage-buffer descriptor limits");
        core.shaderStorageBufferArrayDynamicIndexing = VK_TRUE;
    }
    VkDeviceCreateInfo dci{VK_STRUCTURE_TYPE_DEVICE_CREATE_INFO}; dci.pNext = &features;
    if (heap) dci.pEnabledFeatures = &core;
    dci.queueCreateInfoCount = 1; dci.pQueueCreateInfos = &qci;
    dci.enabledExtensionCount = uint32_t(enabled.size()); dci.ppEnabledExtensionNames = enabled.data();
    VK_CHECK(vkCreateDevice(gpu, &dci, nullptr, &v.device)); volkLoadDevice(v.device);
    VkQueue queue; vkGetDeviceQueue(v.device, qi, 0, &queue);
    VkShaderModuleCreateInfo sci{VK_STRUCTURE_TYPE_SHADER_MODULE_CREATE_INFO};
    sci.codeSize = spv.size() * 4; sci.pCode = spv.data();
    VK_CHECK(vkCreateShaderModule(v.device, &sci, nullptr, &v.shader));
    // Bindings 0/1 always; 2 (probe or heap array) only with --probe-bytes; 3 (clocked-twin stamps)
    // only with --clock (2026-11-05: probe and stamps together, for memory-chain twins). Without
    // --clock the layout is the qualified one; with --clock and no probe it stays {0, 1, 3}.
    uint32_t binding_number[4]{0, 1, 0, 0};
    uint32_t binding_count = 2;
    if (probe_bytes) binding_number[binding_count++] = 2;
    if (clock) binding_number[binding_count++] = 3;
    VkDescriptorSetLayoutBinding bindings[4]{};
    for (uint32_t i = 0; i < binding_count; i++)
        bindings[i] = {binding_number[i], VK_DESCRIPTOR_TYPE_STORAGE_BUFFER,
                       binding_number[i] == 2 && heap ? heap : 1, VK_SHADER_STAGE_COMPUTE_BIT, nullptr};
    VkDescriptorSetLayoutCreateInfo lci{VK_STRUCTURE_TYPE_DESCRIPTOR_SET_LAYOUT_CREATE_INFO};
    lci.bindingCount = binding_count; lci.pBindings = bindings;
    VK_CHECK(vkCreateDescriptorSetLayout(v.device, &lci, nullptr, &v.layout));
    VkPushConstantRange range{VK_SHADER_STAGE_COMPUTE_BIT, 0, sizeof(Push)};
    VkPipelineLayoutCreateInfo plci{VK_STRUCTURE_TYPE_PIPELINE_LAYOUT_CREATE_INFO};
    plci.setLayoutCount = 1; plci.pSetLayouts = &v.layout;
    plci.pushConstantRangeCount = 1; plci.pPushConstantRanges = &range;
    VK_CHECK(vkCreatePipelineLayout(v.device, &plci, nullptr, &v.pipeline_layout));
    VkComputePipelineCreateInfo pci{VK_STRUCTURE_TYPE_COMPUTE_PIPELINE_CREATE_INFO};
    pci.layout = v.pipeline_layout;
    pci.flags = VK_PIPELINE_CREATE_CAPTURE_STATISTICS_BIT_KHR |
                VK_PIPELINE_CREATE_CAPTURE_INTERNAL_REPRESENTATIONS_BIT_KHR;
    pci.stage = {VK_STRUCTURE_TYPE_PIPELINE_SHADER_STAGE_CREATE_INFO};
    pci.stage.stage = VK_SHADER_STAGE_COMPUTE_BIT; pci.stage.module = v.shader;
    if (clock || full_subgroups) pci.stage.flags |= VK_PIPELINE_SHADER_STAGE_CREATE_REQUIRE_FULL_SUBGROUPS_BIT;
    pci.stage.pName = "main";
    VkPipelineShaderStageRequiredSubgroupSizeCreateInfo required_size{
        VK_STRUCTURE_TYPE_PIPELINE_SHADER_STAGE_REQUIRED_SUBGROUP_SIZE_CREATE_INFO};
    required_size.requiredSubgroupSize = required_subgroup;
    if (required_subgroup) pci.stage.pNext = &required_size;
    VK_CHECK(vkCreateComputePipelines(v.device, VK_NULL_HANDLE, 1, &pci, nullptr, &v.pipeline));
    uint32_t wave = 0; std::string inspected = inspect_pipeline(v, output, wave);
    const uint32_t groups = (count + LOCAL_SIZE - 1) / LOCAL_SIZE;
    if (clock) require(wave == 32 || wave == 64, "clock stamps require wave32 or wave64");
    std::ostringstream json;
    json << std::setprecision(17)
         << "{\"schema_version\":1,\"specimen\":\"fma_operand\",\"mode\":" << quote(mode)
         << ",\"control\":" << quote(control)
         << ",\"device\":" << quote(props.properties.deviceName)
         << ",\"device_id\":29822,\"vendor_id\":4098,\"driver_info\":" << quote(driver.driverInfo)
         << ",\"subgroup_size\":" << wave << ",\"required_subgroup_size\":" << required_subgroup
         << ",\"subgroup_source\":\"pipeline executable properties\""
         << ",\"timestamp_valid_bits\":" << bits << ",\"timestamp_period_ns\":" << period
         << ",\"count\":" << count << ",\"iterations\":" << iterations
         << ",\"local_size\":" << LOCAL_SIZE << ",\"workgroups\":" << groups
         << ",\"oracle_mode\":" << quote(output_oracle);
    if (output_oracle == "float") json << ",\"useful_additions\":" << 2ull * count * iterations;
    else json << ",\"useful_updates\":" << uint64_t(count) * iterations;
    json << ",\"warmup\":" << warmup << ",\"repetitions\":" << repetitions
         << ",\"batch\":" << batch << ",\"preroll\":" << preroll << ',' << inspected;
    if (heap) json << ",\"heap\":" << heap;
    if (clock || full_subgroups) json << ",\"full_subgroups\":true";
    if (clock) json << ",\"clock_stamps\":true,\"stamp_rows\":" << groups * (LOCAL_SIZE / wave);
    if (clock == 2) json << ",\"stamp_stride_bytes\":64";
    if (probe_bytes) json << ",\"probe_pattern\":" << quote(probe_pattern);
    if (mode == "compile") {
        json << ",\"status\":\"compiled\",\"oracle_passed\":null,\"reps_ns\":[]}\n";
        auto s = json.str(); save(output, s.data(), s.size()); return 0;
    }
    VkDeviceSize bytes = VkDeviceSize(count) * sizeof(Vec);
    require(bytes <= props.properties.limits.maxStorageBufferRange, "buffer exceeds storage range");
    VkPhysicalDeviceMemoryProperties mp; vkGetPhysicalDeviceMemoryProperties(gpu, &mp);
    const uint32_t stamp_rows = clock ? groups * (LOCAL_SIZE / wave) : 0;
    const uint32_t stamp_words = clock == 2 ? 16 : 8;
    const VkDeviceSize stamp_bytes = VkDeviceSize(stamp_rows) * stamp_words * sizeof(uint32_t);
    if (clock) {
        VkBufferCreateInfo ci{VK_STRUCTURE_TYPE_BUFFER_CREATE_INFO};
        ci.size = stamp_bytes; ci.usage = VK_BUFFER_USAGE_STORAGE_BUFFER_BIT;
        VK_CHECK(vkCreateBuffer(v.device, &ci, nullptr, &v.stamps));
        VkMemoryRequirements req; vkGetBufferMemoryRequirements(v.device, v.stamps, &req);
        uint32_t type = mp.memoryTypeCount;
        const auto flags = VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT | VK_MEMORY_PROPERTY_HOST_COHERENT_BIT;
        for (uint32_t j = 0; j < mp.memoryTypeCount; ++j)
            if ((req.memoryTypeBits & (1u << j)) && (mp.memoryTypes[j].propertyFlags & flags) == flags) { type = j; break; }
        require(type < mp.memoryTypeCount, "host coherent stamp memory unavailable");
        VkMemoryAllocateInfo ai{VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO}; ai.allocationSize = req.size; ai.memoryTypeIndex = type;
        VK_CHECK(vkAllocateMemory(v.device, &ai, nullptr, &v.stamps_memory));
        VK_CHECK(vkBindBufferMemory(v.device, v.stamps, v.stamps_memory, 0));
        VK_CHECK(vkMapMemory(v.device, v.stamps_memory, 0, stamp_bytes, 0, &v.stamps_mapped));
    }
    // host: the first host-coherent type, system memory on this machine (the
    // qualified placement). vram: device-local and still host-mapped (resizable
    // BAR), so VRAM-byte and L2 counters have traffic they can be checked against.
    uint32_t memory_type = mp.memoryTypeCount;
    for (size_t i = 0; i < 2; i++) {
        VkBufferCreateInfo bci{VK_STRUCTURE_TYPE_BUFFER_CREATE_INFO};
        bci.size = bytes; bci.usage = VK_BUFFER_USAGE_STORAGE_BUFFER_BIT;
        bci.sharingMode = VK_SHARING_MODE_EXCLUSIVE;
        VK_CHECK(vkCreateBuffer(v.device, &bci, nullptr, &v.buffers[i]));
        VkMemoryRequirements req; vkGetBufferMemoryRequirements(v.device, v.buffers[i], &req);
        uint32_t type = mp.memoryTypeCount;
        VkMemoryPropertyFlags flags = VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT |
                                      VK_MEMORY_PROPERTY_HOST_COHERENT_BIT;
        if (memory == "vram") flags |= VK_MEMORY_PROPERTY_DEVICE_LOCAL_BIT;
        for (uint32_t j = 0; j < mp.memoryTypeCount; j++)
            if ((req.memoryTypeBits & (1u << j)) &&
                (mp.memoryTypes[j].propertyFlags & flags) == flags) { type = j; break; }
        require(type < mp.memoryTypeCount, "host coherent memory unavailable");
        memory_type = type;
        VkMemoryAllocateInfo mai{VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO};
        mai.allocationSize = req.size; mai.memoryTypeIndex = type;
        VK_CHECK(vkAllocateMemory(v.device, &mai, nullptr, &v.memory[i]));
        VK_CHECK(vkBindBufferMemory(v.device, v.buffers[i], v.memory[i], 0));
        VK_CHECK(vkMapMemory(v.device, v.memory[i], 0, bytes, 0, &v.mapped[i]));
    }
    uint32_t probe_memory_type = mp.memoryTypeCount;
    if (probe_bytes) {
        require(probe_bytes <= props.properties.limits.maxStorageBufferRange, "probe exceeds storage range");
        VkBufferCreateInfo bci{VK_STRUCTURE_TYPE_BUFFER_CREATE_INFO};
        bci.size = probe_bytes;
        bci.usage = VK_BUFFER_USAGE_STORAGE_BUFFER_BIT | VK_BUFFER_USAGE_TRANSFER_DST_BIT;
        bci.sharingMode = VK_SHARING_MODE_EXCLUSIVE;
        VK_CHECK(vkCreateBuffer(v.device, &bci, nullptr, &v.probe));
        VkMemoryRequirements req; vkGetBufferMemoryRequirements(v.device, v.probe, &req);
        uint32_t type = mp.memoryTypeCount;
        VkMemoryPropertyFlags probe_flags = VK_MEMORY_PROPERTY_DEVICE_LOCAL_BIT;
        if (probe_pattern != "zero") probe_flags |= VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT | VK_MEMORY_PROPERTY_HOST_COHERENT_BIT;
        for (uint32_t j = 0; j < mp.memoryTypeCount; j++)
            if ((req.memoryTypeBits & (1u << j)) &&
                (mp.memoryTypes[j].propertyFlags & probe_flags) == probe_flags) { type = j; break; }
        require(type < mp.memoryTypeCount, "device-local memory unavailable");
        probe_memory_type = type;
        VkMemoryAllocateInfo mai{VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO};
        mai.allocationSize = req.size; mai.memoryTypeIndex = type;
        VK_CHECK(vkAllocateMemory(v.device, &mai, nullptr, &v.probe_memory));
        VK_CHECK(vkBindBufferMemory(v.device, v.probe, v.probe_memory, 0));
        if (probe_pattern != "zero") {
            void *mapped_probe = nullptr;
            VK_CHECK(vkMapMemory(v.device, v.probe_memory, 0, probe_bytes, 0, &mapped_probe));
            auto words = static_cast<uint32_t *>(mapped_probe);
            for (uint32_t k = 0; k < probe_bytes / sizeof(uint32_t); k++)
                words[k] = impulse ? 0u : k ^ 0xa5a5a5a5u;
            if (impulse) {
                words[4u * impulse_index] = 0x3f800000u;
                words[4u * impulse_index + 1u] = 0x3f800000u;
            }
            if (probe_pattern == "lcg") {
                const uint32_t elements = probe_bytes / 16u;
                for (uint32_t i = 0; i < elements; i++) {
                    words[4u * i] = lcg_next(i, elements - 1u);
                    words[4u * i + 1u] = i ^ 0xa5a5a5a5u;
                }
            }
            vkUnmapMemory(v.device, v.probe_memory);
        }
    }
    auto in = static_cast<Vec *>(v.mapped[0]); auto out = static_cast<Vec *>(v.mapped[1]);
    for (uint32_t i = 0; i < count; i++) in[i] = input(i);
    std::vector<Vec> checked_out(count);
    std::vector<std::array<uint32_t, 4>> expected_words;
    if (output_oracle != "float") {
        expected_words.reserve(count);
        for (uint32_t i = 0; i < count; i++)
            expected_words.push_back(integer_expected(i, iterations, output_oracle == "u32-serial"));
    }
    save(output + ".input.bin", in, size_t(bytes));
    const uint32_t descriptor_count = binding_count + (heap ? heap - 1 : 0);
    VkDescriptorPoolSize ps{VK_DESCRIPTOR_TYPE_STORAGE_BUFFER, descriptor_count};
    VkDescriptorPoolCreateInfo dp{VK_STRUCTURE_TYPE_DESCRIPTOR_POOL_CREATE_INFO};
    dp.maxSets = 1; dp.poolSizeCount = 1; dp.pPoolSizes = &ps;
    VK_CHECK(vkCreateDescriptorPool(v.device, &dp, nullptr, &v.descriptors));
    VkDescriptorSetAllocateInfo da{VK_STRUCTURE_TYPE_DESCRIPTOR_SET_ALLOCATE_INFO};
    da.descriptorPool = v.descriptors; da.descriptorSetCount = 1; da.pSetLayouts = &v.layout;
    VkDescriptorSet ds; VK_CHECK(vkAllocateDescriptorSets(v.device, &da, &ds));
    VkDescriptorBufferInfo bi[4] = {{v.buffers[0], 0, bytes}, {v.buffers[1], 0, bytes},
                                    {v.probe, 0, VK_WHOLE_SIZE}, {v.stamps, 0, VK_WHOLE_SIZE}};
    std::vector<VkDescriptorBufferInfo> heap_info(heap, bi[2]);
    VkWriteDescriptorSet writes[4]{};
    for (uint32_t i = 0; i < binding_count; i++) {
        const uint32_t b = binding_number[i];
        writes[i] = {VK_STRUCTURE_TYPE_WRITE_DESCRIPTOR_SET}; writes[i].dstSet = ds;
        writes[i].dstBinding = b; writes[i].descriptorCount = b == 2 && heap ? heap : 1;
        writes[i].descriptorType = VK_DESCRIPTOR_TYPE_STORAGE_BUFFER;
        writes[i].pBufferInfo = b == 2 && heap ? heap_info.data() : &bi[b];
    }
    vkUpdateDescriptorSets(v.device, binding_count, writes, 0, nullptr);
    VkCommandPoolCreateInfo cpi{VK_STRUCTURE_TYPE_COMMAND_POOL_CREATE_INFO};
    cpi.queueFamilyIndex = qi; cpi.flags = VK_COMMAND_POOL_CREATE_RESET_COMMAND_BUFFER_BIT;
    VK_CHECK(vkCreateCommandPool(v.device, &cpi, nullptr, &v.commands));
    VkCommandBufferAllocateInfo cba{VK_STRUCTURE_TYPE_COMMAND_BUFFER_ALLOCATE_INFO};
    cba.commandPool = v.commands; cba.level = VK_COMMAND_BUFFER_LEVEL_PRIMARY;
    cba.commandBufferCount = 1;
    VkCommandBuffer cb; VK_CHECK(vkAllocateCommandBuffers(v.device, &cba, &cb));
    VkFenceCreateInfo fci{VK_STRUCTURE_TYPE_FENCE_CREATE_INFO};
    VK_CHECK(vkCreateFence(v.device, &fci, nullptr, &v.fence));
    if (mode == "time") {
        VkQueryPoolCreateInfo qp{VK_STRUCTURE_TYPE_QUERY_POOL_CREATE_INFO};
        qp.queryType = VK_QUERY_TYPE_TIMESTAMP; qp.queryCount = 3;
        VK_CHECK(vkCreateQueryPool(v.device, &qp, nullptr, &v.queries));
    }
    // Counters: every counter the driver lists for this queue family, in one
    // query, replayed once per pass the driver asks for. The counted repetition
    // is the last one, after the warmups.
    std::vector<VkPerformanceCounterKHR> counters;
    std::vector<VkPerformanceCounterDescriptionKHR> counter_descs;
    std::vector<uint32_t> counter_indices;
    uint32_t passes = 1;
    bool profiling_lock = false;
    if (mode == "counters") {
        uint32_t cn = 0;
        VK_CHECK(vkEnumeratePhysicalDeviceQueueFamilyPerformanceQueryCountersKHR(gpu, qi, &cn, nullptr, nullptr));
        require(cn > 0, "the driver lists no performance counters");
        counters.assign(cn, {VK_STRUCTURE_TYPE_PERFORMANCE_COUNTER_KHR});
        counter_descs.assign(cn, {VK_STRUCTURE_TYPE_PERFORMANCE_COUNTER_DESCRIPTION_KHR});
        VK_CHECK(vkEnumeratePhysicalDeviceQueueFamilyPerformanceQueryCountersKHR(
            gpu, qi, &cn, counters.data(), counter_descs.data()));
        for (uint32_t i = 0; i < cn; i++) counter_indices.push_back(i);
        VkQueryPoolPerformanceCreateInfoKHR pci_perf{VK_STRUCTURE_TYPE_QUERY_POOL_PERFORMANCE_CREATE_INFO_KHR};
        pci_perf.queueFamilyIndex = qi; pci_perf.counterIndexCount = cn;
        pci_perf.pCounterIndices = counter_indices.data();
        vkGetPhysicalDeviceQueueFamilyPerformanceQueryPassesKHR(gpu, &pci_perf, &passes);
        require(passes >= 1 && passes <= 64, "implausible performance query pass count");
        VkAcquireProfilingLockInfoKHR lock{VK_STRUCTURE_TYPE_ACQUIRE_PROFILING_LOCK_INFO_KHR};
        lock.timeout = FENCE_NS;
        VK_CHECK(vkAcquireProfilingLockKHR(v.device, &lock)); profiling_lock = true;
        VkQueryPoolCreateInfo qp{VK_STRUCTURE_TYPE_QUERY_POOL_CREATE_INFO}; qp.pNext = &pci_perf;
        qp.queryType = VK_QUERY_TYPE_PERFORMANCE_QUERY_KHR; qp.queryCount = 1;
        VK_CHECK(vkCreateQueryPool(v.device, &qp, nullptr, &v.queries));
    }
    struct LockRelease {
        VkDevice device; bool &held;
        ~LockRelease() { if (held) vkReleaseProfilingLockKHR(device); }
    } lock_release{v.device, profiling_lock};
    std::vector<double> times, preroll_times;
    std::vector<std::array<uint64_t, 2>> windows;
    std::vector<uint32_t> mismatches;
    const uint32_t total_passes = mode == "counters" ? passes : 1;
    // One flag ends both loops: a mismatch must stop the run, not just one pass,
    // or a later clean repetition would become the "last" verdict.
    bool stop = false;
    for (uint32_t r = 0; !stop && r < warmup + repetitions; r++)
    for (uint32_t pass = 0; !stop && pass < (r >= warmup ? total_passes : 1); pass++) {
        // Poison before EVERY dispatch: a dispatch that wrote nothing must not
        // inherit the previous repetition's correct buffer.
        for (uint32_t i = 0; i < count; i++) out[i].fill(std::numeric_limits<float>::quiet_NaN());
        if (clock) std::memset(v.stamps_mapped, 0xff, size_t(stamp_bytes));
        VK_CHECK(vkResetCommandBuffer(cb, 0));
        VkCommandBufferBeginInfo begin{VK_STRUCTURE_TYPE_COMMAND_BUFFER_BEGIN_INFO};
        VK_CHECK(vkBeginCommandBuffer(cb, &begin));
        if (probe_bytes && probe_pattern == "zero" && r == 0 && pass == 0) {
            // Zero the probe once, in the first warmup: kernel_wset.comp adds what
            // it reads, so a probe that is not all +0.0 fails the exact oracle.
            vkCmdFillBuffer(cb, v.probe, 0, VK_WHOLE_SIZE, 0);
            VkMemoryBarrier filled{VK_STRUCTURE_TYPE_MEMORY_BARRIER};
            filled.srcAccessMask = VK_ACCESS_TRANSFER_WRITE_BIT;
            filled.dstAccessMask = VK_ACCESS_SHADER_READ_BIT;
            vkCmdPipelineBarrier(cb, VK_PIPELINE_STAGE_TRANSFER_BIT, VK_PIPELINE_STAGE_COMPUTE_SHADER_BIT,
                                 0, 1, &filled, 0, nullptr, 0, nullptr);
        }
        VkMemoryBarrier host{VK_STRUCTURE_TYPE_MEMORY_BARRIER};
        host.srcAccessMask = VK_ACCESS_HOST_WRITE_BIT;
        host.dstAccessMask = VK_ACCESS_SHADER_READ_BIT | VK_ACCESS_SHADER_WRITE_BIT;
        vkCmdPipelineBarrier(cb, VK_PIPELINE_STAGE_HOST_BIT, VK_PIPELINE_STAGE_COMPUTE_SHADER_BIT,
                             0, 1, &host, 0, nullptr, 0, nullptr);
        vkCmdBindPipeline(cb, VK_PIPELINE_BIND_POINT_COMPUTE, v.pipeline);
        vkCmdBindDescriptorSets(cb, VK_PIPELINE_BIND_POINT_COMPUTE, v.pipeline_layout, 0, 1,
                                &ds, 0, nullptr);
        Push push{control == "partial-write" ? count - 1 : count, iterations};
        vkCmdPushConstants(cb, v.pipeline_layout, VK_SHADER_STAGE_COMPUTE_BIT, 0,
                           sizeof(push), &push);
        bool timed = mode == "time" && r >= warmup;
        bool counted = mode == "counters" && r >= warmup;
        if (timed) {
            vkCmdResetQueryPool(cb, v.queries, 0, 3);
            if (preroll) {
                vkCmdWriteTimestamp(cb, VK_PIPELINE_STAGE_TOP_OF_PIPE_BIT, v.queries, 2);
                for (uint32_t k = 0; k < preroll; k++) {
                    if (k) {
                        VkMemoryBarrier serial{VK_STRUCTURE_TYPE_MEMORY_BARRIER};
                        serial.srcAccessMask = VK_ACCESS_SHADER_WRITE_BIT;
                        serial.dstAccessMask = VK_ACCESS_SHADER_READ_BIT | VK_ACCESS_SHADER_WRITE_BIT;
                        vkCmdPipelineBarrier(cb, VK_PIPELINE_STAGE_COMPUTE_SHADER_BIT,
                                             VK_PIPELINE_STAGE_COMPUTE_SHADER_BIT, 0, 1, &serial,
                                             0, nullptr, 0, nullptr);
                    }
                    vkCmdDispatch(cb, groups, 1, 1);
                }
                // The timed batch starts only after the pre-roll has finished, and the split
                // stamp is BOTTOM_OF_PIPE: written once every earlier command completed (a
                // TOP_OF_PIPE stamp here could land before the pre-roll ends).
                VkMemoryBarrier rolled{VK_STRUCTURE_TYPE_MEMORY_BARRIER};
                rolled.srcAccessMask = VK_ACCESS_SHADER_WRITE_BIT;
                rolled.dstAccessMask = VK_ACCESS_SHADER_READ_BIT | VK_ACCESS_SHADER_WRITE_BIT;
                vkCmdPipelineBarrier(cb, VK_PIPELINE_STAGE_COMPUTE_SHADER_BIT,
                                     VK_PIPELINE_STAGE_COMPUTE_SHADER_BIT, 0, 1, &rolled, 0, nullptr, 0, nullptr);
                vkCmdWriteTimestamp(cb, VK_PIPELINE_STAGE_BOTTOM_OF_PIPE_BIT, v.queries, 0);
            } else {
                vkCmdWriteTimestamp(cb, VK_PIPELINE_STAGE_TOP_OF_PIPE_BIT, v.queries, 0);
            }
        }
        if (counted && pass == 0) vkCmdResetQueryPool(cb, v.queries, 0, 1);
        if (counted) vkCmdBeginQuery(cb, v.queries, 0, 0);
        for (uint32_t k = 0; k < batch; k++) {
            if (k) {
                // Serialize: each dispatch of a batch is one whole kernel, not an
                // overlap of two, so the batch duration is batch x one dispatch.
                VkMemoryBarrier serial{VK_STRUCTURE_TYPE_MEMORY_BARRIER};
                serial.srcAccessMask = VK_ACCESS_SHADER_WRITE_BIT;
                serial.dstAccessMask = VK_ACCESS_SHADER_READ_BIT | VK_ACCESS_SHADER_WRITE_BIT;
                vkCmdPipelineBarrier(cb, VK_PIPELINE_STAGE_COMPUTE_SHADER_BIT,
                                     VK_PIPELINE_STAGE_COMPUTE_SHADER_BIT, 0, 1, &serial,
                                     0, nullptr, 0, nullptr);
            }
            if (control != "zero-work") vkCmdDispatch(cb, groups, 1, 1);
        }
        if (counted) vkCmdEndQuery(cb, v.queries, 0);
        if (timed) vkCmdWriteTimestamp(cb, VK_PIPELINE_STAGE_BOTTOM_OF_PIPE_BIT, v.queries, 1);
        VkMemoryBarrier readback{VK_STRUCTURE_TYPE_MEMORY_BARRIER};
        readback.srcAccessMask = VK_ACCESS_SHADER_WRITE_BIT;
        readback.dstAccessMask = VK_ACCESS_HOST_READ_BIT;
        vkCmdPipelineBarrier(cb, VK_PIPELINE_STAGE_COMPUTE_SHADER_BIT, VK_PIPELINE_STAGE_HOST_BIT,
                             0, 1, &readback, 0, nullptr, 0, nullptr);
        VK_CHECK(vkEndCommandBuffer(cb));
        VK_CHECK(vkResetFences(v.device, 1, &v.fence));
        VkSubmitInfo submit{VK_STRUCTURE_TYPE_SUBMIT_INFO};
        submit.commandBufferCount = 1; submit.pCommandBuffers = &cb;
        VkPerformanceQuerySubmitInfoKHR pass_info{VK_STRUCTURE_TYPE_PERFORMANCE_QUERY_SUBMIT_INFO_KHR};
        pass_info.counterPassIndex = pass;
        if (counted) submit.pNext = &pass_info;
        const uint64_t host_start = monotonic_ns();
        VK_CHECK(vkQueueSubmit(queue, 1, &submit, v.fence));
        VkResult waited = vkWaitForFences(v.device, 1, &v.fence, VK_TRUE, FENCE_NS);
        const uint64_t host_end = monotonic_ns();
        if (waited == VK_TIMEOUT) {
            std::fputs("GPU fence timeout; terminating without destroying in-flight resources\n",
                       stderr);
            std::fflush(stderr); std::_Exit(4);
        }
        checked(waited, "vkWaitForFences");
        // Keep each raw stamp buffer even when output or stamp validation fails.
        if (clock) save(output + ".stamps." + std::to_string(r) + ".bin", v.stamps_mapped, size_t(stamp_bytes));
        if (control == "corrupt-output") {
            if (output_oracle == "float") out[count - 1][0] += 1;
            else {
                uint32_t word;
                std::memcpy(&word, &out[count - 1][0], sizeof(word));
                word ^= 1u;
                std::memcpy(&out[count - 1][0], &word, sizeof(word));
            }
        }
        // One bulk copy out of the mapped buffer, then check cached host memory. The
        // mapping is uncached (write-combined BAR for `vram`, GTT for `host`), and
        // element-wise reads cost 700 ms (vram) / 56 ms (host) per readback of
        // 61,440 elements (quiet_core01_max): host gaps between timed repetitions in
        // which the GPU dropped into deep sleep. Outside the timestamps either way.
        std::memcpy(checked_out.data(), out, size_t(count) * sizeof(Vec));
        uint32_t wrong = 0;
        for (uint32_t i = 0; i < count; i++) {
            bool matches = output_oracle == "float" ? equal(checked_out[i], expected(i, iterations))
                : std::memcmp(checked_out[i].data(), expected_words[i].data(), sizeof(Vec)) == 0;
            if (!matches) wrong++;
        }
        mismatches.push_back(wrong);
        if (wrong) { stop = true; break; }
        if (clock) {
            const auto *words = static_cast<const uint32_t *>(v.stamps_mapped);
            for (uint32_t group = 0; group < groups; ++group)
                for (uint32_t sub = 0; sub < LOCAL_SIZE / wave; ++sub) {
                    const auto *p = words + (group * (LOCAL_SIZE / wave) + sub) * stamp_words;
                    validate_clock_row(p, wave, clock == 2);
                }
        }
        if (timed) {
            uint64_t stamps[3]{};
            const uint32_t used = preroll ? 3 : 2;
            VK_CHECK(vkGetQueryPoolResults(v.device, v.queries, 0, used, sizeof(stamps), stamps,
                                           sizeof(uint64_t), VK_QUERY_RESULT_64_BIT));
            uint64_t mask = bits == 64 ? UINT64_MAX : (uint64_t(1) << bits) - 1;
            double ns = double((stamps[1] - stamps[0]) & mask) * double(period);
            require(std::isfinite(ns) && ns > 0 && ns < double(FENCE_NS), "invalid timestamp delta");
            times.push_back(ns);
            if (preroll) {
                double pre = double((stamps[0] - stamps[2]) & mask) * double(period);
                require(std::isfinite(pre) && pre > 0 && pre < double(FENCE_NS), "invalid pre-roll timestamp delta");
                preroll_times.push_back(pre);
            }
            windows.push_back({host_start, host_end});
        }
    }
    std::ostringstream counter_json;
    if (mode == "counters" && mismatches.back() == 0) {
        std::vector<VkPerformanceCounterResultKHR> results(counters.size());
        VK_CHECK(vkGetQueryPoolResults(v.device, v.queries, 0, 1,
                                       results.size() * sizeof(results[0]), results.data(),
                                       results.size() * sizeof(results[0]), VK_QUERY_RESULT_WAIT_BIT));
        static const char *units[] = {"generic", "percentage", "nanoseconds", "bytes",
                                      "bytes_per_second", "kelvin", "watts", "volts",
                                      "amps", "hertz", "cycles"};
        counter_json << ",\"counter_passes\":" << passes << ",\"counters\":[";
        for (size_t i = 0; i < counters.size(); i++) {
            if (i) counter_json << ',';
            const auto unit = unsigned(counters[i].unit);
            counter_json << "{\"name\":" << quote(counter_descs[i].name)
                         << ",\"category\":" << quote(counter_descs[i].category)
                         << ",\"unit\":" << quote(unit < 11 ? units[unit] : "unknown") << ",\"value\":";
            switch (counters[i].storage) {
            case VK_PERFORMANCE_COUNTER_STORAGE_INT32_KHR: counter_json << results[i].int32; break;
            case VK_PERFORMANCE_COUNTER_STORAGE_INT64_KHR: counter_json << results[i].int64; break;
            case VK_PERFORMANCE_COUNTER_STORAGE_UINT32_KHR: counter_json << results[i].uint32; break;
            case VK_PERFORMANCE_COUNTER_STORAGE_UINT64_KHR: counter_json << results[i].uint64; break;
            case VK_PERFORMANCE_COUNTER_STORAGE_FLOAT32_KHR:
                counter_json << (std::isfinite(results[i].float32) ? results[i].float32 : -1.0f); break;
            case VK_PERFORMANCE_COUNTER_STORAGE_FLOAT64_KHR:
                counter_json << (std::isfinite(results[i].float64) ? results[i].float64 : -1.0); break;
            default: counter_json << "null";
            }
            counter_json << '}';
        }
        counter_json << ']';
    }
    // The readback is saved whether it passed or not: a failure is evidence.
    save(output + ".output.bin", out, size_t(bytes));
    bool ok = mismatches.size() == warmup + repetitions * total_passes && mismatches.back() == 0;
    json << ",\"status\":" << quote(ok ? "ok" : "mismatch")
         << ",\"oracle_kind\":" << quote(output_oracle == "float" ? "exact_integer_closed_form" : "exact_uint32_recurrence")
         << ",\"oracle_passed\":" << (ok ? "true" : "false")
         << ",\"readbacks_checked\":" << mismatches.size() << ",\"mismatched_invocations\":[";
    for (size_t i = 0; i < mismatches.size(); i++) { if (i) json << ','; json << mismatches[i]; }
    json << "],\"reps_ns\":[";
    for (size_t i = 0; i < times.size(); i++) { if (i) json << ','; json << times[i]; }
    json << "]";
    if (preroll) {
        json << ",\"preroll_ns\":[";
        for (size_t i = 0; i < preroll_times.size(); i++) { if (i) json << ','; json << preroll_times[i]; }
        json << "]";
    }
    // Host windows only exist for timed runs, so a qualified (untimed) result
    // keeps exactly its earlier shape.
    if (mode == "time") {
        json << ",\"reps_host_ns\":[";
        for (size_t i = 0; i < windows.size(); i++) {
            if (i) json << ',';
            json << '[' << windows[i][0] << ',' << windows[i][1] << ']';
        }
        json << ']';
    }
    // Placement is reported only off the qualified default, so host-memory output
    // keeps its earlier shape.
    if (memory != "host")
        json << ",\"memory\":" << quote(memory) << ",\"memory_type\":" << memory_type
             << ",\"memory_heap\":" << mp.memoryTypes[memory_type].heapIndex;
    if (probe_bytes) json << ",\"probe_bytes\":" << probe_bytes << ",\"probe_memory_type\":" << probe_memory_type
                          << ",\"probe_memory_heap\":" << mp.memoryTypes[probe_memory_type].heapIndex;
    json << counter_json.str() << "}\n";
    auto text = json.str(); save(output, text.data(), text.size());
    return ok ? 0 : 3;
}
} // namespace
int main(int argc, char **argv) {
    try { return run(argc, argv); }
    catch (const std::exception &e) {
        std::fprintf(stderr, "fma_operand: %s\n", e.what()); return 1;
    }
}
