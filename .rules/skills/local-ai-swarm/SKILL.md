---
name: local-ai-swarm
description: Post-process massive logs, SPIR-V binaries (.spv), compressed shader/ISA dumps (.gz/.zst), and up-front context packs using a map-reduce swarm of local Qwen4-35B-A3B agents (409.6K ctx, 4 x 102.4K concurrent slots) on port 8098.
---

Use this skill when investigating large post-run artifacts—millions of lines of logs, SPIR-V disassembly, ACO/LLVM ISA dumps (`ordered-assembly.log.gz`, `.ir2.txt`), or multi-file Mesa/findings docs—so raw megabytes stay local and out of cloud context.

## Executable owner

`scripts/local_ai_swarm.py` (wraps `/home/methos/Documents/AI_PROJECTS/local_AI/scripts/run_qwen4.sh` read-only on `127.0.0.1:8098`, auto-disassembles `.spv` via `/usr/bin/spirv-dis`, streams `.gz`/`.zst`, enforces `/tokenize` slot limits, and persists shard outputs + `summary.md` + `manifest.json` under `data/analysis/local_ai_swarm/`).

### MCP tools (`local-qwen4` server)
- `qwen4_swarm_investigate`: map-reduce swarm (`agents=10`, `strategy="sparse"|"full"|"grep"`, `domain="logs"|"spirv"|"isa"|"docs"`, `slots=4`, `slot_ctx=102400`).
- `qwen4_context_pack`: up-front file-anchored technical brief (single-slot up to ~380K tokens, or auto-sharded).
- `qwen4_status` / `qwen4_stop`: inspect VRAM/lease state and release the RX 7800 XT.

### Cross-harness CLI (Antigravity, Claude Code, Codex)
```bash
python3 scripts/local_ai_swarm.py status
python3 scripts/local_ai_swarm.py swarm --paths <files_or_dirs>... --domain spirv|isa|logs|docs \
  --agents 10 --strategy sparse --question "<question>" --stop-after
python3 scripts/local_ai_swarm.py context-pack --paths <files>... --goal "<goal>" --stop-after
python3 scripts/local_ai_swarm.py stop
```

## Mandatory guardrails

1. **RX 7800 XT mutual exclusion (`.rules/GPU_CLOCKS.md`):** `llama-server` uses ~15.6 GiB VRAM via Vulkan RADV and blocks `gpu_quiet_run.py` preflight. Never run simultaneously with `run_quiet_battery.sh`, `tcc capture`, or `foz_instruction_worker`. Always pass `--stop-after` or run `qwen4_stop` / `local_ai_swarm.py stop` before any GPU benchmark or replay.
2. **Methodological boundary (`.rules/METHODOLOGY.md`, `claim-audit`):** Treat local-swarm reports as triage, localization, and draft briefs—never as numeric ground truth or complete-corpus coverage. Check `coverage_pct` in `manifest.json` and verify every cited anomaly or metric with deterministic repository scripts before promoting it into findings or the TCC.
