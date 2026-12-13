# `core/` — the plumbing everything else stands on

> Human context. Read this before the code, not instead of it.
> **Update obligation:** any change under `src/core/` updates this file in the
> same commit. See REPOCONTEXT.md § "Folder CONTEXT.md protocol".

## Why this package exists

Nothing in here knows what a shader is. `core` answers four questions that every
other package would otherwise answer differently:

- **Where does this file go?** (`paths.py`)
- **What environment does this run get?** (`config.py`)
- **What is this run, and what belongs to it?** (`session.py`)
- **How do we prove it happened?** (`provenance.py`, `toolchain.py`)

The thesis lives or dies on the last one. A number that cannot be traced back to
a command, an environment and a log is not evidence, it is an anecdote.

## The files

### `paths.py` — pure location resolution

Every function is pure: no TOML loading, no side effects beyond `stat`. That
purity is the whole point — `config.py` imports it, so if `paths.py` ever
imported config back you would have a cycle. Keep it dependency-free.

`repo_root()` walks up from its own file looking for `pyproject.toml`, so the
tool works from any working directory and fails loudly if installed outside its
source checkout.

### `config.py` — three TOML families, and one choke point

Three kinds of configuration, all tracked in git under `config/`:

- `tcc.toml` — global paths and defaults. `replay_remap_d24` (default false) asks stats replays to
  remap D24 depth formats; `foz.remap_d24_active` refuses it unless the replayer was built with patch 0006.
- `games/<slug>.toml` — the game matrix. One file per title: appid, engine, API,
  cohort (high-gain / low-gain / synthetic / reference), how its benchmark is
  triggered, and where its shader cache is. An optional `[capture]` table sets the
  anti-cheat policy for the capture overlay: `ok`, `offline` (with launch `args`, e.g.
  cs2's `-insecure`) or `excluded`; a bad value is a ConfigError.
- `profiles/<name>.toml` — an experiment variant: which driver, which
  `RADV_DEBUG` / `RADV_PERFTEST` flags, whether MangoHud or RenderDoc is on.

Then there is **`profile_env()`, which is the reason this module matters.** It is
the single place environment variables get computed for any Vulkan invocation.
Not a convenience — a correctness gate. An A/B comparison where one side quietly
reuses a warm pipeline cache is not wrong-looking, it is wrong-and-plausible.
Centralising means `nocache` and an isolated `MESA_SHADER_CACHE_DIR` cannot be
forgotten by a caller written six months from now. `force_nocache` defaults to
`True` for exactly that reason; real gameplay launches must opt out explicitly.

### `session.py` — the unit of reproducibility

A session is a directory: `data/sessions/<game>/<YYYYMMDD-HHMMSS>_<game>_<scene>/`
with fixed subdirectories (`logs/ foz/ stats/ isa/ captures/ bench/ reports/`…).

Two files describe it. `session.json` is the manifest — what this run is, which
profiles it used, and an append-only list of every step executed. `artifacts.json`
is the registry — every file produced, with its sha256, its producer, and a
**confidence label** (`exact` / `strong` / `weak` / `unresolved`). That last field
exists because parts of this investigation are heuristic linkage, and the repo
rule is that heuristics are labelled, never implied as exact.

Both are validated against JSON Schema on every save, so a malformed manifest
fails at write time instead of three weeks later during analysis.

Session references are forgiving on purpose: `@last`, a full id, or any unique
substring. Ambiguity raises rather than guessing.

**Ids are claimed atomically (fixed 2026-10-06).** The id has one-second
resolution, and `create()` used to `ensure_dir` the root and save: two sessions
created in the same second shared a directory and the second `session.json`
overwrote the first. It happened for real when two fast `tcc profile audit` runs
collided; one audit's recorded steps and environments vanished while its log
files survived, so nothing looked wrong. `create()` now `mkdir`s the root without
`exist_ok` and appends `-2`, `-3`… to the timestamp on collision
(`tests/test_session_ids.py`). The same second-resolution pattern still exists in
`experiment/results.py:new_run_id()` and `benchmark/ledger.py`; an experiment run
cannot realistically finish inside one second, so those are flagged, not fixed.

### `provenance.py` — proof

`sha256_file()` for content identity. `env_snapshot()` captures only the prefixes
that can change a result (`VK_`, `RADV_`, `MESA_`, `ENABLE_VULKAN_`, `AMD_`,
`TCC_`) — a full environment dump would bury the four variables that matter.

`run_recorded()` is the important one: it runs a subprocess, tees stdout and
stderr both to the terminal and into `logs/<step>.{stdout,stderr}.log`, and
appends a step record with argv, duration, return code, timeout flag and the
environment snapshot. Use it for anything whose output could ever end up in the
thesis.

### `toolchain.py` — what is actually installed

Resolution order is deliberate: `build/install/bin` (the local Mesa/Fossilize
build) → `tools/**` (vendored) → `PATH` (system). Local wins because the whole
project depends on running *specific* builds, not whatever the distro shipped.

`doctor()` is the health check: Fossilize CLIs, required system tools, optional
tools with a remedy line each, both Mesa ICDs, `~/.tcc` writability, the launch
wrapper, per-game shader cache presence, and the Python dependencies. Exit code
1 if anything is `missing`; `warn` does not fail the check.

### `gpuguard.py` — survive a compiler change that hangs the GPU

Aggressive ACO changes do not crash cleanly; they produce shaders that fault on
a bad address, which loses the Vulkan queue and can take the desktop with it.
Three rules, enforced here so no caller has to remember them:

1. **Never run untrusted GPU work in the session manager's process.** A queue
   loss kills whoever holds the device — if that is also the process holding the
   session, the run's records die with it. Everything goes through a subprocess
   with a hard timeout, SIGKILLed rather than SIGTERMed because a process wedged
   on a lost queue is in an uninterruptible wait.
2. **A GPU reset is a RESULT, not a failure to hide.** `status` is
   ok / timeout / gpu_reset / crashed and never collapses to a bool.
3. **`gpu_reset_detected` is three-valued.** `dmesg` is usually restricted, so
   "no reset found" and "not allowed to look" must not be the same answer —
   None means could-not-check.

Proven in anger: the SB-0 spike faulted the GPU on eight consecutive Remnant II
shaders and the desktop never noticed.

**2026-10-25 incident.** An exploratory batch-sizing probe submitted about 29 s of
work in one go. Two gfx ring timeouts followed (06:06:53, 06:07:21); both
recovered through a ring reset. The guard reported `reset=None` both times,
because `dmesg_restrict=1` made it blind.

`_dmesg_lines()` now falls back to `journalctl -k -b -p 4`, which this user can
read; the guard then found both resets. The probe itself is fixed in
`microbench/fp32_vopd/explore.py` (`_size_batch`: one dispatch per probe;
`MAX_DISPATCH_NS`).

### `gpuguard.py` — do not lose the machine to a bad shader

Aggressive ACO changes do not crash cleanly; they hang the GPU, and a lost queue
can take the desktop. Three rules, enforced here: untrusted GPU work runs in a
**separate process** with a hard timeout, never in the process holding the
session; a GPU reset is a **result** with its own status, not a failure to hide;
and detection is honest — `gpu_reset_detected` is three-valued, because `dmesg`
is often unreadable and "no reset found" must not be confused with "could not
look". In practice RADV prints `GPUVM fault` to the child's stderr, which is the
more reliable signal of the two.

### `errors.py`

One base class, `TccError`. `cli.main()` catches it once. The explicit tuple it
replaced had to be edited from a distance and went stale twice, so two error
types reached users as tracebacks. Anything raised for a condition the user can
act on subclasses it; programming errors deliberately do not, because those
should crash loudly.

### `util.py`

Three functions: `ensure_dir`, `read_json`, `write_json`. `write_json` writes a temporary
file and renames it over the target, because `Session.save()` rewrites `session.json` and
`artifacts.json` after every step: an in-place write killed mid-way truncated a session
registry on 2026-10-27 (`20261025-182359_microbench_mechanisms`). It stays this small on
purpose — AGENTS.md §4 bans collecting helpers into a `*Utils` bag. If something
here grows a domain concept, it moves to the package that owns that concept.

## Ground rules a future change must not break

- `paths.py` imports nothing from this package.
- Any new Vulkan invocation gets its environment from `profile_env()`. No
  exceptions, no local `os.environ` edits.
- Anything written to disk that a later step reads gets registered with
  `record_artifact()`.
- Confidence labels are not decoration. `exact` means the file is what it claims
  to be; anything inferred is `strong` at best.

## Known problems, costs, and things I would flag

1. **`session.save()` rewrites both files in full on every call**, and
   `record_step` / `record_artifact` / `add_note` / `use_profile` / `record_tool`
   all call it. A loop that records thousands wraps itself in
   `session.deferred_saves()` (2026-11-02): saves inside the block only mark the
   session dirty, and the outermost exit saves once, also on error
   (`tests/test_session_deferred.py`). quiet_core01_max showed why: 6,949
   artifacts, 0.29 s per save, ~7 saves per runner dispatch, so its quiet steps
   grew 0.2 s per run. Code outside such a block still pays the full write.
2. **`data_dir` has two owners.** `session.py` uses `paths.data_dir()` (hardcoded
   `repo_root()/data`); `collect.py` and `corpus.py` use `cfg.paths.data_dir`
   from TOML. Point the TOML elsewhere and sessions and the foz archive land in
   different roots with nothing warning you. One of the two should go.
3. **`run_recorded()` always mirrors child output to the terminal.** There is no
   quiet mode, so a background job over the 30.73 GB corpus sprays replay output
   with no way to suppress it short of shell redirection.
4. **`gpu_arch` in `tcc.toml` is read by nothing yet.** Kept deliberately: it is
   what `rga.py` / `isa.py` will pass as RGA's `--asic`. The TOML comment says
   so, so it does not read as a live control.

## September 8 provenance correction

`run_recorded()` records `ACO_` controls along with the existing driver prefixes. When a caller supplies an explicit environment, ambient driver-prefixed keys are removed before that environment is applied; otherwise an absent key in `profile_env()` could leak back from the shell. A CPU child-process regression checks the effective environment and its record. Historical sessions missing `ACO_DEBUG` remain incomplete; this change does not repair old provenance retroactively.

## gpuclock.py — recorded clock control (added 2026-09-08)

Owner of METHODOLOGY gate 4's clock/lease requirement as code: `find_amd_device()`
resolves the one AMD card by vendor id (never assumes `card1`), `lease()` holds the
shared `build/research-campaign.gpu.lock` in-process so peers' `flock -n` gets 75,
`pinned()` pins `profile_peak`, verifies the active `pp_dpm_sclk` entry is the peak,
records `gpuclock_pin`/`gpuclock_restore` steps with sensor readbacks, and restores
`auto` in `finally`. A pin that is accepted but does not move the sclk state is an
error, not a pass. `setup_text()` prints the one-time privilege grant and never runs
it. Tests use a fake sysfs tree; nothing here is GPU-validated. Known limits: the
sensor readbacks are snapshots, not under-load telemetry; a multi-GPU box is rejected
rather than disambiguated.

## gputelemetry.py — what the clock did, instead of forcing it (added 2026-10-24)

The unprivileged counterpart of `gpuclock.py`, added at the user's direction so
timing could start before the root grant exists. `Sampler` reads amdgpu's
`gpu_metrics` (v1.3, SMU 13) in a background thread, about 400 reads/s here.
`Sampler(..., buffered=True)` (2026-11-02) keeps all but the first sample in the child's
memory and writes the record on exit, so no file write happens during timed work; samples
are complete only after the `with` block. `Sampler(..., on_change=True)` (2026-11-03) keeps
a read only when the table's `system_clock_counter` changed (checked on the raw bytes before
decoding); records now carry that counter as a last column, and older records still parse.
`window(samples, start, end)` summarizes one CLOCK_MONOTONIC window: mean, min and
max clock and its coefficient of variation, the clock-time integral (`cycles_est`),
graphics and memory-controller activity, power, hotspot and the raw throttle bits.

Known problems:

1. **Only v1.3 is decoded.** Any other table version is refused rather than read
   at the wrong offsets. The decode was checked once against hwmon on this card.
2. **Throttle bits are not a verdict.** The card reports `throttle_status=0x2` and
   an independent bit 36 while idle, so the bits are recorded as they are and
   nothing is called "throttled".
3. **The clock reads 0 MHz while the engine is gated off.** A window between
   submissions honestly averages that in. Only windows that the GPU spent busy (a
   timed batch) give a meaningful clock.
4. **`cycles_est` is an estimate.** It is exact only if the sampled clock is the
   clock the shader saw for the whole interval between reads.
5. **Each read is an SMU fetch (measured 2026-11-03).** The driver caches the table
   ~5-6 ms; a read after that fetches a new one and costs ~0.5-0.8 ms of CPU while the
   kernel waits on the SMU, so resolution and cost are one dial: ~6.5 ms resolution is
   ~10% of a core, 10 ms ~5%. `firmware_timestamp`, `gfx_activity_acc` and the energy
   accumulator are unset on this card.
6. **`max` pins the DPM level, not the clock.** Under it the firmware still drops gfxclk
   to ~30 MHz between dispatches (deep sleep, back up within one or two refreshes) and
   lowers it 1-2.5% under heavy ALU load as package power rises (80 -> 100-123 W at 62 C),
   with the same throttle bits as at full clock.
7. **Busy-only clock.** `window` adds `busy_mhz`/`busy_samples` over readings with gfxclk >=
   500 MHz and activity >= 50% (`is_busy`), so deep-sleep and ramp readings in host gaps do
   not stand for the clock of the timed work.

## gpuenv.py — is this machine fit to time on? (added 2026-09-09)

`gpuclock.py` answers "can I pin, and did the pin take". That is necessary and not
sufficient, and treating it as sufficient is the mistake this module exists to stop.
A pinned clock does not partition the GPU: a browser, a game launcher or a
compositor compositing video competes for the same shader engines and the same
power budget, and a thermal throttle overrides the pin without telling anyone.

`preflight()` is read-only and returns eight gates as data, each with its own
remedy string, because a preflight that reports only "not ready" is useless at 2am:

- **E1 target device** — the discovered card is the expected device id.
- **E2 baseline level** — the device starts at `auto`. Finding it pinned means an
  earlier run's restore path failed; the pin is harmless but the `before` snapshot
  every timed block records is no longer meaningful.
- **E3 write grant** — the level file is writable, reported with owner, mode and
  whether this user is in the file's group, so the failure explains itself.
- **E4 grant persistence** — the udev rule exists. Without it the grant vanishes at
  the next boot, which is worse than never having it: a campaign works today and
  silently cannot pin tomorrow, looking like a hardware fault.
- **E5 lease** — the shared lease is free. A check, not a reservation.
- **E6 exclusive GPU** — no avoidable process holds a `/dev/dri` node. Discovery
  reads `/proc/<pid>/fd` directly rather than shelling out to `fuser`, so no
  session or recorded subprocess is needed just to look at the machine.
- **E7 idle** — sampled `gpu_busy_percent`, gated on the median, maximum recorded.
- **E8 thermal headroom** — distance from `temp1_crit`, with power and fan recorded.

`prove_control()` is the only writer, and it goes through `gpuclock.pinned` so the
lease, verification and guaranteed restore stay that module's behavior. What it adds
is **dwell**: it holds the pin and samples the active sclk entry throughout, because
the property a timed run depends on is that the clock is still pinned at the end of
the last block, not that peak was reached once. One sample off peak fails the proof.

`fp32_vopd`'s timing entry point calls `preflight()` itself and refuses on failure,
storing the accepted report in the run artifact. There is no override flag, on
purpose: a flag that makes a run look qualified is worse than a strict gate.

Known problems, costs, and things I would flag:

1. **`DESKTOP_BASELINE` is a judgment, not a derivation.** It is a short frozen set
   of compositor and portal process names; everything unrecognized is reported as
   avoidable, because the honest default is that an unknown GPU client is
   competition. It will misclassify an unusual desktop, and it is deliberately
   auditable rather than clever.
2. **The thresholds are chosen to be obviously safe, not measured.** Failing them
   proves the machine is unfit now; passing them does not prove a clean run.
3. **Other users' processes are invisible.** `/proc/<pid>/fd` is unreadable for
   them, so E6 reports `unreadable_pids` rather than pretending to be complete.
4. **A preflight is a snapshot.** Something can open the GPU one second after it
   passes. That is why timing still records sensors before and after every block.
5. **Nothing here is GPU-validated beyond this machine's own reading.** The gate
   logic is CPU-tested against fake sysfs and `/proc` trees; `prove_control` has
   not run against a real pin, because gate E3 is still unmet.

### `gputelemetry.session_ledger` (2026-10-25)

Whole-run and per-second sums of an uninstrumented workload, for a game run by
`tcc bench run`. Each sample is time-weighted until the next one. It gives
engine-active cycles (clock × activity), DRAM bytes (UMC above the median UMC of
idle samples × `DRAM_PEAK_BYTES_PER_S`) and energy, and repeats them for busy time.
Named `windows` (host-clock spans) repeat the sums for part of the run. A replay's
`frames` window excludes the state load and compilation, which make up ~37 of AC6's 42 s.
The DRAM scale is duplicated from `microbench.fp32_vopd.explore` on purpose,
because core must not import a microbenchmark.

## Explicit temporary recorded logs (2026-11-09)

`provenance.run_recorded` accepts an explicit log destination for the bounded FOZ
instruction worker. External scratch paths are recorded absolutely; the default
session-log paths and execution environment behavior are unchanged. The worker
retains compressed ordered stderr, statistics, stdout and execution metadata
before its marked scratch cleanup. It does not delete ordinary session logs.
CPU child-process tests cover the destination and unaffected default behavior;
the actual SOTTR one-pipeline compiler pilot exercised this path on Navi32.

## Known problems, costs, and things I would flag

Explicit scratch-log callers own retention and cleanup; the recorder itself
does neither. Source identities including this module changed, so historical
benchmark validation remains evidence for its recorded source epoch.
