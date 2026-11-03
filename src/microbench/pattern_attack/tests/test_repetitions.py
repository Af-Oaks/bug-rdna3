"""Compressed ISA instructions must affect pattern hashes and features."""

import pytest

from microbench.pattern_attack import qualify, run


def test_repeat_expansion_matches_explicit_code_and_counts():
    instruction = "v_add_f32_e32 v0, v0, v1 ; 06000200"
    compressed = f"BB0:\n{instruction}\n(then repeated 2 times)\n"
    expanded = "BB0:\n" + (instruction + "\n") * 3
    assert qualify.machine_code(compressed) == qualify.machine_code(expanded)
    assert qualify.machine_code(compressed) != qualify.machine_code(instruction)
    assert qualify.features(compressed, {}, 32)["valu_add"] == 3
    assert qualify.features(compressed, {}, 32)["instructions"] == 3


def test_repeated_loads_contribute_to_wait_distance_and_loop_count():
    asm = "BB0:\ns_load_b32 s0, s1, 0\n(then repeated 1 times)\nbuffer_load_b32 v0, v1, s[0:3], 0\n(then repeated 1 times)\ns_waitcnt vmcnt(0)\ns_branch BB0\n"
    f = qualify.features(asm, {}, 32)
    assert f["loop_pointer_loads"] == 2 and f["vmem_loads"] == 2
    assert f["vmem_to_next_wait_n"] == 2 and f["vmem_to_next_wait_mean"] == 1.5


@pytest.mark.parametrize("text", ["(then repeated 1 times)", "v_add_f32 v0, v0, v1\n(then repeated 99999 times)",
                                   "v_add_f32 v0, v0, v1\n(then repeated x times)"])
def test_malformed_repeat_is_rejected(text):
    with pytest.raises(run.PatternAttackError, match="repeated-instruction"):
        qualify.machine_code(text)
