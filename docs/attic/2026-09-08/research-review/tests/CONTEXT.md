# `tests/` — tripwires, not coverage

> Human context. Read this before the code, not instead of it.
> **Update obligation:** any change under `tests/` updates this file in the same
> commit. See REPOCONTEXT.md § "Folder CONTEXT.md protocol".

## Why this folder exists

There was no test suite until 2026-09-02, while AGENTS.md §6 instructed running
one as a baseline before every change. That gap was tolerable while the tooling
was being written by hand and checked by eye. It stops being tolerable the
moment a sweep replays tens of thousands of pipelines unattended, because the
failure mode that matters here is not a crash.

**Every test in this folder guards a function whose failure produces plausible
wrong numbers rather than an error.** That is the selection rule. A function
that crashes when it breaks does not need a test; the crash is the test.

Three such functions are known, and two of them have already broken once:

| guarded | what a silent failure produces |
|---|---|
| `config.profile_env()` | an A/B where one side reused a warm pipeline cache — a comparison that is wrong and looks right |
| `analysis.stats._classify_column()` | a column silently holding the wrong number (`Driver pipeline hash` shadowing `pipeline_hash`; `Pre-Sched VGPRs` shadowing `vgprs`) — both are real bugs that happened |
| `analysis.pairing` legality | a pairing verdict that disagrees with the hardware, which would misattribute every lost VOPD pair |

## What is deliberately not here

No coverage target. No tests for `Session` beyond a schema round-trip, no tests
for anything that talks to a GPU, Steam or the filesystem outside `tmp_path`.
Those need hardware and a human; they are what the null-verification protocol is
for, and it lives in the measurement layer rather than here.

## Ground rules a future change must not break

- A test here asserts a **claim from REPOCONTEXT or a CONTEXT.md**, and its
  docstring names which. If a test cannot be traced to a stated rule, either the
  rule is missing or the test is arbitrary.
- No network, no GPU, no Steam, no writes outside `tmp_path`.
- `profile_env` tests must keep asserting the *negative* case too. The bug being
  guarded is a missing `nocache`, and a test that only checks the positive path
  would pass against a function that always appends it.

## Known problems, costs, and things I would flag

1. **`test_profile_env` reads the real `config/profiles/*.toml`.** That is
   intentional — the thing being guarded is that *those specific profiles*
   compute the right environment, so a fixture profile would guard nothing — but
   it means editing a shipped profile can fail a test, which is the point and
   will still be surprising the first time.
2. **Nothing tests the `[bite]` assertions themselves.** A profile can declare a
   bite assertion that is wrong; only running it against the GPU finds that out.
   The test suite checks the assertions are well-formed, not that they are true.
