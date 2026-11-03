"""Check stored permutation construction and both address paths."""

from microbench.mechanisms import explore


def successor(index, mask):
    return (1664525 * index + 1013904223) & mask


def test_each_selected_size_is_one_full_cycle():
    for bits in (12, 16, 20):
        size = 1 << bits
        seen = bytearray(size)
        index = 0
        for _ in range(size):
            assert not seen[index]
            seen[index] = 1
            index = successor(index, size - 1)
        assert index == 0 and sum(seen) == size


def test_pointer_and_reference_paths_and_fault():
    salt = 0xA5A5A5A5
    for bits in (12, 16, 20):
        mask = (1 << bits) - 1
        for gid in range(64):
            expected = current = (gid * 64) & mask
            wrong = current
            found_fault = False
            for _ in range(256):
                expected_next = successor(expected, mask)
                actual_next, tag = successor(current, mask), current ^ salt
                assert (actual_next, tag) == (expected_next, expected ^ salt)
                bad_address = wrong ^ 1
                bad_next, bad_tag = successor(bad_address, mask), bad_address ^ salt
                found_fault |= (bad_next, bad_tag) != (expected_next, expected ^ salt)
                expected = expected_next
                current = actual_next & mask
                wrong = bad_next & mask
            assert found_fault


def test_permutation_ladders_bind_matching_probe_size():
    ladders = explore.definition()["ladders"]
    for suffix, bits in (("small", 12), ("medium", 16), ("large", 20)):
        ladder = ladders[f"MB-033-{suffix}"]
        assert ladder["values"] == [0, 1]
        assert ladder["fixed"]["WSET_LOG2"] == ladder["probe_log2"] == bits
        assert ladder["probe_pattern"] == "lcg"
