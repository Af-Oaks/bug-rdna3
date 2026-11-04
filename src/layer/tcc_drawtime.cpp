// VK_LAYER_TCC_drawtime: per-draw / per-dispatch GPU timestamps for replays (T1),
// in-place amplification of one pipeline (T5) and performance counters (T4).
// Plan: docs/plans/JOIN_TOOLING_PLAN.md. Context: src/layer/CONTEXT.md.
//
// Environment (read once at vkCreateInstance):
//   TCC_DRAWTIME_OUT     output directory (required; the layer is a pass-through without it)
//   TCC_DRAWTIME_MODE    timestamps (default) | off  — serial isolation is RADV_DEBUG=syncshaders
//   TCC_DRAWTIME_TOP     first (default): top-of-pipe only at a command buffer's first action;
//                        all: top-of-pipe before every action (span = t1 - t0 per action)
//   TCC_DRAWTIME_FRAMES  "a-b": write only submissions made after a..b presents (the frame a
//                        submission belongs to; apps record command buffers frames ahead, so
//                        recording is instrumented from a-8 on)
//   TCC_COUNTERS         "<group>": performance-counter mode (T4) instead of timestamps: one
//                        VK_KHR_performance_query query per primary command buffer, or per action
//                        with TCC_COUNTERS_SCOPE=draw; counters are split into groups that need one
//                        pass each (meta counters.json), and one replay records one group
//   TCC_COUNTERS_PIPELINES "<hash>,<hash>": with scope draw, only actions of these pipelines
//   TCC_AMPLIFY          "<driver pipeline hash hex>:<K>": re-issue that pipeline's draws and
//                        dispatches K times in place (timestamps cover all K)
// Outputs in TCC_DRAWTIME_OUT: meta.json, pipelines.jsonl (one row per pipeline: layer id,
// kind, driver pipeline hash and per-executable statistics), events.bin (one 104-byte record per
// instrumented draw/dispatch/trace: frame, submission, command buffer, sequence, kind,
// pipeline id, parameters, begin/end ticks).
#include <vulkan/vk_layer.h>
#include <vulkan/vulkan.h>

#include <sys/stat.h>

#include <atomic>
#include <cinttypes>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <deque>
#include <initializer_list>
#include <memory>
#include <mutex>
#include <shared_mutex>
#include <string>
#include <unordered_map>
#include <vector>

#define EXPORT extern "C" __attribute__((visibility("default")))

namespace {

constexpr uint32_t kPoolQueries = 4096;
constexpr uint32_t kNoQuery = 0xffffffffu;
constexpr uint32_t kPerfPoolQueries = 256;
const char *kLayerName = "VK_LAYER_TCC_drawtime";

void *key(const void *dispatchable) { return *(void *const *)dispatchable; }

struct Config {
    std::string out;
    bool timestamps = true;
    bool top_all = false;   // TCC_DRAWTIME_TOP=all: top-of-pipe per action; else only the first per command buffer
    int64_t frame_lo = -1, frame_hi = -1;
    uint64_t amplify_hash = 0;
    uint32_t amplify_k = 1;
    bool isa = false;       // TCC_DRAWTIME_ISA=1: also capture each executable's assembly (isa/<id>.txt)
    int counters_group = -1;      // TCC_COUNTERS=<group>: counter mode (timestamps off)
    bool counters_draw = false;   // TCC_COUNTERS_SCOPE=draw
    std::vector<uint64_t> counters_pipelines;   // TCC_COUNTERS_PIPELINES (scope draw filter)
};

struct Writer {
    std::mutex m;
    FILE *events = nullptr, *pipelines = nullptr, *counters = nullptr;
    ~Writer() {
        if (events) fclose(events);
        if (pipelines) fclose(pipelines);
        if (counters) fclose(counters);
    }
};

Config g_cfg;
Writer g_out;
std::atomic<uint64_t> g_frame{0}, g_submit{0}, g_cb_id{0}, g_pipe_id{0};

// Call counters per hook (written to calls.json at exit): where the layer's CPU time can go.
enum Counter { C_DRAW, C_DISPATCH, C_BIND, C_BEGIN, C_RESET_CB, C_RESET_POOL, C_SUBMIT, C_PRESENT, C_ALLOC,
               C_FREE, C_PIPELINES, C_EXECUTE, C_GDPA, C_GIPA, C_COUNT };
const char *kCounterNames[] = {"draw", "dispatch", "bind", "begin", "reset_cb", "reset_pool", "submit", "present",
                               "alloc", "free", "create_pipelines", "execute", "get_device_proc_addr", "get_instance_proc_addr"};
std::atomic<uint64_t> g_calls[C_COUNT];
inline void count(Counter c) { g_calls[c].fetch_add(1, std::memory_order_relaxed); }

struct InstanceData {
    VkInstance instance;
    PFN_vkGetInstanceProcAddr gipa;
    PFN_vkDestroyInstance DestroyInstance;
    PFN_vkGetPhysicalDeviceProperties GetPhysicalDeviceProperties;
    PFN_vkGetPhysicalDeviceQueueFamilyProperties GetPhysicalDeviceQueueFamilyProperties;
    PFN_vkEnumerateDeviceExtensionProperties EnumerateDeviceExtensionProperties;
    PFN_vkEnumeratePhysicalDeviceQueueFamilyPerformanceQueryCountersKHR EnumeratePerfCounters = nullptr;
    PFN_vkGetPhysicalDeviceQueueFamilyPerformanceQueryPassesKHR GetPerfPasses = nullptr;
};

struct Event {
    uint32_t kind;          // index into kKinds
    uint64_t pipeline;      // layer pipeline id (0 = none bound)
    uint32_t p[4];          // vertex/index count, instance count, group counts...
    uint32_t pool;          // pool index within the command buffer
    uint32_t qt, qb;        // top-of-pipe query (kNoQuery when not written) and bottom-of-pipe query
    uint32_t repeats;       // amplification factor applied (1 = none)
    uint64_t secondary = 0; // layer cb id of an executed secondary (kind = execute)
};

// Event kinds (Event::kind) in order: meta.json "kinds".

struct DeviceData;

struct CmdState {
    DeviceData *dev = nullptr;
    VkCommandBuffer cb = VK_NULL_HANDLE;
    VkCommandPool pool_owner = VK_NULL_HANDLE;
    uint64_t id = 0;
    bool primary = true;
    bool instrument = false;     // decided at begin (frame range)
    uint64_t recorded_frame = 0;
    uint64_t bound_gfx = 0, bound_compute = 0, bound_rt = 0;          // layer pipeline ids
    uint64_t hash_gfx = 0, hash_compute = 0, hash_rt = 0;            // their driver hashes (counter filter)
    uint32_t reps_gfx = 1, reps_compute = 1, reps_rt = 1;            // amplification per bind point
    std::vector<VkQueryPool> pools;
    uint32_t next_query = 0;
    std::vector<Event> events;
    // counter mode: one performance query per command buffer or per action
    struct PerfEvent { uint32_t scope; uint64_t pipeline; uint32_t seq; uint32_t pool, q; };
    bool counting = false;
    std::vector<PerfEvent> perf;
    std::vector<VkQueryPool> perf_pools;
    uint32_t perf_next = 0;
    bool cb_query_open = false;
    // pending readback: set at submit, cleared when read
    std::atomic<bool> pending{false};   // read lock-free by reset_state
    uint64_t submit_seq = 0, submit_frame = 0;
    uint32_t submit_queue = 0;   // layer queue index (order of first submission)
};

struct PipelineInfo {
    uint64_t id;
    uint64_t driver_hash;
};

struct DeviceData {
    VkDevice device;
    InstanceData *inst;
    PFN_vkGetDeviceProcAddr gdpa;
    bool exec_props = false;
    double period_ns = 1.0;
    uint64_t ts_mask = ~0ull;
#define DEV_FN(name) PFN_vk##name name = nullptr;
    DEV_FN(DestroyDevice) DEV_FN(CreateGraphicsPipelines) DEV_FN(CreateComputePipelines)
    DEV_FN(CreateRayTracingPipelinesKHR) DEV_FN(AllocateCommandBuffers) DEV_FN(FreeCommandBuffers)
    DEV_FN(BeginCommandBuffer) DEV_FN(ResetCommandBuffer) DEV_FN(ResetCommandPool)
    DEV_FN(DestroyCommandPool) DEV_FN(CmdBindPipeline) DEV_FN(CmdDraw) DEV_FN(CmdDrawIndexed)
    DEV_FN(CmdDrawIndirect) DEV_FN(CmdDrawIndexedIndirect) DEV_FN(CmdDrawIndirectCount)
    DEV_FN(CmdDrawIndexedIndirectCount) DEV_FN(CmdDrawMeshTasksEXT) DEV_FN(CmdDispatch)
    DEV_FN(CmdDispatchBase) DEV_FN(CmdDispatchIndirect) DEV_FN(CmdTraceRaysKHR)
    DEV_FN(CmdExecuteCommands) DEV_FN(QueueSubmit) DEV_FN(QueueSubmit2) DEV_FN(QueuePresentKHR)
    DEV_FN(CmdWriteTimestamp) DEV_FN(CreateQueryPool) DEV_FN(DestroyQueryPool)
    DEV_FN(ResetQueryPool) DEV_FN(GetQueryPoolResults) DEV_FN(DeviceWaitIdle)
    DEV_FN(GetPipelineExecutablePropertiesKHR) DEV_FN(GetPipelineExecutableStatisticsKHR)
    DEV_FN(GetPipelineExecutableInternalRepresentationsKHR)
    DEV_FN(CmdBeginQuery) DEV_FN(CmdEndQuery) DEV_FN(EndCommandBuffer)
    DEV_FN(GetDeviceQueue) DEV_FN(GetDeviceQueue2) DEV_FN(CreateCommandPool)
    DEV_FN(AcquireProfilingLockKHR) DEV_FN(ReleaseProfilingLockKHR)
#undef DEV_FN
    PFN_vkQueueSubmit2 QueueSubmit2KHR = nullptr;
    PFN_vkCmdDrawIndirectCount CmdDrawIndirectCountKHR = nullptr;
    PFN_vkCmdDrawIndexedIndirectCount CmdDrawIndexedIndirectCountKHR = nullptr;
    PFN_vkCmdDispatchBase CmdDispatchBaseKHR = nullptr;

    std::mutex m;
    std::unordered_map<VkCommandBuffer, std::unique_ptr<CmdState>> cbs;
    std::unordered_map<VkCommandPool, std::vector<CmdState *>> by_pool;   // ResetCommandPool runs per frame
    std::shared_mutex pipes_m;                         // read-mostly: binds read, creation writes
    std::unordered_map<uint64_t, PipelineInfo> pipes;  // VkPipeline handle value -> info
    std::unordered_map<VkQueue, uint32_t> queues;
    // counter mode
    bool counters = false, profiling_lock = false;
    uint32_t perf_family = 0;
    std::vector<uint32_t> perf_indices;                      // counters of the selected group
    std::vector<VkPerformanceCounterStorageKHR> perf_storage;
    // RADV accepts performance-query passes only on the general queue: track queue and pool families.
    std::unordered_map<VkQueue, uint32_t> queue_family;
    std::unordered_map<VkCommandPool, uint32_t> pool_family;
};

std::mutex g_map_m;
std::unordered_map<void *, std::unique_ptr<InstanceData>> g_instances;
std::unordered_map<void *, std::unique_ptr<DeviceData>> g_devices;

InstanceData *instance_of(const void *h) {
    std::lock_guard<std::mutex> l(g_map_m);
    auto it = g_instances.find(key(h));
    return it == g_instances.end() ? nullptr : it->second.get();
}
// Hot-path lookups (every draw, bind and submit) go through a per-thread cache of the last
// device and command buffer, invalidated by g_gen when a device or command buffer goes away.
std::atomic<uint64_t> g_gen{1};
struct LookupCache {
    uint64_t gen = 0;
    void *dkey = nullptr;
    DeviceData *dev = nullptr;
    VkCommandBuffer cb = VK_NULL_HANDLE;
    CmdState *cmd = nullptr;
};
thread_local LookupCache t_cache;

DeviceData *device_of(const void *h) {
    void *k = key(h);
    uint64_t gen = g_gen.load(std::memory_order_acquire);
    if (t_cache.gen == gen && t_cache.dkey == k && t_cache.dev) return t_cache.dev;
    DeviceData *d;
    {
        std::lock_guard<std::mutex> l(g_map_m);
        auto it = g_devices.find(k);
        d = it == g_devices.end() ? nullptr : it->second.get();
    }
    if (t_cache.gen != gen) { t_cache.cb = VK_NULL_HANDLE; t_cache.cmd = nullptr; }
    t_cache.gen = gen; t_cache.dkey = k; t_cache.dev = d;
    return d;
}

void flush_output_at_exit() {
    if (!g_cfg.out.empty()) {
        if (FILE *f = fopen((g_cfg.out + "/calls.json").c_str(), "w")) {
            fputc('{', f);
            for (int i = 0; i < C_COUNT; i++) fprintf(f, "%s\"%s\":%" PRIu64, i ? "," : "", kCounterNames[i], g_calls[i].load());
            fputs("}\n", f);
            fclose(f);
        }
    }
    std::lock_guard<std::mutex> l(g_out.m);
    if (g_out.events) fflush(g_out.events);
    if (g_out.pipelines) fflush(g_out.pipelines);
    if (g_out.counters) fflush(g_out.counters);
}

void read_config() {
    const char *out = getenv("TCC_DRAWTIME_OUT");
    if (!out || !*out) return;
    g_cfg.out = out;
    const char *mode = getenv("TCC_DRAWTIME_MODE");
    g_cfg.timestamps = !(mode && !strcmp(mode, "off"));
    const char *top = getenv("TCC_DRAWTIME_TOP");
    g_cfg.top_all = top && !strcmp(top, "all");
    const char *isa = getenv("TCC_DRAWTIME_ISA");
    g_cfg.isa = isa && !strcmp(isa, "1");
    if (const char *f = getenv("TCC_DRAWTIME_FRAMES")) {
        long long a = -1, b = -1;
        if (sscanf(f, "%lld-%lld", &a, &b) == 2) { g_cfg.frame_lo = a; g_cfg.frame_hi = b; }
    }
    if (const char *cg = getenv("TCC_COUNTERS")) {
        g_cfg.counters_group = atoi(cg);
        g_cfg.timestamps = false;                       // counter mode replaces timestamps
        const char *sc = getenv("TCC_COUNTERS_SCOPE");
        g_cfg.counters_draw = sc && !strcmp(sc, "draw");
        if (const char *pl = getenv("TCC_COUNTERS_PIPELINES")) {
            std::string list = pl;
            size_t at = 0;
            while (at < list.size()) {
                size_t comma = list.find(',', at);
                std::string tok = list.substr(at, comma == std::string::npos ? std::string::npos : comma - at);
                if (!tok.empty()) g_cfg.counters_pipelines.push_back(strtoull(tok.c_str(), nullptr, 16));
                if (comma == std::string::npos) break;
                at = comma + 1;
            }
        }
    }
    if (const char *a = getenv("TCC_AMPLIFY")) {
        unsigned long long h = 0; unsigned k = 1;
        if (sscanf(a, "%llx:%u", &h, &k) == 2 && k >= 1) { g_cfg.amplify_hash = h; g_cfg.amplify_k = k; }
    }
    static bool registered = false;
    if (!registered) { registered = true; atexit([] { flush_output_at_exit(); }); }
    std::lock_guard<std::mutex> l(g_out.m);
    if (!g_out.events) {
        g_out.events = fopen((g_cfg.out + "/events.bin").c_str(), "wb");
        if (g_cfg.isa) mkdir((g_cfg.out + "/isa").c_str(), 0755);
        if (g_cfg.counters_group >= 0) g_out.counters = fopen((g_cfg.out + "/counters.jsonl").c_str(), "w");
        g_out.pipelines = fopen((g_cfg.out + "/pipelines.jsonl").c_str(), "w");
        if (!g_out.events || !g_out.pipelines) {
            fprintf(stderr, "%s: cannot write to %s; disabled\n", kLayerName, g_cfg.out.c_str());
            g_cfg.out.clear();
        }
    }
}

bool active() { return !g_cfg.out.empty(); }

// ---------------------------------------------------------------- pipelines ------------

void json_escape(std::string &o, const char *s) {
    for (; *s; ++s) {
        if (*s == '"' || *s == '\\') { o += '\\'; o += *s; }
        else if ((unsigned char)*s < 0x20) { char b[8]; snprintf(b, sizeof b, "\\u%04x", *s); o += b; }
        else o += *s;
    }
}

// `isa`: the pipelines were created with CAPTURE_INTERNAL_REPRESENTATIONS (querying them otherwise
// is invalid and crashed RADV on AC6's ray-tracing pipeline, 2026-11-04).
void record_pipelines(DeviceData *d, const char *kind, uint32_t n, const VkPipeline *pipes, bool isa = false) {
    count(C_PIPELINES);
    for (uint32_t i = 0; i < n; i++) {
        if (pipes[i] == VK_NULL_HANDLE) continue;
        PipelineInfo info{++g_pipe_id, 0};
        std::string row = "{\"id\":" + std::to_string(info.id) + ",\"frame\":" + std::to_string(g_frame.load()) +
                          ",\"kind\":\"" + kind + "\",\"handle\":\"";
        char hb[32]; snprintf(hb, sizeof hb, "%" PRIx64, (uint64_t)pipes[i]); row += hb; row += "\",\"executables\":[";
        if (d->exec_props) {
            VkPipelineInfoKHR pi{VK_STRUCTURE_TYPE_PIPELINE_INFO_KHR, nullptr, pipes[i]};
            uint32_t ne = 0;
            if (d->GetPipelineExecutablePropertiesKHR(d->device, &pi, &ne, nullptr) == VK_SUCCESS && ne) {
                std::vector<VkPipelineExecutablePropertiesKHR> ex(ne, {VK_STRUCTURE_TYPE_PIPELINE_EXECUTABLE_PROPERTIES_KHR});
                d->GetPipelineExecutablePropertiesKHR(d->device, &pi, &ne, ex.data());
                for (uint32_t e = 0; e < ne; e++) {
                    if (e) row += ',';
                    char eb[96]; snprintf(eb, sizeof eb, "{\"stages\":%u,\"subgroup\":%u,\"name\":\"", ex[e].stages, ex[e].subgroupSize);
                    row += eb; json_escape(row, ex[e].name); row += "\",\"stats\":{";
                    VkPipelineExecutableInfoKHR xi{VK_STRUCTURE_TYPE_PIPELINE_EXECUTABLE_INFO_KHR, nullptr, pipes[i], e};
                    uint32_t ns = 0;
                    d->GetPipelineExecutableStatisticsKHR(d->device, &xi, &ns, nullptr);
                    std::vector<VkPipelineExecutableStatisticKHR> st(ns, {VK_STRUCTURE_TYPE_PIPELINE_EXECUTABLE_STATISTIC_KHR});
                    if (ns) d->GetPipelineExecutableStatisticsKHR(d->device, &xi, &ns, st.data());
                    for (uint32_t s = 0; s < ns; s++) {
                        if (s) row += ',';
                        row += '"'; json_escape(row, st[s].name); row += "\":";
                        char vb[48];
                        switch (st[s].format) {
                        case VK_PIPELINE_EXECUTABLE_STATISTIC_FORMAT_BOOL32_KHR: snprintf(vb, sizeof vb, "%s", st[s].value.b32 ? "true" : "false"); break;
                        case VK_PIPELINE_EXECUTABLE_STATISTIC_FORMAT_INT64_KHR: snprintf(vb, sizeof vb, "%" PRId64, st[s].value.i64); break;
                        case VK_PIPELINE_EXECUTABLE_STATISTIC_FORMAT_UINT64_KHR: snprintf(vb, sizeof vb, "%" PRIu64, st[s].value.u64); break;
                        default: snprintf(vb, sizeof vb, "%.17g", st[s].value.f64); break;
                        }
                        row += vb;
                        if (!strcmp(st[s].name, "Driver pipeline hash")) info.driver_hash = st[s].value.u64;
                    }
                    row += "}}";
                    if (isa && d->GetPipelineExecutableInternalRepresentationsKHR) {
                        // ACO's "Assembly" representation (disassembly with encodings) -> isa/<id>_<exe>.txt.
                        uint32_t nr = 0;
                        d->GetPipelineExecutableInternalRepresentationsKHR(d->device, &xi, &nr, nullptr);
                        std::vector<VkPipelineExecutableInternalRepresentationKHR> reps(nr, {VK_STRUCTURE_TYPE_PIPELINE_EXECUTABLE_INTERNAL_REPRESENTATION_KHR});
                        if (nr) d->GetPipelineExecutableInternalRepresentationsKHR(d->device, &xi, &nr, reps.data());   // sizes
                        std::vector<std::vector<char>> bufs(nr);
                        for (uint32_t k = 0; k < nr; k++) { bufs[k].assign(reps[k].dataSize + 1, 0); reps[k].pData = bufs[k].data(); }
                        if (nr) d->GetPipelineExecutableInternalRepresentationsKHR(d->device, &xi, &nr, reps.data());   // text
                        for (uint32_t k = 0; k < nr; k++) {
                            if (strcmp(reps[k].name, "Assembly") || !reps[k].isText) continue;
                            std::string path = g_cfg.out + "/isa/" + std::to_string(info.id) + "_" + std::to_string(e) + ".txt";
                            if (FILE *f = fopen(path.c_str(), "w")) {
                                fprintf(f, "### pipeline %" PRIu64 " executable %u stages %u subgroup %u\n", info.id, e, ex[e].stages, ex[e].subgroupSize);
                                fputs(bufs[k].data(), f);
                                fclose(f);
                            }
                        }
                    }
                }
            }
        }
        char db[48]; snprintf(db, sizeof db, "],\"driver_hash\":\"%016" PRIx64 "\"}\n", info.driver_hash);
        row += db;
        {
            std::unique_lock<std::shared_mutex> l(d->pipes_m);
            d->pipes[(uint64_t)pipes[i]] = info;
        }
        std::lock_guard<std::mutex> l(g_out.m);
        fputs(row.c_str(), g_out.pipelines);
    }
}

// Ray-tracing pipelines get statistics only: capturing internal representations changes them and
// a replay's recorded shader-group handles then fail (VK_ERROR_INVALID_OPAQUE_CAPTURE_ADDRESS, AC6).
template <typename CI>
std::vector<CI> with_statistics(uint32_t n, const CI *infos, bool want_isa = true) {
    std::vector<CI> copy(infos, infos + n);
    for (auto &ci : copy) {
        // VkPipelineCreateFlags2CreateInfo in pNext replaces `flags`: patch it there too.
        for (auto *p = (VkBaseOutStructure *)ci.pNext; p; p = p->pNext)
            if (p->sType == VK_STRUCTURE_TYPE_PIPELINE_CREATE_FLAGS_2_CREATE_INFO)
                ((VkPipelineCreateFlags2CreateInfo *)p)->flags |= VK_PIPELINE_CREATE_2_CAPTURE_STATISTICS_BIT_KHR |
                    (g_cfg.isa && want_isa ? VK_PIPELINE_CREATE_2_CAPTURE_INTERNAL_REPRESENTATIONS_BIT_KHR : 0);
        ci.flags |= VK_PIPELINE_CREATE_CAPTURE_STATISTICS_BIT_KHR |
                    (g_cfg.isa && want_isa ? VK_PIPELINE_CREATE_CAPTURE_INTERNAL_REPRESENTATIONS_BIT_KHR : 0);
    }
    return copy;
}

VKAPI_ATTR VkResult VKAPI_CALL CreateGraphicsPipelines(VkDevice device, VkPipelineCache cache, uint32_t n,
                                                       const VkGraphicsPipelineCreateInfo *ci, const VkAllocationCallbacks *a, VkPipeline *out) {
    DeviceData *d = device_of(device);
    if (!active() || !d->exec_props) {
        VkResult r = d->CreateGraphicsPipelines(device, cache, n, ci, a, out);
        if (active() && r >= 0) record_pipelines(d, "graphics", n, out);
        return r;
    }
    auto copy = with_statistics(n, ci);
    VkResult r = d->CreateGraphicsPipelines(device, cache, n, copy.data(), a, out);
    if (r >= 0) record_pipelines(d, "graphics", n, out, g_cfg.isa);
    return r;
}

VKAPI_ATTR VkResult VKAPI_CALL CreateComputePipelines(VkDevice device, VkPipelineCache cache, uint32_t n,
                                                      const VkComputePipelineCreateInfo *ci, const VkAllocationCallbacks *a, VkPipeline *out) {
    DeviceData *d = device_of(device);
    if (!active() || !d->exec_props) {
        VkResult r = d->CreateComputePipelines(device, cache, n, ci, a, out);
        if (active() && r >= 0) record_pipelines(d, "compute", n, out);
        return r;
    }
    auto copy = with_statistics(n, ci);
    VkResult r = d->CreateComputePipelines(device, cache, n, copy.data(), a, out);
    if (r >= 0) record_pipelines(d, "compute", n, out, g_cfg.isa);
    return r;
}

VKAPI_ATTR VkResult VKAPI_CALL CreateRayTracingPipelinesKHR(VkDevice device, VkDeferredOperationKHR op, VkPipelineCache cache, uint32_t n,
                                                            const VkRayTracingPipelineCreateInfoKHR *ci, const VkAllocationCallbacks *a, VkPipeline *out) {
    DeviceData *d = device_of(device);
    // Deferred creation completes later; statistics are read only for immediate creation.
    if (!active() || !d->exec_props || op != VK_NULL_HANDLE) {
        VkResult r = d->CreateRayTracingPipelinesKHR(device, op, cache, n, ci, a, out);
        if (active() && r == VK_SUCCESS) record_pipelines(d, "ray_tracing", n, out);
        return r;
    }
    auto copy = with_statistics(n, ci, false);
    VkResult r = d->CreateRayTracingPipelinesKHR(device, op, cache, n, copy.data(), a, out);
    if (r == VK_SUCCESS) record_pipelines(d, "ray_tracing", n, out);
    return r;
}

// ------------------------------------------------------------ command buffers ------------

CmdState *cmd_of(DeviceData *d, VkCommandBuffer cb) {
    uint64_t gen = g_gen.load(std::memory_order_acquire);
    if (t_cache.gen == gen && t_cache.cb == cb && t_cache.cmd && t_cache.cmd->dev == d) return t_cache.cmd;
    CmdState *c;
    {
        std::lock_guard<std::mutex> l(d->m);
        auto it = d->cbs.find(cb);
        c = it == d->cbs.end() ? nullptr : it->second.get();
    }
    if (t_cache.gen != gen) { t_cache.dkey = nullptr; t_cache.dev = nullptr; }
    t_cache.gen = gen; t_cache.cb = cb; t_cache.cmd = c;
    return c;
}

void write_events(CmdState *c, uint64_t parent_cb, uint64_t submit_seq, uint64_t frame);
void read_secondaries(CmdState *primary, uint64_t submit_seq, uint64_t frame);
std::mutex g_pending_m;
std::deque<CmdState *> g_pending;   // submitted, not yet read (submission order)

// Read a submitted command buffer's timestamps and clear it. Called before the app re-records,
// resets or frees it — by then its execution has completed (Vulkan: not pending), so the
// queries are available — and by collect() once its queries report availability. No fences
// and no extra submissions: the layer adds no queue work besides the timestamps.
void readback_locked(CmdState *c) {   // g_pending_m held
    if (!c || !c->pending) return;
    write_events(c, 0, c->submit_seq, c->submit_frame);
    read_secondaries(c, c->submit_seq, c->submit_frame);
    c->pending = false;
}
void readback(CmdState *c) {
    std::lock_guard<std::mutex> l(g_pending_m);
    readback_locked(c);
    if (!c || c->primary) return;
    // A secondary about to be reset or freed: read every pending primary that executed it first.
    for (CmdState *pc : g_pending) {
        if (!pc->pending) continue;
        for (const Event &e : pc->events)
            if (e.secondary == c->id) { readback_locked(pc); break; }
    }
}

void write_events(CmdState *c, uint64_t parent_cb, uint64_t submit_seq, uint64_t frame, uint32_t queue);
void write_events(CmdState *c, uint64_t parent_cb, uint64_t submit_seq, uint64_t frame) {
    write_events(c, parent_cb, submit_seq, frame, c->submit_queue);
}
// One binary record per event (little-endian, Python struct "<9Q8I"; meta.json "event_record"):
// frame, submit, cb, parent, seq, pipeline, secondary, t0, t1, queue, kind, p[4], repeats, pad.
// Binary + one query readback per pool keep the per-present cost small (JSON per event cost
// ~5% of a replay frame, 2026-11-04).
struct Record {
    uint64_t frame, submit, cb, parent, seq, pipeline, secondary, t0, t1;
    uint32_t queue, kind, p[4], repeats, pad;
};
static_assert(sizeof(Record) == 104, "record layout");

void write_events(CmdState *c, uint64_t parent_cb, uint64_t submit_seq, uint64_t frame, uint32_t queue) {
    DeviceData *d = c->dev;
    std::vector<uint32_t> used(c->pools.size(), 0);
    for (const Event &e : c->events)
        if (e.kind != 10) {
            if (e.qb + 1 > used[e.pool]) used[e.pool] = e.qb + 1;
            if (e.qt != kNoQuery && e.qt + 1 > used[e.pool]) used[e.pool] = e.qt + 1;
        }
    std::vector<std::vector<uint64_t>> ticks(c->pools.size());
    for (size_t p = 0; p < used.size(); p++) {
        if (!used[p]) continue;
        ticks[p].assign(used[p], 0);
        if (d->GetQueryPoolResults(d->device, c->pools[p], 0, used[p], used[p] * 8, ticks[p].data(), 8,
                                   VK_QUERY_RESULT_64_BIT | VK_QUERY_RESULT_WAIT_BIT) != VK_SUCCESS)
            std::fill(ticks[p].begin(), ticks[p].end(), 0);
    }
    std::vector<Record> recs(c->events.size());
    for (size_t i = 0; i < c->events.size(); i++) {
        const Event &e = c->events[i];
        Record &r = recs[i];
        r = Record{frame, submit_seq, c->id, parent_cb, i, e.pipeline, e.secondary, 0, 0,
                   queue, e.kind, {e.p[0], e.p[1], e.p[2], e.p[3]}, e.repeats, 0};
        if (e.kind != 10) {
            r.t0 = e.qt == kNoQuery ? 0 : ticks[e.pool][e.qt] & d->ts_mask;   // 0: no top-of-pipe written
            r.t1 = ticks[e.pool][e.qb] & d->ts_mask;
        }
    }
    std::lock_guard<std::mutex> l(g_out.m);
    fwrite(recs.data(), sizeof(Record), recs.size(), g_out.events);   // flushed at each present and at exit
    if (!c->perf.empty() && g_out.counters) {
        const size_t nc = d->perf_indices.size();
        std::vector<VkPerformanceCounterResultKHR> res(nc);
        std::string buf;
        for (const CmdState::PerfEvent &e : c->perf) {
            VkResult r = d->GetQueryPoolResults(d->device, c->perf_pools[e.pool], e.q, 1, nc * sizeof(res[0]), res.data(),
                                                nc * sizeof(res[0]), VK_QUERY_RESULT_WAIT_BIT);
            char head[256];
            snprintf(head, sizeof head, "{\"frame\":%" PRIu64 ",\"queue\":%u,\"submit\":%" PRIu64 ",\"cb\":%" PRIu64
                     ",\"parent\":%" PRIu64 ",\"scope\":\"%s\",\"seq\":%u,\"pipeline\":%" PRIu64 ",\"ok\":%s,\"values\":[",
                     frame, queue, submit_seq, c->id, parent_cb, e.scope ? "draw" : "command_buffer", e.seq, e.pipeline,
                     r == VK_SUCCESS ? "true" : "false");
            buf += head;
            for (size_t k = 0; k < nc; k++) {
                char v[48];
                switch (d->perf_storage[k]) {
                case VK_PERFORMANCE_COUNTER_STORAGE_INT32_KHR: snprintf(v, sizeof v, "%d", res[k].int32); break;
                case VK_PERFORMANCE_COUNTER_STORAGE_INT64_KHR: snprintf(v, sizeof v, "%" PRId64, res[k].int64); break;
                case VK_PERFORMANCE_COUNTER_STORAGE_UINT32_KHR: snprintf(v, sizeof v, "%u", res[k].uint32); break;
                case VK_PERFORMANCE_COUNTER_STORAGE_UINT64_KHR: snprintf(v, sizeof v, "%" PRIu64, res[k].uint64); break;
                case VK_PERFORMANCE_COUNTER_STORAGE_FLOAT32_KHR: snprintf(v, sizeof v, "%.9g", (double)res[k].float32); break;
                default: snprintf(v, sizeof v, "%.17g", res[k].float64); break;
                }
                buf += (k ? "," : "");
                buf += (r == VK_SUCCESS && strcmp(v, "nan") && strcmp(v, "-nan") && strcmp(v, "inf")) ? v : "null";
            }
            buf += "]}\n";
        }
        fputs(buf.c_str(), g_out.counters);
    }
}

void reset_state(CmdState *c) {
    // Nothing recorded, nothing pending: a pool reset touches every buffer of the pool each frame.
    if (c->events.empty() && c->perf.empty() && !c->pending && !c->bound_gfx && !c->bound_compute && !c->bound_rt &&
        c->primary) return;
    readback(c);
    c->events.clear();
    c->next_query = 0;
    if (!c->perf_pools.empty()) {
        for (VkQueryPool p : c->perf_pools) c->dev->ResetQueryPool(c->dev->device, p, 0, kPerfPoolQueries);
        c->perf.clear();
        c->perf_next = 0;
    }
    c->cb_query_open = false;
    c->bound_gfx = c->bound_compute = c->bound_rt = 0;
    c->reps_gfx = c->reps_compute = c->reps_rt = 1;
    for (VkQueryPool p : c->pools) c->dev->ResetQueryPool(c->dev->device, p, 0, kPoolQueries);
}

constexpr int64_t kRecordAhead = 8;   // frames an app may record before submitting

bool want_frame(uint64_t f) {          // submission frame
    return g_cfg.frame_lo < 0 || ((int64_t)f >= g_cfg.frame_lo && (int64_t)f <= g_cfg.frame_hi);
}
bool want_recording(uint64_t f) {      // recording frame: may be submitted up to kRecordAhead later
    return g_cfg.frame_lo < 0 || ((int64_t)f >= g_cfg.frame_lo - kRecordAhead && (int64_t)f <= g_cfg.frame_hi);
}

// `n` consecutive queries in the current pool; a new pool when full.
bool alloc_queries(CmdState *c, uint32_t n, uint32_t *pool, uint32_t *q0) {
    if (c->pools.empty() || c->next_query + n > kPoolQueries) {
        size_t want = c->pools.empty() ? 0 : (c->next_query + n > kPoolQueries ? c->pools.size() : c->pools.size() - 1);
        if (want >= c->pools.size()) {
            VkQueryPoolCreateInfo qi{VK_STRUCTURE_TYPE_QUERY_POOL_CREATE_INFO};
            qi.queryType = VK_QUERY_TYPE_TIMESTAMP; qi.queryCount = kPoolQueries;
            VkQueryPool p;
            if (c->dev->CreateQueryPool(c->dev->device, &qi, nullptr, &p) != VK_SUCCESS) return false;
            c->dev->ResetQueryPool(c->dev->device, p, 0, kPoolQueries);
            c->pools.push_back(p);
        }
        c->next_query = 0;
    }
    *pool = (uint32_t)c->pools.size() - 1;
    *q0 = c->next_query;
    c->next_query += n;
    return true;
}

VKAPI_ATTR VkResult VKAPI_CALL AllocateCommandBuffers(VkDevice device, const VkCommandBufferAllocateInfo *ai, VkCommandBuffer *out) {
    count(C_ALLOC);
    DeviceData *d = device_of(device);
    VkResult r = d->AllocateCommandBuffers(device, ai, out);
    if (r == VK_SUCCESS && active()) {
        std::lock_guard<std::mutex> l(d->m);
        for (uint32_t i = 0; i < ai->commandBufferCount; i++) {
            auto c = std::make_unique<CmdState>();
            c->dev = d; c->cb = out[i]; c->pool_owner = ai->commandPool; c->id = ++g_cb_id;
            c->primary = ai->level == VK_COMMAND_BUFFER_LEVEL_PRIMARY;
            d->by_pool[ai->commandPool].push_back(c.get());
            d->cbs[out[i]] = std::move(c);
        }
    }
    return r;
}

void drop_cb(DeviceData *d, VkCommandBuffer cb) {
    // Read first, while it is still findable (a primary read now may need this secondary).
    if (CmdState *live = cmd_of(d, cb)) readback(live);
    std::unique_ptr<CmdState> c;
    {
        std::lock_guard<std::mutex> l(d->m);
        auto it = d->cbs.find(cb);
        if (it == d->cbs.end()) return;
        c = std::move(it->second);
        d->cbs.erase(it);
        auto &v = d->by_pool[c->pool_owner];
        for (size_t i = 0; i < v.size(); i++) if (v[i] == c.get()) { v[i] = v.back(); v.pop_back(); break; }
        if (v.empty()) d->by_pool.erase(c->pool_owner);
    }
    g_gen.fetch_add(1, std::memory_order_acq_rel);   // invalidate per-thread lookup caches
    {
        // Its pending entry goes too.
        std::lock_guard<std::mutex> l(g_pending_m);
        for (auto it = g_pending.begin(); it != g_pending.end();) it = *it == c.get() ? g_pending.erase(it) : it + 1;
    }
    for (VkQueryPool p : c->pools) d->DestroyQueryPool(d->device, p, nullptr);
    for (VkQueryPool p : c->perf_pools) d->DestroyQueryPool(d->device, p, nullptr);
}

VKAPI_ATTR void VKAPI_CALL FreeCommandBuffers(VkDevice device, VkCommandPool pool, uint32_t n, const VkCommandBuffer *cbs) {
    count(C_FREE);
    DeviceData *d = device_of(device);
    if (active()) for (uint32_t i = 0; i < n; i++) if (cbs[i]) drop_cb(d, cbs[i]);
    d->FreeCommandBuffers(device, pool, n, cbs);
}

std::vector<CmdState *> cbs_of_pool(DeviceData *d, VkCommandPool pool) {
    std::lock_guard<std::mutex> l(d->m);
    auto it = d->by_pool.find(pool);
    return it == d->by_pool.end() ? std::vector<CmdState *>{} : it->second;
}

VKAPI_ATTR void VKAPI_CALL DestroyCommandPool(VkDevice device, VkCommandPool pool, const VkAllocationCallbacks *a) {
    DeviceData *d = device_of(device);
    if (active()) {
        std::vector<VkCommandBuffer> v;
        for (CmdState *c : cbs_of_pool(d, pool)) v.push_back(c->cb);
        for (VkCommandBuffer cb : v) drop_cb(d, cb);
    }
    d->DestroyCommandPool(device, pool, a);
}

VKAPI_ATTR VkResult VKAPI_CALL ResetCommandPool(VkDevice device, VkCommandPool pool, VkCommandPoolResetFlags f) {
    count(C_RESET_POOL);
    DeviceData *d = device_of(device);
    if (active()) for (CmdState *c : cbs_of_pool(d, pool)) reset_state(c);
    return d->ResetCommandPool(device, pool, f);
}

VKAPI_ATTR VkResult VKAPI_CALL ResetCommandBuffer(VkCommandBuffer cb, VkCommandBufferResetFlags f) {
    count(C_RESET_CB);
    DeviceData *d = device_of(cb);
    if (active()) if (CmdState *c = cmd_of(d, cb)) reset_state(c);
    return d->ResetCommandBuffer(cb, f);
}

// One performance query of the selected counter group (pools of 256, host-reset).
bool alloc_perf(CmdState *c, uint32_t *pool, uint32_t *q) {
    DeviceData *d = c->dev;
    if (c->perf_pools.empty() || c->perf_next >= kPerfPoolQueries) {
        VkQueryPoolPerformanceCreateInfoKHR pci{VK_STRUCTURE_TYPE_QUERY_POOL_PERFORMANCE_CREATE_INFO_KHR};
        pci.queueFamilyIndex = d->perf_family;
        pci.counterIndexCount = (uint32_t)d->perf_indices.size();
        pci.pCounterIndices = d->perf_indices.data();
        VkQueryPoolCreateInfo qi{VK_STRUCTURE_TYPE_QUERY_POOL_CREATE_INFO};
        qi.pNext = &pci; qi.queryType = VK_QUERY_TYPE_PERFORMANCE_QUERY_KHR; qi.queryCount = kPerfPoolQueries;
        VkQueryPool p;
        if (d->CreateQueryPool(d->device, &qi, nullptr, &p) != VK_SUCCESS) return false;
        d->ResetQueryPool(d->device, p, 0, kPerfPoolQueries);
        c->perf_pools.push_back(p);
        c->perf_next = 0;
    }
    *pool = (uint32_t)c->perf_pools.size() - 1;
    *q = c->perf_next++;
    return true;
}

VKAPI_ATTR void VKAPI_CALL GetDeviceQueue(VkDevice device, uint32_t family, uint32_t index, VkQueue *q) {
    DeviceData *d = device_of(device);
    d->GetDeviceQueue(device, family, index, q);
    std::lock_guard<std::mutex> l(d->m);
    d->queue_family[*q] = family;
}
VKAPI_ATTR void VKAPI_CALL GetDeviceQueue2(VkDevice device, const VkDeviceQueueInfo2 *qi, VkQueue *q) {
    DeviceData *d = device_of(device);
    d->GetDeviceQueue2(device, qi, q);
    std::lock_guard<std::mutex> l(d->m);
    d->queue_family[*q] = qi->queueFamilyIndex;
}
VKAPI_ATTR VkResult VKAPI_CALL CreateCommandPool(VkDevice device, const VkCommandPoolCreateInfo *ci, const VkAllocationCallbacks *a, VkCommandPool *pool) {
    DeviceData *d = device_of(device);
    VkResult r = d->CreateCommandPool(device, ci, a, pool);
    if (r == VK_SUCCESS) {
        std::lock_guard<std::mutex> l(d->m);
        d->pool_family[*pool] = ci->queueFamilyIndex;
    }
    return r;
}
bool counter_family(DeviceData *d, VkCommandPool pool) {
    std::lock_guard<std::mutex> l(d->m);
    auto it = d->pool_family.find(pool);
    return it != d->pool_family.end() && it->second == d->perf_family;
}
bool counter_queue(DeviceData *d, VkQueue q) {
    std::lock_guard<std::mutex> l(d->m);
    auto it = d->queue_family.find(q);
    return it != d->queue_family.end() && it->second == d->perf_family;
}

VKAPI_ATTR VkResult VKAPI_CALL EndCommandBuffer(VkCommandBuffer cb) {
    DeviceData *d = device_of(cb);
    if (active()) if (CmdState *c = cmd_of(d, cb)) if (c->cb_query_open) {
        const CmdState::PerfEvent &e = c->perf.back();
        d->CmdEndQuery(cb, c->perf_pools[e.pool], e.q);
        c->cb_query_open = false;
    }
    return d->EndCommandBuffer(cb);
}

VKAPI_ATTR VkResult VKAPI_CALL BeginCommandBuffer(VkCommandBuffer cb, const VkCommandBufferBeginInfo *bi) {
    count(C_BEGIN);
    DeviceData *d = device_of(cb);
    if (active()) if (CmdState *c = cmd_of(d, cb)) {
        reset_state(c);
        c->recorded_frame = g_frame.load();
        c->instrument = g_cfg.timestamps && want_recording(c->recorded_frame);
        c->counting = d->counters && want_recording(c->recorded_frame) && counter_family(d, c->pool_owner);
    }
    VkResult r = d->BeginCommandBuffer(cb, bi);
    if (r == VK_SUCCESS && active() && d->counters && !g_cfg.counters_draw) {
        CmdState *c = cmd_of(d, cb);
        uint32_t pool, q;
        // Command-buffer scope: one query over the whole primary (secondaries are counted inside it).
        if (c && c->counting && c->primary && alloc_perf(c, &pool, &q)) {
            d->CmdBeginQuery(cb, c->perf_pools[pool], q, 0);
            c->perf.push_back({0, 0, 0, pool, q});
            c->cb_query_open = true;
        }
    }
    return r;
}

VKAPI_ATTR void VKAPI_CALL CmdBindPipeline(VkCommandBuffer cb, VkPipelineBindPoint bp, VkPipeline p) {
    count(C_BIND);
    DeviceData *d = device_of(cb);
    if (active()) if (CmdState *c = cmd_of(d, cb)) {
        uint64_t id = 0, hash = 0;
        {
            std::shared_lock<std::shared_mutex> l(d->pipes_m);
            auto it = d->pipes.find((uint64_t)p);
            if (it != d->pipes.end()) { id = it->second.id; hash = it->second.driver_hash; }
        }
        uint32_t reps = g_cfg.amplify_hash && hash == g_cfg.amplify_hash ? g_cfg.amplify_k : 1;
        if (bp == VK_PIPELINE_BIND_POINT_GRAPHICS) { c->bound_gfx = id; c->reps_gfx = reps; c->hash_gfx = hash; }
        else if (bp == VK_PIPELINE_BIND_POINT_COMPUTE) { c->bound_compute = id; c->reps_compute = reps; c->hash_compute = hash; }
        else { c->bound_rt = id; c->reps_rt = reps; c->hash_rt = hash; }
    }
    d->CmdBindPipeline(cb, bp, p);
}

// Wrap one action: TOP_OF_PIPE timestamp, the action (repeated for amplification), BOTTOM_OF_PIPE.
template <typename F>
void instrumented(VkCommandBuffer cb, uint32_t kind, int bind, std::initializer_list<uint32_t> params, F &&call) {
    count(bind == 1 ? C_DISPATCH : C_DRAW);
    DeviceData *d = device_of(cb);
    CmdState *c = active() ? cmd_of(d, cb) : nullptr;
    uint64_t pipe = 0;
    uint32_t reps = 1;
    if (c) {
        pipe = bind == 0 ? c->bound_gfx : bind == 1 ? c->bound_compute : c->bound_rt;
        reps = bind == 0 ? c->reps_gfx : bind == 1 ? c->reps_compute : c->reps_rt;
    }
    // Top-of-pipe for every action (TCC_DRAWTIME_TOP=all, serial mode) or only for the first action
    // of a command buffer: bottom-of-pipe ends are ordered per queue, so a later action's start is
    // the previous end (gaps inside a command buffer then fall to the next action). Each timestamp
    // costs driver CPU time; one per action halves it (replay overhead, 2026-11-04).
    bool top = c && (g_cfg.top_all || c->events.empty());
    uint32_t pool = 0, q0 = 0;
    bool ts = c && c->instrument && alloc_queries(c, top ? 2 : 1, &pool, &q0);
    if (ts && top) d->CmdWriteTimestamp(cb, VK_PIPELINE_STAGE_TOP_OF_PIPE_BIT, c->pools[pool], q0);
    // Counter mode, action scope: a query around the action (optionally only listed pipelines).
    bool pq = false;
    uint32_t ppool = 0, pqi = 0;
    if (c && c->counting && g_cfg.counters_draw) {
        uint64_t h = bind == 0 ? c->hash_gfx : bind == 1 ? c->hash_compute : c->hash_rt;
        bool want = g_cfg.counters_pipelines.empty();
        for (uint64_t x : g_cfg.counters_pipelines) want |= x == h;
        if (want && alloc_perf(c, &ppool, &pqi)) {
            d->CmdBeginQuery(cb, c->perf_pools[ppool], pqi, 0);
            pq = true;
        }
    }
    for (uint32_t r = 0; r < reps; r++) call(d);
    if (pq) {
        d->CmdEndQuery(cb, c->perf_pools[ppool], pqi);
        c->perf.push_back({1, pipe, (uint32_t)c->perf.size(), ppool, pqi});
    }
    if (ts) {
        uint32_t qb = top ? q0 + 1 : q0;
        d->CmdWriteTimestamp(cb, VK_PIPELINE_STAGE_BOTTOM_OF_PIPE_BIT, c->pools[pool], qb);
        Event e{kind, pipe, {0, 0, 0, 0}, pool, top ? q0 : kNoQuery, qb, reps, 0};
        size_t i = 0;
        for (uint32_t v : params) if (i < 4) e.p[i++] = v;
        c->events.push_back(e);
    }
}

VKAPI_ATTR void VKAPI_CALL CmdDraw(VkCommandBuffer cb, uint32_t vc, uint32_t ic, uint32_t fv, uint32_t fi) {
    instrumented(cb, 0, 0, {vc, ic}, [&](DeviceData *d) { d->CmdDraw(cb, vc, ic, fv, fi); });
}
VKAPI_ATTR void VKAPI_CALL CmdDrawIndexed(VkCommandBuffer cb, uint32_t xc, uint32_t ic, uint32_t fx, int32_t vo, uint32_t fi) {
    instrumented(cb, 1, 0, {xc, ic}, [&](DeviceData *d) { d->CmdDrawIndexed(cb, xc, ic, fx, vo, fi); });
}
VKAPI_ATTR void VKAPI_CALL CmdDrawIndirect(VkCommandBuffer cb, VkBuffer b, VkDeviceSize o, uint32_t n, uint32_t s) {
    instrumented(cb, 2, 0, {n}, [&](DeviceData *d) { d->CmdDrawIndirect(cb, b, o, n, s); });
}
VKAPI_ATTR void VKAPI_CALL CmdDrawIndexedIndirect(VkCommandBuffer cb, VkBuffer b, VkDeviceSize o, uint32_t n, uint32_t s) {
    instrumented(cb, 3, 0, {n}, [&](DeviceData *d) { d->CmdDrawIndexedIndirect(cb, b, o, n, s); });
}
VKAPI_ATTR void VKAPI_CALL CmdDrawIndirectCount(VkCommandBuffer cb, VkBuffer b, VkDeviceSize o, VkBuffer cbuf, VkDeviceSize co, uint32_t mx, uint32_t s) {
    instrumented(cb, 4, 0, {mx}, [&](DeviceData *d) { d->CmdDrawIndirectCount(cb, b, o, cbuf, co, mx, s); });
}
VKAPI_ATTR void VKAPI_CALL CmdDrawIndirectCountKHR(VkCommandBuffer cb, VkBuffer b, VkDeviceSize o, VkBuffer cbuf, VkDeviceSize co, uint32_t mx, uint32_t s) {
    instrumented(cb, 4, 0, {mx}, [&](DeviceData *d) { d->CmdDrawIndirectCountKHR(cb, b, o, cbuf, co, mx, s); });
}
VKAPI_ATTR void VKAPI_CALL CmdDrawIndexedIndirectCount(VkCommandBuffer cb, VkBuffer b, VkDeviceSize o, VkBuffer cbuf, VkDeviceSize co, uint32_t mx, uint32_t s) {
    instrumented(cb, 5, 0, {mx}, [&](DeviceData *d) { d->CmdDrawIndexedIndirectCount(cb, b, o, cbuf, co, mx, s); });
}
VKAPI_ATTR void VKAPI_CALL CmdDrawIndexedIndirectCountKHR(VkCommandBuffer cb, VkBuffer b, VkDeviceSize o, VkBuffer cbuf, VkDeviceSize co, uint32_t mx, uint32_t s) {
    instrumented(cb, 5, 0, {mx}, [&](DeviceData *d) { d->CmdDrawIndexedIndirectCountKHR(cb, b, o, cbuf, co, mx, s); });
}
VKAPI_ATTR void VKAPI_CALL CmdDrawMeshTasksEXT(VkCommandBuffer cb, uint32_t x, uint32_t y, uint32_t z) {
    instrumented(cb, 11, 0, {x, y, z}, [&](DeviceData *d) { d->CmdDrawMeshTasksEXT(cb, x, y, z); });
}
VKAPI_ATTR void VKAPI_CALL CmdDispatch(VkCommandBuffer cb, uint32_t x, uint32_t y, uint32_t z) {
    instrumented(cb, 6, 1, {x, y, z}, [&](DeviceData *d) { d->CmdDispatch(cb, x, y, z); });
}
VKAPI_ATTR void VKAPI_CALL CmdDispatchBase(VkCommandBuffer cb, uint32_t bx, uint32_t by, uint32_t bz, uint32_t x, uint32_t y, uint32_t z) {
    instrumented(cb, 7, 1, {x, y, z}, [&](DeviceData *d) { d->CmdDispatchBase(cb, bx, by, bz, x, y, z); });
}
VKAPI_ATTR void VKAPI_CALL CmdDispatchBaseKHR(VkCommandBuffer cb, uint32_t bx, uint32_t by, uint32_t bz, uint32_t x, uint32_t y, uint32_t z) {
    instrumented(cb, 7, 1, {x, y, z}, [&](DeviceData *d) { d->CmdDispatchBaseKHR(cb, bx, by, bz, x, y, z); });
}
VKAPI_ATTR void VKAPI_CALL CmdDispatchIndirect(VkCommandBuffer cb, VkBuffer b, VkDeviceSize o) {
    instrumented(cb, 8, 1, {}, [&](DeviceData *d) { d->CmdDispatchIndirect(cb, b, o); });
}
VKAPI_ATTR void VKAPI_CALL CmdTraceRaysKHR(VkCommandBuffer cb, const VkStridedDeviceAddressRegionKHR *rg, const VkStridedDeviceAddressRegionKHR *ms,
                                           const VkStridedDeviceAddressRegionKHR *ht, const VkStridedDeviceAddressRegionKHR *cl, uint32_t w, uint32_t h, uint32_t dp) {
    instrumented(cb, 9, 2, {w, h, dp}, [&](DeviceData *d) { d->CmdTraceRaysKHR(cb, rg, ms, ht, cl, w, h, dp); });
}

VKAPI_ATTR void VKAPI_CALL CmdExecuteCommands(VkCommandBuffer cb, uint32_t n, const VkCommandBuffer *sec) {
    count(C_EXECUTE);
    DeviceData *d = device_of(cb);
    if (active()) if (CmdState *c = cmd_of(d, cb)) if (c->instrument)
        for (uint32_t i = 0; i < n; i++)
            if (CmdState *s = cmd_of(d, sec[i])) {
                Event e{10, 0, {0, 0, 0, 0}, 0, kNoQuery, kNoQuery, 1, s->id};
                c->events.push_back(e);
            }
    d->CmdExecuteCommands(cb, n, sec);
}

// ------------------------------------------------------------------- queues --------------

// True when every timestamp the command buffer (and the secondaries it executed) wrote is available.
bool queries_ready(CmdState *c) {
    std::vector<uint32_t> used(c->pools.size(), 0);
    for (const Event &e : c->events) {
        if (e.kind == 10) {
            CmdState *s = nullptr;
            {
                std::lock_guard<std::mutex> l(c->dev->m);
                for (auto &kv : c->dev->cbs) if (kv.second->id == e.secondary) { s = kv.second.get(); break; }
            }
            if (s && !queries_ready(s)) return false;
            continue;
        }
        if (e.qb + 1 > used[e.pool]) used[e.pool] = e.qb + 1;
        if (e.qt != kNoQuery && e.qt + 1 > used[e.pool]) used[e.pool] = e.qt + 1;
    }
    std::vector<uint64_t> buf;
    for (size_t p = 0; p < used.size(); p++) {
        if (!used[p]) continue;
        buf.resize(2 * used[p]);
        VkResult r = c->dev->GetQueryPoolResults(c->dev->device, c->pools[p], 0, used[p], buf.size() * 8, buf.data(),
                                                 16, VK_QUERY_RESULT_64_BIT | VK_QUERY_RESULT_WITH_AVAILABILITY_BIT);
        if (r != VK_SUCCESS) return false;
    }
    return true;
}

// Secondaries executed by a primary are read with it: their events carry the primary as parent.
void read_secondaries(CmdState *primary, uint64_t submit_seq, uint64_t frame) {
    for (const Event &e : primary->events) {
        if (!e.secondary) continue;
        CmdState *s = nullptr;
        {
            std::lock_guard<std::mutex> l(primary->dev->m);
            for (auto &kv : primary->dev->cbs) if (kv.second->id == e.secondary) { s = kv.second.get(); break; }
        }
        if (s) write_events(s, primary->id, submit_seq, frame, primary->submit_queue);
    }
}


void flush_output() {
    std::lock_guard<std::mutex> l(g_out.m);
    if (g_out.events) fflush(g_out.events);
    if (g_out.pipelines) fflush(g_out.pipelines);
    if (g_out.counters) fflush(g_out.counters);
}

// Read every pending command buffer whose timestamps are available (all of them when `wait`).
void collect(bool wait) {
    {
        std::lock_guard<std::mutex> l(g_pending_m);
        for (auto it = g_pending.begin(); it != g_pending.end();) {
            CmdState *c = *it;
            if (c->pending && (wait || queries_ready(c))) {
                readback_locked(c);
                it = g_pending.erase(it);
            } else if (!c->pending) {
                it = g_pending.erase(it);
            } else {
                ++it;
            }
        }
    }
    flush_output();
}

void after_submit(DeviceData *d, VkQueue q, const std::vector<VkCommandBuffer> &cbs) {
    uint64_t frame = g_frame.load();
    if (!want_frame(frame)) return;
    std::vector<CmdState *> mine;
    for (VkCommandBuffer cb : cbs) if (CmdState *c = cmd_of(d, cb))
        if ((c->instrument && !c->events.empty()) || (c->counting && !c->perf.empty())) mine.push_back(c);
    if (mine.empty()) return;
    uint64_t seq = ++g_submit;
    uint32_t qi;
    {
        std::lock_guard<std::mutex> ld(d->m);
        auto it = d->queues.find(q);
        if (it != d->queues.end()) qi = it->second;
        else { qi = (uint32_t)d->queues.size(); d->queues[q] = qi; }
    }
    std::lock_guard<std::mutex> l(g_pending_m);
    for (CmdState *c : mine) {
        c->pending = true; c->submit_seq = seq; c->submit_frame = frame; c->submit_queue = qi;
        g_pending.push_back(c);
    }
}

// A command buffer submitted again before its results were read: read the earlier run first.
void before_submit(DeviceData *d, const std::vector<VkCommandBuffer> &cbs) {
    bool any = false;
    for (VkCommandBuffer cb : cbs) if (CmdState *c = cmd_of(d, cb)) any |= c->pending;
    if (any) collect(true);
}

VKAPI_ATTR VkResult VKAPI_CALL QueueSubmit(VkQueue q, uint32_t n, const VkSubmitInfo *si, VkFence fence) {
    count(C_SUBMIT);
    DeviceData *d = device_of(q);
    if (!active()) return d->QueueSubmit(q, n, si, fence);
    std::vector<VkCommandBuffer> cbs;
    for (uint32_t i = 0; i < n; i++) for (uint32_t j = 0; j < si[i].commandBufferCount; j++) cbs.push_back(si[i].pCommandBuffers[j]);
    before_submit(d, cbs);
    VkResult r;
    if (d->counters && counter_queue(d, q)) {
        // Performance queries need the counter pass of every submission (one pass per group).
        std::vector<VkSubmitInfo> copy(si, si + n);
        std::vector<VkPerformanceQuerySubmitInfoKHR> pass(n, {VK_STRUCTURE_TYPE_PERFORMANCE_QUERY_SUBMIT_INFO_KHR});
        for (uint32_t i = 0; i < n; i++) { pass[i].counterPassIndex = 0; pass[i].pNext = copy[i].pNext; copy[i].pNext = &pass[i]; }
        r = d->QueueSubmit(q, n, copy.data(), fence);
    } else {
        r = d->QueueSubmit(q, n, si, fence);
    }
    if (r == VK_SUCCESS) after_submit(d, q, cbs);
    return r;
}

VkResult submit2(DeviceData *d, PFN_vkQueueSubmit2 fn, VkQueue q, uint32_t n, const VkSubmitInfo2 *si, VkFence fence) {
    count(C_SUBMIT);
    if (!active()) return fn(q, n, si, fence);
    std::vector<VkCommandBuffer> cbs;
    for (uint32_t i = 0; i < n; i++) for (uint32_t j = 0; j < si[i].commandBufferInfoCount; j++) cbs.push_back(si[i].pCommandBufferInfos[j].commandBuffer);
    before_submit(d, cbs);
    VkResult r;
    if (d->counters && counter_queue(d, q)) {
        std::vector<VkSubmitInfo2> copy(si, si + n);
        std::vector<VkPerformanceQuerySubmitInfoKHR> pass(n, {VK_STRUCTURE_TYPE_PERFORMANCE_QUERY_SUBMIT_INFO_KHR});
        for (uint32_t i = 0; i < n; i++) { pass[i].counterPassIndex = 0; pass[i].pNext = (void *)copy[i].pNext; copy[i].pNext = &pass[i]; }
        r = fn(q, n, copy.data(), fence);
    } else {
        r = fn(q, n, si, fence);
    }
    if (r == VK_SUCCESS) after_submit(d, q, cbs);
    return r;
}
VKAPI_ATTR VkResult VKAPI_CALL QueueSubmit2(VkQueue q, uint32_t n, const VkSubmitInfo2 *si, VkFence f) {
    DeviceData *d = device_of(q); return submit2(d, d->QueueSubmit2, q, n, si, f);
}
VKAPI_ATTR VkResult VKAPI_CALL QueueSubmit2KHR(VkQueue q, uint32_t n, const VkSubmitInfo2 *si, VkFence f) {
    DeviceData *d = device_of(q); return submit2(d, d->QueueSubmit2KHR, q, n, si, f);
}

VKAPI_ATTR VkResult VKAPI_CALL QueuePresentKHR(VkQueue q, const VkPresentInfoKHR *pi) {
    count(C_PRESENT);
    DeviceData *d = device_of(q);
    VkResult r = d->QueuePresentKHR(q, pi);
    if (active()) { g_frame++; collect(d->counters); }   // performance queries cannot be polled: wait
    return r;
}

// ------------------------------------------------------------- instance / device -------

VkLayerInstanceCreateInfo *instance_chain(const VkInstanceCreateInfo *ci) {
    auto *p = (VkLayerInstanceCreateInfo *)ci->pNext;
    while (p && !(p->sType == VK_STRUCTURE_TYPE_LOADER_INSTANCE_CREATE_INFO && p->function == VK_LAYER_LINK_INFO))
        p = (VkLayerInstanceCreateInfo *)p->pNext;
    return p;
}
VkLayerDeviceCreateInfo *device_chain(const VkDeviceCreateInfo *ci) {
    auto *p = (VkLayerDeviceCreateInfo *)ci->pNext;
    while (p && !(p->sType == VK_STRUCTURE_TYPE_LOADER_DEVICE_CREATE_INFO && p->function == VK_LAYER_LINK_INFO))
        p = (VkLayerDeviceCreateInfo *)p->pNext;
    return p;
}

VKAPI_ATTR VkResult VKAPI_CALL CreateInstance(const VkInstanceCreateInfo *ci, const VkAllocationCallbacks *a, VkInstance *out) {
    VkLayerInstanceCreateInfo *chain = instance_chain(ci);
    if (!chain) return VK_ERROR_INITIALIZATION_FAILED;
    PFN_vkGetInstanceProcAddr gipa = chain->u.pLayerInfo->pfnNextGetInstanceProcAddr;
    chain->u.pLayerInfo = chain->u.pLayerInfo->pNext;
    auto create = (PFN_vkCreateInstance)gipa(VK_NULL_HANDLE, "vkCreateInstance");
    VkResult r = create(ci, a, out);
    if (r != VK_SUCCESS) return r;
    read_config();
    auto id = std::make_unique<InstanceData>();
    id->instance = *out; id->gipa = gipa;
    id->DestroyInstance = (PFN_vkDestroyInstance)gipa(*out, "vkDestroyInstance");
    id->GetPhysicalDeviceProperties = (PFN_vkGetPhysicalDeviceProperties)gipa(*out, "vkGetPhysicalDeviceProperties");
    id->GetPhysicalDeviceQueueFamilyProperties = (PFN_vkGetPhysicalDeviceQueueFamilyProperties)gipa(*out, "vkGetPhysicalDeviceQueueFamilyProperties");
    id->EnumerateDeviceExtensionProperties = (PFN_vkEnumerateDeviceExtensionProperties)gipa(*out, "vkEnumerateDeviceExtensionProperties");
    id->EnumeratePerfCounters = (PFN_vkEnumeratePhysicalDeviceQueueFamilyPerformanceQueryCountersKHR)gipa(
        *out, "vkEnumeratePhysicalDeviceQueueFamilyPerformanceQueryCountersKHR");
    id->GetPerfPasses = (PFN_vkGetPhysicalDeviceQueueFamilyPerformanceQueryPassesKHR)gipa(
        *out, "vkGetPhysicalDeviceQueueFamilyPerformanceQueryPassesKHR");
    std::lock_guard<std::mutex> l(g_map_m);
    g_instances[key(*out)] = std::move(id);
    return r;
}

VKAPI_ATTR void VKAPI_CALL DestroyInstance(VkInstance inst, const VkAllocationCallbacks *a) {
    InstanceData *id = instance_of(inst);
    PFN_vkDestroyInstance fn = id->DestroyInstance;
    {
        std::lock_guard<std::mutex> l(g_map_m);
        g_instances.erase(key(inst));
    }
    fn(inst, a);
}

bool has_extension(InstanceData *id, VkPhysicalDevice pd, const char *name) {
    uint32_t n = 0;
    id->EnumerateDeviceExtensionProperties(pd, nullptr, &n, nullptr);
    std::vector<VkExtensionProperties> v(n);
    id->EnumerateDeviceExtensionProperties(pd, nullptr, &n, v.data());
    for (auto &e : v) if (!strcmp(e.extensionName, name)) return true;
    return false;
}

void write_meta(DeviceData *d, VkPhysicalDevice pd) {
    VkPhysicalDeviceProperties p;
    d->inst->GetPhysicalDeviceProperties(pd, &p);
    FILE *f = fopen((g_cfg.out + "/meta.json").c_str(), "w");
    if (!f) return;
    std::string name; json_escape(name, p.deviceName);
    fprintf(f, "{\"layer\":\"%s\",\"layer_version\":1,\"device\":\"%s\",\"driver_version\":%u,\"api_version\":%u,"
               "\"timestamp_period_ns\":%.9g,\"timestamp_mask\":\"%016" PRIx64 "\",\"timestamps\":%s,"
               "\"frames\":\"%lld-%lld\",\"amplify_hash\":\"%016" PRIx64 "\",\"amplify_k\":%u,\"executable_properties\":%s,"
               "\"top\":\"%s\",\"radv_debug\":\"%s\",\"event_record\":\"<9Q8I\",\"event_fields\":\"frame,submit,cb,parent,seq,pipeline,secondary,t0,t1,queue,kind,p0,p1,p2,p3,repeats,pad\","
               "\"kinds\":\"draw,draw_indexed,draw_indirect,draw_indexed_indirect,draw_indirect_count,draw_indexed_indirect_count,dispatch,dispatch_base,dispatch_indirect,trace_rays,execute_commands,draw_mesh\"}\n",
            kLayerName, name.c_str(), p.driverVersion, p.apiVersion, d->period_ns, d->ts_mask, g_cfg.timestamps ? "true" : "false",
            (long long)g_cfg.frame_lo, (long long)g_cfg.frame_hi, g_cfg.amplify_hash, g_cfg.amplify_k, d->exec_props ? "true" : "false",
            g_cfg.top_all ? "all" : "first", getenv("RADV_DEBUG") ? getenv("RADV_DEBUG") : "");
    fclose(f);
}

// Counter mode: enumerate the queue family's counters, split them greedily into groups that need ONE
// pass each (a replay submits every command buffer once, so a multi-pass query could never complete),
// select TCC_COUNTERS=<group>, take the profiling lock, and describe everything in counters.json.
void setup_counters(DeviceData *d, VkPhysicalDevice pd, const VkDeviceCreateInfo *ci) {
    InstanceData *id = d->inst;
    uint32_t family = ci->queueCreateInfoCount ? ci->pQueueCreateInfos[0].queueFamilyIndex : 0;
    uint32_t n = 0;
    id->EnumeratePerfCounters(pd, family, &n, nullptr, nullptr);
    std::vector<VkPerformanceCounterKHR> cs(n, {VK_STRUCTURE_TYPE_PERFORMANCE_COUNTER_KHR});
    std::vector<VkPerformanceCounterDescriptionKHR> ds(n, {VK_STRUCTURE_TYPE_PERFORMANCE_COUNTER_DESCRIPTION_KHR});
    if (n) id->EnumeratePerfCounters(pd, family, &n, cs.data(), ds.data());
    auto passes = [&](const std::vector<uint32_t> &idx) {
        VkQueryPoolPerformanceCreateInfoKHR pci{VK_STRUCTURE_TYPE_QUERY_POOL_PERFORMANCE_CREATE_INFO_KHR};
        pci.queueFamilyIndex = family; pci.counterIndexCount = (uint32_t)idx.size(); pci.pCounterIndices = idx.data();
        uint32_t np = 0;
        id->GetPerfPasses(pd, &pci, &np);
        return np;
    };
    std::vector<std::vector<uint32_t>> groups;
    for (uint32_t i = 0; i < n; i++) {
        bool placed = false;
        for (auto &g : groups) {
            g.push_back(i);
            if (passes(g) == 1) { placed = true; break; }
            g.pop_back();
        }
        if (!placed) groups.push_back({i});
    }
    std::string js = "{\"queue_family\":" + std::to_string(family) + ",\"counters\":[";
    static const char *units[] = {"generic", "percentage", "nanoseconds", "bytes", "bytes_per_second", "kelvin",
                                  "watts", "volts", "amps", "hertz", "cycles"};
    for (uint32_t i = 0; i < n; i++) {
        if (i) js += ',';
        js += "{\"index\":" + std::to_string(i) + ",\"name\":\""; json_escape(js, ds[i].name);
        js += "\",\"category\":\""; json_escape(js, ds[i].category);
        js += "\",\"description\":\""; json_escape(js, ds[i].description);
        js += std::string("\",\"unit\":\"") + (cs[i].unit < 11 ? units[cs[i].unit] : "unknown") +
              "\",\"storage\":" + std::to_string(cs[i].storage) + "}";
    }
    js += "],\"groups\":[";
    for (size_t g = 0; g < groups.size(); g++) {
        if (g) js += ',';
        js += '[';
        for (size_t k = 0; k < groups[g].size(); k++) js += (k ? "," : "") + std::to_string(groups[g][k]);
        js += ']';
    }
    int sel = g_cfg.counters_group;
    js += "],\"selected_group\":" + std::to_string(sel) + ",\"scope\":\"" + (g_cfg.counters_draw ? "draw" : "command_buffer") + "\"}\n";
    if (FILE *f = fopen((g_cfg.out + "/counters.json").c_str(), "w")) { fputs(js.c_str(), f); fclose(f); }
    if (sel < 0 || sel >= (int)groups.size()) {
        fprintf(stderr, "%s: TCC_COUNTERS group %d does not exist (%zu groups); counters off\n", kLayerName, sel, groups.size());
        return;
    }
    VkAcquireProfilingLockInfoKHR lock{VK_STRUCTURE_TYPE_ACQUIRE_PROFILING_LOCK_INFO_KHR};
    lock.timeout = UINT64_MAX;
    if (d->AcquireProfilingLockKHR(d->device, &lock) != VK_SUCCESS) {
        fprintf(stderr, "%s: profiling lock not acquired; counters off\n", kLayerName);
        return;
    }
    d->profiling_lock = true;
    d->counters = true;
    d->perf_family = family;
    d->perf_indices = groups[sel];
    for (uint32_t i : d->perf_indices) d->perf_storage.push_back(cs[i].storage);
}

VKAPI_ATTR VkResult VKAPI_CALL CreateDevice(VkPhysicalDevice pd, const VkDeviceCreateInfo *ci, const VkAllocationCallbacks *a, VkDevice *out) {
    VkLayerDeviceCreateInfo *chain = device_chain(ci);
    if (!chain) return VK_ERROR_INITIALIZATION_FAILED;
    PFN_vkGetInstanceProcAddr gipa = chain->u.pLayerInfo->pfnNextGetInstanceProcAddr;
    PFN_vkGetDeviceProcAddr gdpa = chain->u.pLayerInfo->pfnNextGetDeviceProcAddr;
    chain->u.pLayerInfo = chain->u.pLayerInfo->pNext;
    InstanceData *id = instance_of(pd);
    auto create = (PFN_vkCreateDevice)gipa(id->instance, "vkCreateDevice");

    // Enable host query reset and pipeline executable statistics (copies; the app's structs are untouched
    // except an existing feature struct in its chain, whose flag is set in place).
    VkDeviceCreateInfo dci = *ci;
    std::vector<const char *> exts(ci->ppEnabledExtensionNames, ci->ppEnabledExtensionNames + ci->enabledExtensionCount);
    bool exec_props = active() && has_extension(id, pd, VK_KHR_PIPELINE_EXECUTABLE_PROPERTIES_EXTENSION_NAME);
    VkPhysicalDevicePipelineExecutablePropertiesFeaturesKHR pef{VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_PIPELINE_EXECUTABLE_PROPERTIES_FEATURES_KHR};
    VkPhysicalDeviceHostQueryResetFeatures hqr{VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_HOST_QUERY_RESET_FEATURES};
    VkPhysicalDevicePerformanceQueryFeaturesKHR pqf{VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_PERFORMANCE_QUERY_FEATURES_KHR};
    bool counters = active() && g_cfg.counters_group >= 0 && id->EnumeratePerfCounters && id->GetPerfPasses &&
                    has_extension(id, pd, VK_KHR_PERFORMANCE_QUERY_EXTENSION_NAME);
    if (active()) {
        bool have_ext = false, have_pef = false, have_hqr = false, have_pq = false, have_pqf = false;
        for (auto *e : exts) have_ext |= !strcmp(e, VK_KHR_PIPELINE_EXECUTABLE_PROPERTIES_EXTENSION_NAME);
        for (auto *e : exts) have_pq |= !strcmp(e, VK_KHR_PERFORMANCE_QUERY_EXTENSION_NAME);
        if (exec_props && !have_ext) exts.push_back(VK_KHR_PIPELINE_EXECUTABLE_PROPERTIES_EXTENSION_NAME);
        if (counters && !have_pq) exts.push_back(VK_KHR_PERFORMANCE_QUERY_EXTENSION_NAME);
        for (auto *p = (VkBaseOutStructure *)ci->pNext; p; p = p->pNext) {
            if (p->sType == VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_VULKAN_1_2_FEATURES) { ((VkPhysicalDeviceVulkan12Features *)p)->hostQueryReset = VK_TRUE; have_hqr = true; }
            if (p->sType == VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_HOST_QUERY_RESET_FEATURES) { ((VkPhysicalDeviceHostQueryResetFeatures *)p)->hostQueryReset = VK_TRUE; have_hqr = true; }
            if (p->sType == VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_PIPELINE_EXECUTABLE_PROPERTIES_FEATURES_KHR) { ((VkPhysicalDevicePipelineExecutablePropertiesFeaturesKHR *)p)->pipelineExecutableInfo = VK_TRUE; have_pef = true; }
            if (counters && p->sType == VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_PERFORMANCE_QUERY_FEATURES_KHR) { ((VkPhysicalDevicePerformanceQueryFeaturesKHR *)p)->performanceCounterQueryPools = VK_TRUE; have_pqf = true; }
        }
        const void *next = ci->pNext;
        if (!have_hqr) { hqr.hostQueryReset = VK_TRUE; hqr.pNext = (void *)next; next = &hqr; }
        if (exec_props && !have_pef) { pef.pipelineExecutableInfo = VK_TRUE; pef.pNext = (void *)next; next = &pef; }
        if (counters && !have_pqf) { pqf.performanceCounterQueryPools = VK_TRUE; pqf.pNext = (void *)next; next = &pqf; }
        dci.pNext = next;
        dci.enabledExtensionCount = (uint32_t)exts.size();
        dci.ppEnabledExtensionNames = exts.data();
    }
    VkResult r = create(pd, &dci, a, out);
    if (r != VK_SUCCESS) return r;

    auto d = std::make_unique<DeviceData>();
    d->device = *out; d->inst = id; d->gdpa = gdpa; d->exec_props = exec_props;
#define LOAD(name) d->name = (PFN_vk##name)gdpa(*out, "vk" #name);
    LOAD(DestroyDevice) LOAD(CreateGraphicsPipelines) LOAD(CreateComputePipelines) LOAD(CreateRayTracingPipelinesKHR)
    LOAD(AllocateCommandBuffers) LOAD(FreeCommandBuffers) LOAD(BeginCommandBuffer) LOAD(ResetCommandBuffer)
    LOAD(ResetCommandPool) LOAD(DestroyCommandPool) LOAD(CmdBindPipeline) LOAD(CmdDraw) LOAD(CmdDrawIndexed)
    LOAD(CmdDrawIndirect) LOAD(CmdDrawIndexedIndirect) LOAD(CmdDrawIndirectCount) LOAD(CmdDrawIndexedIndirectCount)
    LOAD(CmdDrawMeshTasksEXT) LOAD(CmdDispatch) LOAD(CmdDispatchBase) LOAD(CmdDispatchIndirect) LOAD(CmdTraceRaysKHR)
    LOAD(CmdExecuteCommands) LOAD(QueueSubmit) LOAD(QueueSubmit2) LOAD(QueuePresentKHR) LOAD(CmdWriteTimestamp)
    LOAD(CreateQueryPool) LOAD(DestroyQueryPool) LOAD(ResetQueryPool) LOAD(GetQueryPoolResults) LOAD(DeviceWaitIdle)
    LOAD(GetPipelineExecutablePropertiesKHR) LOAD(GetPipelineExecutableStatisticsKHR)
    LOAD(GetPipelineExecutableInternalRepresentationsKHR)
    LOAD(CmdBeginQuery) LOAD(CmdEndQuery) LOAD(EndCommandBuffer) LOAD(AcquireProfilingLockKHR) LOAD(ReleaseProfilingLockKHR)
    LOAD(GetDeviceQueue) LOAD(GetDeviceQueue2) LOAD(CreateCommandPool)
#undef LOAD
    d->QueueSubmit2KHR = (PFN_vkQueueSubmit2)gdpa(*out, "vkQueueSubmit2KHR");
    d->CmdDrawIndirectCountKHR = (PFN_vkCmdDrawIndirectCount)gdpa(*out, "vkCmdDrawIndirectCountKHR");
    d->CmdDrawIndexedIndirectCountKHR = (PFN_vkCmdDrawIndexedIndirectCount)gdpa(*out, "vkCmdDrawIndexedIndirectCountKHR");
    d->CmdDispatchBaseKHR = (PFN_vkCmdDispatchBase)gdpa(*out, "vkCmdDispatchBaseKHR");
    if (!d->ResetQueryPool) d->ResetQueryPool = (PFN_vkResetQueryPool)gdpa(*out, "vkResetQueryPoolEXT");
    if (!d->GetPipelineExecutablePropertiesKHR || !d->GetPipelineExecutableStatisticsKHR) d->exec_props = false;

    VkPhysicalDeviceProperties p;
    id->GetPhysicalDeviceProperties(pd, &p);
    d->period_ns = p.limits.timestampPeriod;
    uint32_t nq = 0;
    id->GetPhysicalDeviceQueueFamilyProperties(pd, &nq, nullptr);
    std::vector<VkQueueFamilyProperties> qf(nq);
    id->GetPhysicalDeviceQueueFamilyProperties(pd, &nq, qf.data());
    uint32_t bits = 64;
    for (uint32_t i = 0; i < ci->queueCreateInfoCount; i++) {
        uint32_t b = qf[ci->pQueueCreateInfos[i].queueFamilyIndex].timestampValidBits;
        if (b && b < bits) bits = b;
    }
    d->ts_mask = bits >= 64 ? ~0ull : ((1ull << bits) - 1);
    if (counters && d->AcquireProfilingLockKHR) setup_counters(d.get(), pd, ci);
    if (active()) write_meta(d.get(), pd);
    std::lock_guard<std::mutex> l(g_map_m);
    g_devices[key(*out)] = std::move(d);
    return r;
}

VKAPI_ATTR void VKAPI_CALL DestroyDevice(VkDevice device, const VkAllocationCallbacks *a) {
    DeviceData *d = device_of(device);
    if (active()) {
        d->DeviceWaitIdle(device);
        collect(true);
        std::vector<VkCommandBuffer> v;
        {
            std::lock_guard<std::mutex> l(d->m);
            for (auto &kv : d->cbs) v.push_back(kv.first);
        }
        for (VkCommandBuffer cb : v) drop_cb(d, cb);
        if (d->profiling_lock && d->ReleaseProfilingLockKHR) d->ReleaseProfilingLockKHR(device);
        flush_output();
    }
    PFN_vkDestroyDevice fn = d->DestroyDevice;
    {
        std::lock_guard<std::mutex> l(g_map_m);
        g_devices.erase(key(device));
        g_gen.fetch_add(1, std::memory_order_acq_rel);
    }
    fn(device, a);
}

VKAPI_ATTR PFN_vkVoidFunction VKAPI_CALL GetDeviceProcAddr(VkDevice device, const char *name);

PFN_vkVoidFunction device_hook(const char *n) {
#define HOOK(fn) if (!strcmp(n, "vk" #fn)) return (PFN_vkVoidFunction)fn;
    HOOK(GetDeviceProcAddr) HOOK(DestroyDevice) HOOK(CreateGraphicsPipelines) HOOK(CreateComputePipelines)
    HOOK(CreateRayTracingPipelinesKHR) HOOK(AllocateCommandBuffers) HOOK(FreeCommandBuffers) HOOK(BeginCommandBuffer)
    HOOK(ResetCommandBuffer) HOOK(ResetCommandPool) HOOK(DestroyCommandPool) HOOK(CmdBindPipeline) HOOK(CmdDraw)
    HOOK(CmdDrawIndexed) HOOK(CmdDrawIndirect) HOOK(CmdDrawIndexedIndirect) HOOK(CmdDrawIndirectCount)
    HOOK(CmdDrawIndirectCountKHR) HOOK(CmdDrawIndexedIndirectCount) HOOK(CmdDrawIndexedIndirectCountKHR)
    HOOK(CmdDrawMeshTasksEXT) HOOK(CmdDispatch) HOOK(CmdDispatchBase) HOOK(CmdDispatchBaseKHR) HOOK(CmdDispatchIndirect)
    HOOK(CmdTraceRaysKHR) HOOK(CmdExecuteCommands) HOOK(QueueSubmit) HOOK(QueueSubmit2) HOOK(QueueSubmit2KHR)
    HOOK(QueuePresentKHR) HOOK(EndCommandBuffer) HOOK(GetDeviceQueue) HOOK(GetDeviceQueue2) HOOK(CreateCommandPool)
#undef HOOK
    return nullptr;
}

VKAPI_ATTR PFN_vkVoidFunction VKAPI_CALL GetDeviceProcAddr(VkDevice device, const char *name) {
    count(C_GDPA);
    DeviceData *d = device_of(device);
    PFN_vkVoidFunction next = d->gdpa(device, name);
    if (!next) return nullptr;                 // not supported below: do not expose a hook
    if (PFN_vkVoidFunction h = device_hook(name)) return h;
    return next;
}

VKAPI_ATTR PFN_vkVoidFunction VKAPI_CALL GetInstanceProcAddr(VkInstance instance, const char *name) {
    count(C_GIPA);
    if (!strcmp(name, "vkGetInstanceProcAddr")) return (PFN_vkVoidFunction)GetInstanceProcAddr;
    if (!strcmp(name, "vkCreateInstance")) return (PFN_vkVoidFunction)CreateInstance;
    if (!strcmp(name, "vkDestroyInstance")) return (PFN_vkVoidFunction)DestroyInstance;
    if (!strcmp(name, "vkCreateDevice")) return (PFN_vkVoidFunction)CreateDevice;
    if (!instance) return nullptr;
    InstanceData *id = instance_of(instance);
    if (!id) return nullptr;
    PFN_vkVoidFunction next = id->gipa(instance, name);
    if (next) if (PFN_vkVoidFunction h = device_hook(name)) return h;
    return next;
}

}  // namespace

EXPORT VKAPI_ATTR PFN_vkVoidFunction VKAPI_CALL vkGetInstanceProcAddr(VkInstance instance, const char *name) {
    return GetInstanceProcAddr(instance, name);
}
EXPORT VKAPI_ATTR PFN_vkVoidFunction VKAPI_CALL vkGetDeviceProcAddr(VkDevice device, const char *name) {
    return GetDeviceProcAddr(device, name);
}
EXPORT VKAPI_ATTR VkResult VKAPI_CALL vkNegotiateLoaderLayerInterfaceVersion(VkNegotiateLayerInterface *v) {
    if (v->loaderLayerInterfaceVersion > 2) v->loaderLayerInterfaceVersion = 2;
    v->pfnGetInstanceProcAddr = GetInstanceProcAddr;
    v->pfnGetDeviceProcAddr = GetDeviceProcAddr;
    v->pfnGetPhysicalDeviceProcAddr = nullptr;
    return VK_SUCCESS;
}
