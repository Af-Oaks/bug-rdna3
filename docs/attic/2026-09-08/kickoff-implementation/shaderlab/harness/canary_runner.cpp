// tcc-canary: Minimal authored compute instrument with CPU oracle and readback.
// Built for P1-003 / C3 to qualify and time the authored FP32 VOPD workload.

#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <string>
#include <vector>

#define VK_NO_PROTOTYPES
#include "volk.h"

namespace {

struct Vec4 {
	float x, y, z, w;
};

struct PushConstants {
	uint32_t count;
	uint32_t iterations;
};

uint32_t find_memory_type(VkPhysicalDevice gpu, uint32_t type_bits, VkMemoryPropertyFlags flags)
{
	VkPhysicalDeviceMemoryProperties mp;
	vkGetPhysicalDeviceMemoryProperties(gpu, &mp);
	for (uint32_t i = 0; i < mp.memoryTypeCount; i++)
	{
		if ((type_bits & (1u << i)) && (mp.memoryTypes[i].propertyFlags & flags) == flags)
			return i;
	}
	return ~0u;
}

std::vector<uint32_t> load_spv(const std::string &path)
{
	std::ifstream file(path, std::ios::binary | std::ios::ate);
	if (!file)
		return {};
	size_t size = file.tellg();
	file.seekg(0);
	std::vector<uint32_t> words(size / 4);
	file.read(reinterpret_cast<char *>(words.data()), size);
	return words;
}

inline float spv_fract(float x)
{
	return x - std::floor(x);
}

void compute_cpu_oracle(const Vec4 *in, Vec4 *out, uint32_t count, uint32_t iterations)
{
	for (uint32_t gid = 0; gid < count; gid++)
	{
		float a = in[gid].x;
		float b = in[gid].y;
		float c = in[gid].z;
		float d = in[gid].w;

		for (uint32_t i = 0; i < iterations; i++)
		{
			a = spv_fract(a + b);
			c = spv_fract(c + d);
			b = spv_fract(b + a);
			d = spv_fract(d + c);
		}

		out[gid] = { a, b, c, d };
	}
}

} // namespace

int main(int argc, char **argv)
{
	std::string spv_path = "/tmp/canary_vopd3.spv";
	std::string out_path = "";
	uint32_t count = 4096;          // elements (vec4)
	uint32_t iterations = 100;      // inner unrolled loop loops
	uint32_t warmup = 10;
	uint32_t repetitions = 20;

	for (int i = 1; i < argc; i++)
	{
		std::string a = argv[i];
		if (a == "--spv" && i + 1 < argc) spv_path = argv[++i];
		else if (a == "--out" && i + 1 < argc) out_path = argv[++i];
		else if (a == "--count" && i + 1 < argc) count = std::strtoul(argv[++i], nullptr, 10);
		else if (a == "--iterations" && i + 1 < argc) iterations = std::strtoul(argv[++i], nullptr, 10);
		else if (a == "--warmup" && i + 1 < argc) warmup = std::strtoul(argv[++i], nullptr, 10);
		else if (a == "--repetitions" && i + 1 < argc) repetitions = std::strtoul(argv[++i], nullptr, 10);
		else if (a == "-h" || a == "--help")
		{
			std::fprintf(stderr, "usage: tcc-canary [--spv PATH] [--out PATH] [--count N] [--iterations N] [--warmup N] [--repetitions N]\n");
			return 0;
		}
	}

	if (volkInitialize() != VK_SUCCESS)
	{
		std::fprintf(stderr, "error: volkInitialize failed\n");
		return 1;
	}

	VkApplicationInfo app{ VK_STRUCTURE_TYPE_APPLICATION_INFO };
	app.pApplicationName = "tcc-canary";
	app.apiVersion = VK_API_VERSION_1_3;

	VkInstanceCreateInfo ici{ VK_STRUCTURE_TYPE_INSTANCE_CREATE_INFO };
	ici.pApplicationInfo = &app;
	VkInstance instance = VK_NULL_HANDLE;
	if (vkCreateInstance(&ici, nullptr, &instance) != VK_SUCCESS)
	{
		std::fprintf(stderr, "error: vkCreateInstance failed\n");
		return 1;
	}
	volkLoadInstance(instance);

	uint32_t gpu_count = 0;
	vkEnumeratePhysicalDevices(instance, &gpu_count, nullptr);
	if (!gpu_count)
	{
		std::fprintf(stderr, "error: no physical device\n");
		return 1;
	}
	std::vector<VkPhysicalDevice> gpus(gpu_count);
	vkEnumeratePhysicalDevices(instance, &gpu_count, gpus.data());
	VkPhysicalDevice gpu = gpus[0];

	VkPhysicalDeviceDriverProperties drv{ VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_DRIVER_PROPERTIES };
	VkPhysicalDeviceSubgroupProperties sub_props{ VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_SUBGROUP_PROPERTIES };
	sub_props.pNext = &drv;
	VkPhysicalDeviceProperties2 props{ VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_PROPERTIES_2 };
	props.pNext = &sub_props;
	vkGetPhysicalDeviceProperties2(gpu, &props);

	std::string device_name = props.properties.deviceName;
	std::string driver_info = drv.driverInfo;
	float ts_period_ns = props.properties.limits.timestampPeriod;
	uint32_t subgroup_size = sub_props.subgroupSize;

	// Find compute queue
	uint32_t qf_count = 0;
	vkGetPhysicalDeviceQueueFamilyProperties(gpu, &qf_count, nullptr);
	std::vector<VkQueueFamilyProperties> qf(qf_count);
	vkGetPhysicalDeviceQueueFamilyProperties(gpu, &qf_count, qf.data());
	uint32_t q_idx = ~0u;
	for (uint32_t i = 0; i < qf_count; i++)
	{
		if (qf[i].queueFlags & VK_QUEUE_COMPUTE_BIT)
		{
			q_idx = i;
			break;
		}
	}
	if (q_idx == ~0u)
	{
		std::fprintf(stderr, "error: no compute queue family\n");
		return 1;
	}

	float q_pri = 1.0f;
	VkDeviceQueueCreateInfo qci{ VK_STRUCTURE_TYPE_DEVICE_QUEUE_CREATE_INFO };
	qci.queueFamilyIndex = q_idx;
	qci.queueCount = 1;
	qci.pQueuePriorities = &q_pri;

	VkDeviceCreateInfo dci{ VK_STRUCTURE_TYPE_DEVICE_CREATE_INFO };
	dci.queueCreateInfoCount = 1;
	dci.pQueueCreateInfos = &qci;

	VkDevice device = VK_NULL_HANDLE;
	if (vkCreateDevice(gpu, &dci, nullptr, &device) != VK_SUCCESS)
	{
		std::fprintf(stderr, "error: vkCreateDevice failed\n");
		return 1;
	}
	volkLoadDevice(device);

	VkQueue queue = VK_NULL_HANDLE;
	vkGetDeviceQueue(device, q_idx, 0, &queue);

	// Load SPIR-V
	std::vector<uint32_t> spv = load_spv(spv_path);
	if (spv.empty())
	{
		std::fprintf(stderr, "error: cannot load SPIR-V from %s\n", spv_path.c_str());
		return 1;
	}

	VkShaderModuleCreateInfo smci{ VK_STRUCTURE_TYPE_SHADER_MODULE_CREATE_INFO };
	smci.codeSize = spv.size() * sizeof(uint32_t);
	smci.pCode = spv.data();
	VkShaderModule module = VK_NULL_HANDLE;
	if (vkCreateShaderModule(device, &smci, nullptr, &module) != VK_SUCCESS)
	{
		std::fprintf(stderr, "error: vkCreateShaderModule failed\n");
		return 1;
	}

	// Descriptor layout: set 0 binding 0 (in), binding 1 (out)
	VkDescriptorSetLayoutBinding bindings[2] = {};
	bindings[0].binding = 0;
	bindings[0].descriptorType = VK_DESCRIPTOR_TYPE_STORAGE_BUFFER;
	bindings[0].descriptorCount = 1;
	bindings[0].stageFlags = VK_SHADER_STAGE_COMPUTE_BIT;

	bindings[1].binding = 1;
	bindings[1].descriptorType = VK_DESCRIPTOR_TYPE_STORAGE_BUFFER;
	bindings[1].descriptorCount = 1;
	bindings[1].stageFlags = VK_SHADER_STAGE_COMPUTE_BIT;

	VkDescriptorSetLayoutCreateInfo dslci{ VK_STRUCTURE_TYPE_DESCRIPTOR_SET_LAYOUT_CREATE_INFO };
	dslci.bindingCount = 2;
	dslci.pBindings = bindings;
	VkDescriptorSetLayout ds_layout = VK_NULL_HANDLE;
	vkCreateDescriptorSetLayout(device, &dslci, nullptr, &ds_layout);

	// Push constants: count, iterations (8 bytes)
	VkPushConstantRange pcr{};
	pcr.stageFlags = VK_SHADER_STAGE_COMPUTE_BIT;
	pcr.offset = 0;
	pcr.size = sizeof(PushConstants);

	VkPipelineLayoutCreateInfo plci{ VK_STRUCTURE_TYPE_PIPELINE_LAYOUT_CREATE_INFO };
	plci.setLayoutCount = 1;
	plci.pSetLayouts = &ds_layout;
	plci.pushConstantRangeCount = 1;
	plci.pPushConstantRanges = &pcr;
	VkPipelineLayout pipeline_layout = VK_NULL_HANDLE;
	vkCreatePipelineLayout(device, &plci, nullptr, &pipeline_layout);

	VkComputePipelineCreateInfo cpci{ VK_STRUCTURE_TYPE_COMPUTE_PIPELINE_CREATE_INFO };
	cpci.layout = pipeline_layout;
	cpci.stage.sType = VK_STRUCTURE_TYPE_PIPELINE_SHADER_STAGE_CREATE_INFO;
	cpci.stage.stage = VK_SHADER_STAGE_COMPUTE_BIT;
	cpci.stage.module = module;
	cpci.stage.pName = "main";
	VkPipeline pipeline = VK_NULL_HANDLE;
	if (vkCreateComputePipelines(device, VK_NULL_HANDLE, 1, &cpci, nullptr, &pipeline) != VK_SUCCESS)
	{
		std::fprintf(stderr, "error: vkCreateComputePipelines failed\n");
		return 1;
	}

	// Create Buffers (Host visible + coherent)
	VkDeviceSize buf_bytes = count * sizeof(Vec4);
	auto create_buffer = [&](VkBuffer &buf, VkDeviceMemory &mem) {
		VkBufferCreateInfo bci{ VK_STRUCTURE_TYPE_BUFFER_CREATE_INFO };
		bci.size = buf_bytes;
		bci.usage = VK_BUFFER_USAGE_STORAGE_BUFFER_BIT;
		bci.sharingMode = VK_SHARING_MODE_EXCLUSIVE;
		vkCreateBuffer(device, &bci, nullptr, &buf);

		VkMemoryRequirements mr;
		vkGetBufferMemoryRequirements(device, buf, &mr);
		uint32_t mt = find_memory_type(gpu, mr.memoryTypeBits,
		                              VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT | VK_MEMORY_PROPERTY_HOST_COHERENT_BIT);
		VkMemoryAllocateInfo mai{ VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO };
		mai.allocationSize = mr.size;
		mai.memoryTypeIndex = mt;
		vkAllocateMemory(device, &mai, nullptr, &mem);
		vkBindBufferMemory(device, buf, mem, 0);
	};

	VkBuffer in_buf = VK_NULL_HANDLE, out_buf = VK_NULL_HANDLE;
	VkDeviceMemory in_mem = VK_NULL_HANDLE, out_mem = VK_NULL_HANDLE;
	create_buffer(in_buf, in_mem);
	create_buffer(out_buf, out_mem);

	// Populate input buffer deterministically
	void *in_ptr = nullptr;
	vkMapMemory(device, in_mem, 0, buf_bytes, 0, &in_ptr);
	auto *in_vecs = static_cast<Vec4 *>(in_ptr);
	for (uint32_t i = 0; i < count; i++)
	{
		float base = float(i) * 0.001f;
		in_vecs[i] = { 0.01f + base, 0.02f + base * 0.5f, 0.03f + base * 0.25f, 0.04f + base * 0.125f };
	}

	// Compute CPU oracle
	std::vector<Vec4> oracle_out(count);
	compute_cpu_oracle(in_vecs, oracle_out.data(), count, iterations);
	vkUnmapMemory(device, in_mem);

	// Descriptor pool & set
	VkDescriptorPoolSize pool_size{ VK_DESCRIPTOR_TYPE_STORAGE_BUFFER, 2 };
	VkDescriptorPoolCreateInfo dpci{ VK_STRUCTURE_TYPE_DESCRIPTOR_POOL_CREATE_INFO };
	dpci.maxSets = 1;
	dpci.poolSizeCount = 1;
	dpci.pPoolSizes = &pool_size;
	VkDescriptorPool pool = VK_NULL_HANDLE;
	vkCreateDescriptorPool(device, &dpci, nullptr, &pool);

	VkDescriptorSetAllocateInfo dsai{ VK_STRUCTURE_TYPE_DESCRIPTOR_SET_ALLOCATE_INFO };
	dsai.descriptorPool = pool;
	dsai.descriptorSetCount = 1;
	dsai.pSetLayouts = &ds_layout;
	VkDescriptorSet ds = VK_NULL_HANDLE;
	vkAllocateDescriptorSets(device, &dsai, &ds);

	VkDescriptorBufferInfo dbi[2] = {};
	dbi[0] = { in_buf, 0, buf_bytes };
	dbi[1] = { out_buf, 0, buf_bytes };

	VkWriteDescriptorSet wds[2] = {};
	wds[0].sType = VK_STRUCTURE_TYPE_WRITE_DESCRIPTOR_SET;
	wds[0].dstSet = ds;
	wds[0].dstBinding = 0;
	wds[0].descriptorCount = 1;
	wds[0].descriptorType = VK_DESCRIPTOR_TYPE_STORAGE_BUFFER;
	wds[0].pBufferInfo = &dbi[0];

	wds[1].sType = VK_STRUCTURE_TYPE_WRITE_DESCRIPTOR_SET;
	wds[1].dstSet = ds;
	wds[1].dstBinding = 1;
	wds[1].descriptorCount = 1;
	wds[1].descriptorType = VK_DESCRIPTOR_TYPE_STORAGE_BUFFER;
	wds[1].pBufferInfo = &dbi[1];
	vkUpdateDescriptorSets(device, 2, wds, 0, nullptr);

	// Command pool & query pool
	VkCommandPoolCreateInfo cpci2{ VK_STRUCTURE_TYPE_COMMAND_POOL_CREATE_INFO };
	cpci2.queueFamilyIndex = q_idx;
	cpci2.flags = VK_COMMAND_POOL_CREATE_RESET_COMMAND_BUFFER_BIT;
	VkCommandPool cmd_pool = VK_NULL_HANDLE;
	vkCreateCommandPool(device, &cpci2, nullptr, &cmd_pool);

	VkQueryPoolCreateInfo qpci{ VK_STRUCTURE_TYPE_QUERY_POOL_CREATE_INFO };
	qpci.queryType = VK_QUERY_TYPE_TIMESTAMP;
	qpci.queryCount = 2;
	VkQueryPool query_pool = VK_NULL_HANDLE;
	vkCreateQueryPool(device, &qpci, nullptr, &query_pool);

	VkCommandBufferAllocateInfo cbai{ VK_STRUCTURE_TYPE_COMMAND_BUFFER_ALLOCATE_INFO };
	cbai.commandPool = cmd_pool;
	cbai.level = VK_COMMAND_BUFFER_LEVEL_PRIMARY;
	cbai.commandBufferCount = 1;
	VkCommandBuffer cb = VK_NULL_HANDLE;
	vkAllocateCommandBuffers(device, &cbai, &cb);

	PushConstants pc{ count, iterations };

	// Warmup
	for (uint32_t w = 0; w < warmup; w++)
	{
		vkResetCommandBuffer(cb, 0);
		VkCommandBufferBeginInfo bi{ VK_STRUCTURE_TYPE_COMMAND_BUFFER_BEGIN_INFO };
		vkBeginCommandBuffer(cb, &bi);
		vkCmdBindPipeline(cb, VK_PIPELINE_BIND_POINT_COMPUTE, pipeline);
		vkCmdBindDescriptorSets(cb, VK_PIPELINE_BIND_POINT_COMPUTE, pipeline_layout, 0, 1, &ds, 0, nullptr);
		vkCmdPushConstants(cb, pipeline_layout, VK_SHADER_STAGE_COMPUTE_BIT, 0, sizeof(pc), &pc);
		vkCmdDispatch(cb, (count + 63) / 64, 1, 1);
		vkEndCommandBuffer(cb);

		VkSubmitInfo si{ VK_STRUCTURE_TYPE_SUBMIT_INFO };
		si.commandBufferCount = 1;
		si.pCommandBuffers = &cb;
		vkQueueSubmit(queue, 1, &si, VK_NULL_HANDLE);
		vkQueueWaitIdle(queue);
	}

	// Timed repetitions
	std::vector<uint64_t> reps_ns;
	reps_ns.reserve(repetitions);

	for (uint32_t r = 0; r < repetitions; r++)
	{
		vkResetCommandBuffer(cb, 0);
		VkCommandBufferBeginInfo bi{ VK_STRUCTURE_TYPE_COMMAND_BUFFER_BEGIN_INFO };
		vkBeginCommandBuffer(cb, &bi);
		vkCmdResetQueryPool(cb, query_pool, 0, 2);
		vkCmdWriteTimestamp(cb, VK_PIPELINE_STAGE_TOP_OF_PIPE_BIT, query_pool, 0);
		vkCmdBindPipeline(cb, VK_PIPELINE_BIND_POINT_COMPUTE, pipeline);
		vkCmdBindDescriptorSets(cb, VK_PIPELINE_BIND_POINT_COMPUTE, pipeline_layout, 0, 1, &ds, 0, nullptr);
		vkCmdPushConstants(cb, pipeline_layout, VK_SHADER_STAGE_COMPUTE_BIT, 0, sizeof(pc), &pc);
		vkCmdDispatch(cb, (count + 63) / 64, 1, 1);
		vkCmdWriteTimestamp(cb, VK_PIPELINE_STAGE_BOTTOM_OF_PIPE_BIT, query_pool, 1);
		vkEndCommandBuffer(cb);

		VkSubmitInfo si{ VK_STRUCTURE_TYPE_SUBMIT_INFO };
		si.commandBufferCount = 1;
		si.pCommandBuffers = &cb;
		vkQueueSubmit(queue, 1, &si, VK_NULL_HANDLE);
		vkQueueWaitIdle(queue);

		uint64_t ts[2] = { 0, 0 };
		vkGetQueryPoolResults(device, query_pool, 0, 2, sizeof(ts), ts, sizeof(uint64_t),
		                      VK_QUERY_RESULT_64_BIT | VK_QUERY_RESULT_WAIT_BIT);
		uint64_t elapsed_ns = uint64_t(double(ts[1] - ts[0]) * ts_period_ns);
		reps_ns.push_back(elapsed_ns);
	}

	// Read back output buffer and compare with oracle
	void *out_ptr = nullptr;
	vkMapMemory(device, out_mem, 0, buf_bytes, 0, &out_ptr);
	auto *gpu_vecs = static_cast<const Vec4 *>(out_ptr);

	double max_abs_diff = 0.0;
	double max_rel_diff = 0.0;
	bool oracle_ok = true;
	constexpr double TOLERANCE = 1e-4;

	for (uint32_t i = 0; i < count; i++)
	{
		float g_vals[4] = { gpu_vecs[i].x, gpu_vecs[i].y, gpu_vecs[i].z, gpu_vecs[i].w };
		float o_vals[4] = { oracle_out[i].x, oracle_out[i].y, oracle_out[i].z, oracle_out[i].w };

		for (int k = 0; k < 4; k++)
		{
			if (std::isnan(g_vals[k]) || std::isnan(o_vals[k]) || std::isinf(g_vals[k]) || std::isinf(o_vals[k]))
			{
				oracle_ok = false;
				break;
			}
			double adiff = std::abs(double(g_vals[k]) - double(o_vals[k]));
			double rdiff = std::abs(double(o_vals[k])) > 1e-7 ? adiff / std::abs(double(o_vals[k])) : adiff;
			if (adiff > max_abs_diff) max_abs_diff = adiff;
			if (rdiff > max_rel_diff) max_rel_diff = rdiff;
			if (adiff > TOLERANCE && rdiff > TOLERANCE)
			{
				oracle_ok = false;
			}
		}
		if (!oracle_ok && i < 5)
		{
			std::fprintf(stderr, "mismatch at [%u]: GPU=(%f,%f,%f,%f) CPU=(%f,%f,%f,%f)\n",
			             i, g_vals[0], g_vals[1], g_vals[2], g_vals[3],
			             o_vals[0], o_vals[1], o_vals[2], o_vals[3]);
		}
	}
	vkUnmapMemory(device, out_mem);

	// Produce JSON report
	std::string json_str = "{\n";
	json_str += "  \"status\": \"" + std::string(oracle_ok ? "ok" : "mismatch") + "\",\n";
	json_str += "  \"device\": \"" + device_name + "\",\n";
	json_str += "  \"driver_info\": \"" + driver_info + "\",\n";
	json_str += "  \"subgroup_size\": " + std::to_string(subgroup_size) + ",\n";
	json_str += "  \"timestamp_period_ns\": " + std::to_string(ts_period_ns) + ",\n";
	json_str += "  \"oracle_passed\": " + std::string(oracle_ok ? "true" : "false") + ",\n";
	json_str += "  \"max_abs_diff\": " + std::to_string(max_abs_diff) + ",\n";
	json_str += "  \"max_rel_diff\": " + std::to_string(max_rel_diff) + ",\n";
	json_str += "  \"count\": " + std::to_string(count) + ",\n";
	json_str += "  \"iterations\": " + std::to_string(iterations) + ",\n";
	json_str += "  \"repetitions\": " + std::to_string(repetitions) + ",\n";
	json_str += "  \"reps_ns\": [";
	for (size_t i = 0; i < reps_ns.size(); i++)
	{
		json_str += std::to_string(reps_ns[i]) + (i + 1 < reps_ns.size() ? ", " : "");
	}
	json_str += "]\n}\n";

	if (!out_path.empty())
	{
		std::ofstream out_f(out_path);
		out_f << json_str;
	}
	else
	{
		std::printf("%s", json_str.c_str());
	}

	// Cleanup
	vkDestroyQueryPool(device, query_pool, nullptr);
	vkDestroyCommandPool(device, cmd_pool, nullptr);
	vkDestroyDescriptorPool(device, pool, nullptr);
	vkDestroyBuffer(device, in_buf, nullptr);
	vkFreeMemory(device, in_mem, nullptr);
	vkDestroyBuffer(device, out_buf, nullptr);
	vkFreeMemory(device, out_mem, nullptr);
	vkDestroyPipeline(device, pipeline, nullptr);
	vkDestroyPipelineLayout(device, pipeline_layout, nullptr);
	vkDestroyDescriptorSetLayout(device, ds_layout, nullptr);
	vkDestroyShaderModule(device, module, nullptr);
	vkDestroyDevice(device, nullptr);
	vkDestroyInstance(instance, nullptr);

	return oracle_ok ? 0 : 3;
}
