---
name: foz-capture
description: Save Steam shader caches into the corpus before they are lost. Use after any gameplay session, before uninstalling or verifying any game, before any corpus-wide analysis, or whenever the user mentions collecting/capturing .foz, shader caches, shadercache, pipeline caches, or asks whether it is safe to uninstall a game.
---

# Capturing `.foz` before Steam eats it

## Why this is urgent rather than routine

A `.foz` records every Vulkan pipeline a game created. **Uninstalling a game
deletes its shadercache, and there is no way to regenerate one** except
reinstalling and replaying the same scenes. Steam also wipes caches on its own
schedule and downloads community pre-built caches mid-session — that was
observed live during a Metro EE benchmark, where a 142 MB pre-cache landed while
the run was in progress.

So the question "did I already save this?" has to be answerable *before* the
disk is freed, and the answer has to come from the copied files, not from a
manifest that claims they exist.

## The procedure

Run from the repo root, with `./build/venv/bin/tcc`.

**1. Ask what is at risk.**

```
tcc collect --check
```

Six states per game. Three are safe — `current`, `archived`, `no_cache` — and
the command exits 1 if any game is in the other three. Read the list before
doing anything: a game reported `stale` may simply have grown since the last
collection, and the response to that differs from the response to a game whose
cache is about to be deleted.

**2. Copy what is not saved.**

```
tcc collect --game <slug>[,<slug>...]      # or omit --game for all configured
```

Every file is sha256-verified on arrival and recorded in
`data/foz/<slug>/manifest.json` with where it came from. Files are classified
into three kinds that are **not interchangeable as evidence**:

- `run_recorded` (`steamapprun_*`) — compiled by launches on this machine. The
  only class that proves the local GPU and driver produced it.
- `steam_precache` — possibly Steam's downloaded community cache. Usable shader
  *material*, never evidence of what this machine ran.
- `whitelist` — Valve's curated set.

**3. Rebuild the merged corpus for anything that changed.**

```
tcc corpus build --game <slug>
```

Merging is safe: Fossilize databases are content-addressed, so merging N files
yields the union of their hashes, never the concatenation. It matters more than
it sounds — analysing one arbitrarily-chosen file discards up to 52% of a game's
pipelines, and on Sol Cesto the single file used for the published 2026-08-21
ablation held 158 graphics pipelines against 1,818 in the merge.

**4. Report honestly.** Say what moved, what is still at risk, and what is now
safe to uninstall. Never report "safe" from a size-only comparison before a bulk
uninstall — `--check` compares sizes by default, and a cache rewritten to the
same length reads as `current`. Use `--deep` first:

```
tcc collect --check --deep
```

## Order that matters

**Collect before analysing, always.** Running a corpus-wide analysis and *then*
collecting means re-running the analysis, because the corpus changed underneath
it. If the user asks for both, collect first.

## What not to do

- Do not resolve caches by globbing `~/.local/share/Steam`. Games live across
  several library folders and each game's cache is in *its own* library; go
  through `tcc`, which uses `steam.library_folders()`.
- Do not treat every new hash in a before/after delta as created by the run.
  Steam can download a pre-cache mid-session. Use `run_created`, not `new`.
- Do not claim a `.foz` reconstructs scene state or that a pipeline in it was
  ever drawn. It records pipeline **creation**. RenderDoc is the only ground
  truth for "this shader was on screen".
