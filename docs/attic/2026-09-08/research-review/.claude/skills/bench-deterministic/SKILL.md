---
name: bench-deterministic
description: Produce a GPU timing number that is reproducible and provenance-recorded, with no hand-typed step. Use before any M3/shader timing run, any A/B or B/C time comparison, whenever the user mentions benchmarking, timing, ns/dispatch, "is it faster", clock pinning, or a timing result that will not reproduce.
---

# Timing without hand-work

## The failure this prevents

A timing number is only worth the environment it was taken in, and this bench has
two ways to silently poison one.

**Clocks float.** Nothing in `src/`, `bin/` or `config/` touches
`power_dpm_force_performance_level`; it sits at `auto`. The card ramps between
`500Mhz` and `2213Mhz` (`pp_dpm_sclk`) on its own, on thermals and power budget.
Run arm A cold and arm B warm and you have manufactured an effect that belongs to
the cooler, not the compiler.

**Hand-typed environments leave no record.** `RADV_PERFTEST=... ./something` in a
shell produces a number with no `env_snapshot()`, no profile identity, no session.
That number cannot enter any document. There is no later step that rescues it.

## The procedure

### 1 — Refuse if the input is not ready

Timing runs last a long time and a bad one is worse than none.

```bash
./build/venv/bin/tcc doctor
./build/venv/bin/python scripts/lint_repo.py
```

Then confirm all four, and **stop if any fails**: the compute case has declared
inputs and a checkable output; its profile has a passing `[bite]` block (skill
`profile-audit`); the experiment definition is committed; the corpus hash is
recorded. "I will check correctness afterwards" is how a null becomes unusable.

### 2 — Pin the clocks, and record that you did

The card is `card1` (`0x1002:0x747e`, Navi 32 / gfx1101). Root is required.

```bash
C=/sys/class/drm/card1/device
cat $C/power_dpm_force_performance_level              # record the prior value
echo profile_peak | sudo tee $C/power_dpm_force_performance_level
cat $C/pp_dpm_sclk                                    # confirm the state moved
```

Record before/during/after so drift is visible rather than assumed:

```bash
H=$(echo $C/hwmon/hwmon*)
cat $H/temp1_input $H/freq1_input $H/power1_average
```

`profile_peak` trades a hot card for a stable one — that is the correct trade for
a *paired ratio*. **Restore `auto` when finished**; leaving it pinned changes
every later measurement on the machine.

### 3 — Run through the CLI, order-balanced

```bash
./build/venv/bin/tcc session new --game <slug> --scene <scene> --note "<increment id>"
./build/venv/bin/tcc bench shaders --session <id> --game <slug> \
    --compilers <arm-a>,<arm-b> \
    --warmup 50 --iterations 200 --repetitions 4 --batch <n>
```

Alternate the `--compilers` order between blocks (AB, BA, AB, …). A single pass
of A-then-B confounds the contrast with anything that drifts monotonically —
which, with clocks pinned to peak, is temperature.

### 4 — Keep the untrimmed data

`bench shaders` defaults to `--repetitions 4 --trim-worst 1`. METHODOLOGY requires
the **untrimmed paired analysis as primary** and the trimmed statistic only as
sensitivity analysis: identical trimming across arms does not guarantee the bias
cancels. Preserve every repetition. Report the median within-block ratio
`t_treatment / t_control` with a 95% bootstrap interval over **whole blocks**.

### 5 — Read it against the declared margin

The practical-equivalence margin is **2%, declared in advance** and revisable only
before confirmatory data. Interval inside `[0.98, 1.02]` → practical equivalence.
Entirely below `0.98` → resolved improvement. Entirely above `1.02` → resolved
regression. Overlapping → inconclusive, and the honest report is the precision
limit, not another run until the sign changes.

Show the raw interval too, so a real-but-small effect stays visible.

### 6 — Restore and record

```bash
echo auto | sudo tee $C/power_dpm_force_performance_level
./build/venv/bin/tcc session note <id> --text "clocks pinned profile_peak; restored auto; temps <a>→<b>"
./build/venv/bin/tcc session close <id>
```

Then write the increment record (skill `increment`, phase 5).

## What not to do

- Do not compare timings taken under different `power_dpm_force_performance_level`
  values. That is not a compiler result.
- Do not use `--skip-bite` or `--skip-null` to reach a timing run. A profile whose
  knob does not bite produces a null that means nothing.
- Do not treat a zero exit code as correctness. Compute output needs an oracle.
- Do not report absolute ns/dispatch as a property of the GPU. Report the paired
  ratio; the absolute number belongs to this thermal state and these inputs.
- Do not extend a run because the interval has not yet excluded 1.
