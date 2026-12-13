import json, os, tempfile
from pathlib import Path
from core import provenance

ROOT = Path.cwd()
TASK = Path(tempfile.mkdtemp(prefix='tcc-mb065-pair-'))
class Session:
    root = TASK
    def subdir(self, name):return self.root/name
    def record_step(self,*args,**kwargs):pass
session=Session()
def run(name,argv,env=None):
    result=provenance.run_recorded(session,name,argv,env=env,timeout=120)
    if result.returncode: raise RuntimeError(f'{name} failed: {result.returncode}; {TASK}')
mesa=ROOT/'lib/mesa'; build=ROOT/'build/mesa'
run('shim', ['gcc','-shared','-fPIC','-O2','-D_GNU_SOURCE','-DHAVE_PTHREAD','-DHAVE_ENDIAN_H','-DHAVE_MEMFD_CREATE','-DHAVE_FUNC_ATTRIBUTE_PACKED','-DHAVE_FUNC_ATTRIBUTE_WEAK',
 *['-I'+str(p) for p in (mesa/'include',mesa/'src',mesa/'src/amd',build,build/'src',build/'include',Path('/usr/include/libdrm'))],
 *[str(mesa/p) for p in ('src/drm-shim/drm_shim.c','src/drm-shim/device.c','src/util/simple_mtx.c','src/amd/drm-shim/amdgpu_noop_drm_shim.c','src/amd/drm-shim/amdgpu_devices.c')],
 '-Wl,--start-group',str(build/'src/util/libmesa_util.a'),str(build/'src/c11/impl/libmesa_util_c11.a'),'-Wl,--end-group','-ldl','-lpthread','-lm','-o',str(TASK/'shim.so')])
source=(ROOT/'src/microbench/fma_operand/runner.cpp').read_text();assert source.count('0x747e')==1 and source.count('29822')==1
(TASK/'runner.cpp').write_text(source.replace('0x747e','0x744c').replace('29822','29772'))
volk=ROOT/'lib/Fossilize/cli/volk'
run('runner',['g++','-O2','-std=c++17','-Wall','-Wextra','-Werror','-Wno-missing-field-initializers','-DVK_NO_PROTOTYPES','-I',str(volk),str(TASK/'runner.cpp'),str(volk/'volk.c'),'-ldl','-lpthread','-o',str(TASK/'runner')])
env=dict(os.environ,LD_PRELOAD=str(TASK/'shim.so'),AMDGPU_GPU_ID='navi31',VK_ICD_FILENAMES=str(ROOT/'build/install/share/vulkan/icd.d/radeon_icd.x86_64.json'),RADV_PERFTEST='cswave32,pswave32,gewave32',ACO_DEBUG='nosched-vopd')
for pattern in range(3):
 for clock,fault in ((0,0),(8,0),(8,1)):
  name=f'p{pattern}_c{clock}_f{fault}';spv=TASK/(name+'.spv');out=TASK/(name+'.json')
  run(name+'_spv',['glslangValidator','-V','--target-env','vulkan1.2',f'-DPATTERN={pattern}','-DCHAINS=8',f'-DCLOCK={clock}',f'-DFAULT={fault}','-o',str(spv),str(ROOT/'src/microbench/fma_operand/kernel.comp')])
  run(name+'_val',['spirv-val','--target-env','vulkan1.2',str(spv)])
  argv=[str(TASK/'runner'),'--spv',str(spv),'--out',str(out),'--mode','compile','--control','normal','--count','64','--iterations','64','--warmup','0','--repetitions','1','--subgroup-size','32','--full-subgroups','1']
  if clock:argv+=['--clock','2']
  run(name+'_isa',argv,env)
print(TASK)
