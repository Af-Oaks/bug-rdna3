# `src/microbench/gamecompute/` — recorded game compute pipelines as files

> Human context. Read this before the code, not instead of it.
> **Update obligation:** any change in this folder updates this file in the same change.

## What is here

`extract.py` reads a title's merged Fossilize corpus
(`data/corpus/<game>/corpus.foz`) and writes every recorded compute pipeline to
`data/microbench/gamecompute/<game>/<pipeline_hash>/`:
- `shader.spv`: the module decoded from Fossilize's varint encoding and checked
  by `spirv-val --target-env vulkan1.3 --scalar-block-layout`;
- `pipeline.txt`: a line manifest of the recorded objects (entry point, pipeline
  and flags2 creation flags, push-constant ranges, specialization data, set
  layouts with their flags, binding flags and mutable type lists).

`extract.json` records the corpus hash, every pipeline written and any skipped
one with its reason.

On armoredcore6 (2026-10-25), all 132 compute pipelines extract and validate:
- 114 use vkd3d-proton's descriptor-buffer model;
- 18 use classic descriptor sets;
- 17 bind no descriptors at all.

The scalar-block-layout flag is required: without it, 37 modules fail only the
default std430 alignment rules.

## Status

Extraction only. No executor for these pipelines exists in this repository, and
none was built in this session.
