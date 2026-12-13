# `shader_extractor/` — getting real shaders out of real games

`foz.replay_stats` scans recorded stderr line by line when counting failure/timeout
messages, so an assembly audit does not load the entire log merely to count them.

> Human context. Read this before the code, not instead of it.
> **Update obligation:** any change under `src/shader_extractor/` updates this
> file in the same commit. See REPOCONTEXT.md § "Folder CONTEXT.md protocol".

## Why this package exists

The thesis needs shaders that shipped games actually compile — not synthetic
ones. Getting them could have meant hooking Vulkan, injecting layers into
Proton, or parsing driver dumps. All three were tried and all three failed
(32-bit pre-loader panics, VKD3D allocator collisions, multi-GB text dumps).

The approach that works needs no instrumentation at all: **Steam's own Fossilize
layer already records every pipeline every game creates.** Playing the game *is*
the capture step. This package's whole job is to find those databases, copy them
somewhere durable before Steam wipes them, and slice them into something small
enough to analyse.

## The one conceptual trap

A `.foz` records pipeline **creation**, not draws. A pipeline in the database was
compiled at some point; it was not necessarily used in the frame you care about,
and the database says nothing about scene state. RenderDoc frames are the only
ground truth for "this shader was on screen". Never let a `.foz` claim otherwise
in writing.

The second trap is the same shape: a hash that is new in an after-snapshot was
not necessarily created by your run. Steam can download its community pre-built
cache *mid-session* — this was observed live with Metro EE, where a 142 MB
pre-cache landed while the benchmark was running. That is why `delta()` reports
`new` and `run_created` as separate numbers, and why thesis analysis uses
`run_created`.

## The files

### `foz.py` — every operation on a Fossilize database

`snapshot()` copies the game's caches into the session, labelled `before` or
`after`. `delta()` diffs the hash sets per tag (modules / graphics / compute /
raytracing) and writes `delta.json`. `extract()` builds a scene-scoped
`scene.foz`. `replay_stats()` runs the replayer with `--enable-pipeline-stats`.
`disasm()` pulls the RDNA ISA for one pipeline.

**The module docstring is the most valuable thing in this package**, and it is
not documentation of the code — it is documentation of the *tools*, learned the
hard way against a real 129 MB Remnant II database:

- `fossilize-prune --skip-<type>` is reliable for hundreds of hashes and
  silently wrong for thousands. Skipping all-but-one of 5,035 graphics hashes
  left 78 survivors instead of 1. Do not build a keep-only-N database by
  skipping the complement.
- `fossilize-prune --filter-<type>` *does* guarantee the requested hashes
  survive, but drags along ~77–87 unrelated pipelines regardless of what you
  asked for — even a nonexistent hash produced ~77 survivors.
- `fossilize-disasm` accepts a `.foz` directly, despite its own `--help` saying
  it wants `state.json`. Its `--filter-<type>` has *different* semantics from
  prune's: exactly the one requested pipeline, no companions.
- `--target isa` emits three sections per file — NIR, ACO IR, and Final
  Assembly. The last one is the real RDNA ISA that Phase 4 will parse.

That block is why `extract()` chooses filter over skip and then verifies
presence with a hard error. Silent data loss in a scene database would poison
every number downstream, so it crashes instead.

### `collect.py` — save the corpus before Steam eats it

Shader caches live on the game's own drive and Steam wipes them whenever it
feels like it. `collect` copies them into `data/foz/<slug>/` with a sha256
verify on every file and a `manifest.json` recording where each came from.

It classifies every file into three kinds that are **not interchangeable as
evidence**:

- `run_recorded` (`steamapp_pipeline_cache.foz`, and the layer's raw
  `steamapprun_pipeline_cache.<hex>.<n>.foz`) — recorded by launches on this
  machine. The only class that proves the local GPU and driver compiled it.
- `steam_precache` (`steam_pipeline_cache.foz`, top level **or** inside a
  `steamapprun_pipeline_cache.<hex>/` directory) — Steam's downloaded community
  cache. Usable shader *material*, never evidence of what this machine ran.
- `whitelist` — Valve's curated set.

**Corrected 2026-10-07.** The rule used to call everything under `steamapprun_*`
run-recorded, by directory. Steam stores its download for that launch
configuration in the same directory, so kh3's 83,283 "local" graphics pipelines
were 5 recorded here plus the download, and a top-level `steamapp_pipeline_cache.foz`
(peak, sottr) was called precache. The evidence is a device fact: RDNA3 has no D24
depth format and vkd3d-proton/DXVK substitute D32S8, so nothing that ran here can
attach D24. Across 11 titles the downloaded files hold D24 pipelines (re6 193,369,
sottr 37,009, kh3 7,675) and every local recording holds none. `classify` now reads
the file's own basename (the part after the last `__` of an archived flat name);
`corpus.reindex` / `tcc corpus reindex` recomputes built indexes without re-merging.
Stats tables and observations written before the reindex carry the old labels.

Everything else in a shadercache is deliberately skipped, and the reasons are
concrete: `mesa_shader_cache_sf` is RADV's compiled-blob cache rather than
pipeline create-infos, `replay_cache.*` is the replayer's own output, and
`transcoded_video.foz` is video — PRAGMATA ships 1.2 GB of it.

### `collect.py` (second half) — "is it safe to uninstall this game?"

`check_game()` / `check_all()`, surfaced as `tcc collect --check`.

This exists because **uninstalling a game deletes its shadercache, and there is
no way to regenerate one** except reinstalling and replaying the same scenes.
The question "did I already save this?" has to be answerable *before* the disk
is freed. `tcc collect` could always copy; nothing could tell you what was still
at risk.

Every live cache file is compared against the collection in `data/foz/<slug>/`
and the game lands in one of six states. Three of them are safe —
`current` (everything copied), `archived` (no live cache left, the copy is all
there is), `no_cache` (never played) — and the command exits 1 if any game is
in the other three, so it can gate a script.

Two design decisions worth knowing:

- **A `manifest.json` is not a backup; the copied files are.** The index skips
  any manifest entry whose destination file is missing or the wrong size, so a
  manifest left behind by a deleted collection reads as "not collected" rather
  than as a false guarantee.
- **Identity is the path below `steamapps/`, not the absolute source path.**
  Manifests record absolute paths and those rot — the SataSSD library moved from
  `/media/methos/SataSSD` to `/mnt/SataSSD`, which made four games look entirely
  uncollected when they were byte-for-byte complete. Everything below
  `steamapps/` is assigned by Steam and survives a remount.

Size is the default comparison because the shallow check sweeps the whole
30.73 GB corpus; `--deep` re-hashes every live file instead. Verified agreeing
on 2026-08-03: `eldenring` and `solcesto` came out `current` under both,
`control` and `guardians-galaxy` `stale` under both. Re-verified on 2026-09-08
for the four titles added that day (`onimusha`, `sottr`, `armoredcore6`,
`007firstlight`): all `current` under `--deep`. The archive size stated here was
22.95 GB until 2026-09-08; that figure had gone stale before those titles were
added and is now measured.

### `corpus.py` — every `.foz` for a game, merged, provenance intact

Analysis used to run against **one** arbitrarily-chosen database. Measured
2026-08-03, that discards 52% of re6, 50% of remnant2 and 42% of helldivers2 by
size. In pipelines: cyberpunk2077's best single file holds 19,316 graphics
pipelines, the merge holds **23,365** (+21.0%); kh3 goes 83,283 → **99,493**
(+19.5%).

Merging is safe because Fossilize databases are content-addressed — merging N
files yields the **union** of their hashes, never the concatenation. Verified:
remnant2's two files hold 5,035 and 5,038 graphics pipelines and merge to 5,038,
not 10,073.

**The catch this module exists to solve.** Merging erases the file boundary that
distinguished `run_recorded` from `steam_precache` — the distinction the whole
evidence chain rests on. So the hash → provenance index is built *before* the
merge and persisted beside the corpus, and `analysis/stats.py` joins it back on
as a `provenance` column. You get the coverage of every file **and** keep the
ability to say "this pipeline was compiled on this machine". (The kh3 figure once
quoted here, 83,288 run_recorded, came from the directory rule corrected above.)

`data/foz/` is the verified archive and is never mutated: the largest source is
*copied* to become the merge base, because `fossilize-merge-db` appends into its
first argument and starting from the largest file minimises I/O. Building is
per-game and explicit — the merged corpus roughly duplicates the archive on disk
(~31 GB for all 22 games).

### The patched replayer — why stats replays use `fossilize-replay-tcc` (2026-10-06)

Stock `fossilize-replay` creates its Vulkan device from the database's recorded
application and **intersects** device features with what that application recorded,
so pipeline keys match the game's. Capture layers older than these databases did not
record descriptor-buffer features, yet the databases contain layouts created with
`DESCRIPTOR_BUFFER_BIT_EXT`. The stock replayer therefore disabled
`VK_EXT_descriptor_buffer`, rejected those layouts, and dropped every dependent
pipeline as a warning. Sol Cesto replayed 211 of 1,820 graphics pipelines and nobody
saw it, because a stats table of 410 rows looks like a result.

`scripts/build_fossilize_tcc.sh` applies
`scripts/fossilize-patches/0001-promote-descriptor-buffer.patch` to a copy of the
clean upstream and installs `build/install/bin/fossilize-replay-tcc`; the stock binary
is left alone. The patch promotes the feature only when the recording lacks it, the
same workaround Fossilize already applies for robustness2. RADV's compile path does not
read the feature, and the 410 executables both replayers produce are identical on every
compiled metric, so the patch adds coverage without changing measurements.
`foz.replayer_identity()` gives path, binary hash and build record, and every experiment
manifest stores it.

Splitting a database per application was tried and is strictly worse: it recovers
nothing and loses every pipeline that has no application link.

**Patch 0002 (same day).** The replay device is built from the *first* application
record in the database (lowest hash). In mixed databases that record was often
Vulkan 1.1 with no fragment-shading-rate features, so (a) SPIR-V 1.5/1.6 modules from
other applications were rejected and (b) every vkd3d pipeline created with
`RENDERING_FRAGMENT_SHADING_RATE_ATTACHMENT` was refused (onimusha: 27,814 of 28,750).
`0002-promote-api-version-and-fsr.patch` promotes the device API version to the highest
the loader and GPU support, and promotes shading-rate features whenever they were not
recorded. RADV's compile path reads neither. A diagnostic replayer that logs the line
of every rejection was used to find both sites; it is a throwaway build, not a tool.

**Master-process mode.** `replay_stats` passes `--master-process`: work runs in child
processes, and a child that crashes or exceeds the per-pipeline timeout is restarted
past the culprit. Without it one RADV abort killed the whole replay (r6siege: 0 rows).
Upstream master mode also **masks every shader module** of the pipeline that was in
flight when a child crashed or hung, in all restarted children. Every other pipeline
sharing one of those modules then fails as "Invalid graphics create info". On vkd3d
titles, where many pipelines share shaders, one slow compile cost about 470
pipelines (007firstlight lost 6,338 to 30 timeouts). Patch
`0003-no-module-masking-on-restart.patch` stops restarted children from masking; the
master still skips the culprit pipeline itself, so a module that genuinely crashes RADV
costs only the pipelines that actually crash on it.

**Patch 0004.** Each child writes stats to a file named by its index, and a restarted
child reuses that index. Upstream opened it with `DatabaseMode::OverWrite`, so a restart
truncated the file and threw away everything the previous instance had compiled:
007firstlight lost 8,498 replayed pipelines in contiguous runs that ended exactly at
each restart. `0004-append-stats-across-restarts.patch` opens it in append mode.
Because leftovers would now merge into a new table, `replay_stats` refuses to run when
earlier output exists at the same path rather than deleting it.

**Patch 0005 (2026-10-07).** Source 2 (cs2) puts the MESH and TASK stage bits into
every descriptor-set-layout binding mask whether or not it uses mesh shaders. Its
recorded application infos lack mesh-shader features, so the intersection disabled
them and `shader_stage_mask_is_supported()` rejected 14 layouts, which cascaded to
about 1.3 million of cs2's 1.53 million pipelines (12.1% coverage).
`0005-promote-mesh-shader.patch` promotes `meshShader`/`taskShader` when not recorded.
On gfx11 RADV's compile path does not read them; the one key derived from mesh
features (`mesh_shader_queries`) is GFX10_3-only, and `meshShaderQueries` is not
promoted.

**What is genuinely unreplayable here.** cs2's corpus is entirely Steam precache,
recorded on other users' machines, and after patch 0005 it still replayed only 52.5% of
its payload. `fozgraph.py` (below) showed that none of the remainder is a replayer
loss: 414,124 linked pipelines reference graphics-pipeline-library parts the database
does not contain, and 308,587 need a D24 depth format (directly, through a render pass,
or through a library they link) that RDNA3 does not have. Of the 804,098 pipelines this
device can build, 801,526 replayed (99.7%).

**Patch 0006 (2026-10-08, opt-in).** The D24 losses turned out to be recoverable: with
`FOSSILIZE_TCC_REMAP_D24=1` the parser replays `D24_UNORM_S8_UINT` as
`D32_SFLOAT_S8_UINT` and `X8_D24_UNORM_PACK32` as `D32_SFLOAT` (aspects preserved), which
is what vkd3d-proton, DXVK and native titles create on this GPU. RADV reads the format
only as "is there a depth/stencil attachment". Proof on cs2's 78 D24/D32 twin pairs:
27 statistics and the executable hash identical 78/78; with the variable unset the
binary matches the installed replayer 149/149 rows. `foz.remap_d24_active` turns it on
only when `replay_remap_d24` is set **and** `BUILD.json` lists 0006 (otherwise an error);
`fozgraph.DeviceLimits.remapped` keeps those pipelines eligible and flags them
`format_remapped`. **`remap_check.py`** (`tcc corpus remap-check`) re-runs the twin proof
against the *installed* binary and writes `data/verification/d24-remap.<game>.<sha>.json`;
installed and passed 2026-10-09 (binary `d7ca74f4`). Full account:
[docs/REPLAY_COVERAGE.md](../../docs/REPLAY_COVERAGE.md).

**Patch 0007 (2026-10-09).** A child that dies without reporting progress (a timeout
signal handled on a thread that was not compiling) made upstream's master abandon its
whole remaining range: 007firstlight lost 2.1% to one such death, and in cs2 a range is
~100k pipelines. 0007 restarts the same range up to twice before giving up.
`scripts/check_replayer_restart.sh` kills a child at start: 2,741 of 5,367 rows without
the patch, 5,367 with identical statistics with it.

### `fozgraph.py` — which pipelines this device can build at all (2026-10-07)

Reads the stream archive directly (16-byte magic; per entry a 40-hex tag+hash, a
16-byte header, a zlib JSON payload), resolves every pipeline's references
(libraries, derivative base, render pass, layout, modules) and its depth/stencil
attachment formats, and labels each payload pipeline eligible or not, with the reason.
The unsupported formats come from `vulkaninfo` under the replay's own ICD, never from
a list in code. The rule is one-sided: only what is provably unbuildable leaves the
denominator; color formats, device features and extensions are not judged, so their
losses stay visible. The table is cached beside the corpus
(`corpus.eligibility.csv` + `.json` key of size, mtime, scanner version and format
set); cs2's 5.5 GB scan takes 52 s once.

**Shader capabilities (scanner v2, same day).** peak still read ~86% eligible: 4,529 of
its modules declare `RawAccessChainsNV` (SPIR-V 5414), which vkd3d-proton emits only on
NVIDIA, and the replayer rightly rejects them here. Modules are stored as JSON, NUL,
then LEB128-varint SPIR-V words; `module_capabilities` decodes just the leading
OpCapability/OpExtension section (at most 64 KB decompressed per module). Only the
capabilities in `CAPABILITY_EXTENSIONS` are judged (float8, NV invocation reorder, NV
raw access chains, NV cooperative-matrix-2), each blocked only when the device does not
expose the extension that provides it (`device_limits`, one `vulkaninfo` read giving
both formats and extensions). A capability outside the map is never judged, so its
loss stays visible as loss; the map grows only from replay-log evidence.

**`write_whitelist()`** writes a hash-only replay whitelist of chosen pipelines plus every
parent they link; `fossilize-replay --on-disk-replay-whitelist <wl> --on-disk-replay-whitelist-mask
pipeline` then compiles only those from the full corpus (cs2's iteration set: 11 MB instead of
a multi-GB subset copy).

**`subset()`** writes a self-contained database of chosen pipelines plus everything they
reference (parents, render passes, layouts, set layouts, immutable samplers, modules),
each entry copied byte for byte. It exists because `fossilize-prune` keeps every library
pipeline of a GPL title; it turned the 0006 proof into a 600 KB replay.

**How the causes were found.** A throwaway diagnostic build logs the source line of
every `return false` in `fossilize_feature_filter.cpp` (and, where needed, the values
involved), run single-process because master-mode children log quietly. Every patch
above came from one such histogram; none was guessed.

**`payload_pipeline_hashes()`** is the coverage denominator: graphics, compute and
ray-tracing entries that carry a payload. Steam whitelist entries are hash-only and
cannot be replayed by anyone, so they are excluded rather than counted as losses.
The listing is parsed by one compiled regex, which also rejects the two
`Total size` trailer lines that earlier parsers counted as a pipeline named
`Total` (a +1 error in every denominator). On cs2's 1.5M lines the regex takes
1.6 s; pandas `.str` methods took 6.1 s because without pyarrow they run per
element in Python. String-heavy parsing here is chosen by measurement, not by
library: pandas wins for numeric CSV columns (the C parser), not for text.

### `resolve_foz()` in `foz.py` — the one selection rule

Which database a command analyses, with a documented precedence: explicit path →
`data/corpus/<game>/corpus.foz` → `<session>/foz/scene.foz` → the single file in
`after/` → the single import. **Never by mtime.** Two functions used to answer
this question independently, and one picked the newest file — so the same
session could be analysed against different databases by two commands, and
re-running months later could silently select different input.

`extract()` deliberately passes `use_corpus=False`: scene extraction scopes
*down* from one captured database and must not silently widen to the corpus.

## Ground rules a future change must not break

- Cache lookup goes through `launcher/steam.py`. Never glob `~/.local/share/Steam`
  directly: games live across several library folders and each game's cache is
  in *its own* library.
- Both layouts must keep working — new `fozpipelinesv6/steam_pipeline_cache.foz`
  and legacy `steamapprun_pipeline_cache.<hex>/steamapp_pipeline_cache.foz`.
- The `steamapprun` marker must survive any renaming during copy, or
  `run_created` becomes meaningless.

## Known problems, costs, and things I would flag

1. **`delta()` shells out to `fossilize-list` once per file per tag** — four tags
   across every before and after file, each a full pass over a possibly multi-GB
   database — and caches nothing. On the 30.73 GB corpus this dominates runtime,
   and re-running recomputes everything.
2. **`scene.foz` is a superset and must never be called "the scene".**
   `extract()` knowingly accepts prune's ~77–87 bonus pipelines because stats and
   disasm only need the requested hashes present. Fine for tooling, wrong in a
   sentence: filter the stats table by the requested hash list before writing
   anything about it.
3. **Manifests still record absolute source paths.** `check_game()` works around
   it by comparing the path below `steamapps/` (the SataSSD moving from
   `/media/…` to `/mnt/…` made four games look entirely uncollected), but
   `collect_game()` keeps writing mount-dependent paths, so any future consumer
   of `manifest.json → files[].source` inherits the same rot.
4. **`check_game()` cannot see content drift that preserves size.** The default
   comparison is size-only; a cache rewritten to exactly the same length with
   different contents reads as `current`. Run `--deep` before a bulk uninstall.
5. **Building a corpus roughly duplicates the archive on disk** — ~31 GB if built
   for all 22 games. It is per-game and explicit for that reason, but there is no
   `tcc corpus rm`, so cleanup is manual.
6. **`corpus.py` imports `_tool` from `foz.py`** — a private name across module
   boundaries. It works and it is one import, but it is the kind of coupling that
   should become a real export if a third caller appears.

## Bounded instruction-inventory replay (2026-11-09)

`foz.replay_stats` now permits a temporary log directory and explicit whole-run
timeout, used by `analysis.foz_instruction_worker` for bounded single-thread stock
compilation. Default callers retain their existing log destination and timeout.
The worker uses this existing owner, recorded environments and the device lease;
it validates exact selected/stats pipeline IDs, emitted-body counts and reset state
before indexing counts. Successful temporary output is reduced only after retained
evidence exists. A real SOTTR one-pipeline/two-body pilot passed, and its repeated
worker invocation performed no new compilation. `corpus build` triggers a bounded
batch by default, with a zero-budget queue-only option.

## Known problems, costs, and things I would flag

Unsupported or failed payload pipelines remain in the coverage denominator. The
pilot covers 1/81,659 SOTTR payload IDs; complete-corpus processing has not run.
Body/statistics-row equality is not an individual executable/body identity proof.
