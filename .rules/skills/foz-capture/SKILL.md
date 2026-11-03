---
name: foz-capture
description: Preserve Steam shader caches or update the merged corpus before an authorized game/cache operation.
---

Read `.rules/PROJECT.md` and the active input freeze; do not rebuild beneath a run.
Use the project tcc CLI and shared lease: collect --check, collect for the selected
game, then corpus build if changed. Inspect --help for actual supported arguments.
Before a destructive game/cache action, use the deep/hash check; size equality does
not prove preservation. Collection does not itself authorize uninstalling anything.
Capture-source classes do not prove draw-time use or the exact compiling environment.
Steam libraries and corpus selection have existing owners; never select by mtime.
