"""Validate the reconstructed-index chain and its wrong-address control."""

from microbench.mechanisms import explore


def test_index_chain_matches_independent_sequence_and_rejects_fault():
    salt = 0xA5A5A5A5
    for log2 in (12, 20):
        mask = (1 << log2) - 1
        for gid in range(64):
            base = (gid * 64) & mask
            current = bad_current = base
            found_fault = False
            for step in range(256):
                intended = (base + step * 67) & mask
                assert current == intended
                word = (current * 4) ^ salt
                current = (((word ^ salt) >> 2) + 67) & mask
                wrong_word = ((bad_current ^ 1) * 4) ^ salt
                found_fault |= wrong_word != ((intended * 4) ^ salt)
                bad_current = (((wrong_word ^ salt) >> 2) + 67) & mask
                assert 0 <= current <= mask and 0 <= bad_current <= mask
            assert found_fault


def test_ladders_use_matching_probe_sizes():
    ladders = explore.definition()["ladders"]
    for suffix, log2 in (("small", 12), ("large", 20)):
        ladder = ladders[f"MB-032-{suffix}"]
        assert ladder["values"] == [0, 1]
        assert ladder["fixed"]["WSET_LOG2"] == ladder["probe_log2"] == log2
        assert ladder["probe_pattern"] == "index"
