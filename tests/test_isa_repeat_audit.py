"""Repeat audit compares the same frozen listing under both counting rules."""

import pytest

from analysis import isa_repeat_audit as audit


def test_tables_compare_same_shader_before_and_after_expansion():
    dump = ("Compute Shader\ndisasm:\nBB0:\n\ts_buffer_load_b64 s[0:1], s[4:7], s2\n"
            "\tv_add_f32 v0, v0, v1\n\t(then repeated 2 times)\n\ts_endpgm\n\n")
    old, new = audit.tables(dump, "fixture")
    assert old.iloc[0].instructions == 3 and new.iloc[0].instructions == 5
    assert old.iloc[0].smem_loads_p100 == pytest.approx(100 / 3)
    assert new.iloc[0].smem_loads_p100 == pytest.approx(20)


def test_sample_requires_valid_unique_normalized_hashes(tmp_path):
    path = tmp_path / "stats.csv"
    path.write_text("pipeline_hash\n0000000000000001\n0000000000000002\n")
    assert audit.sample_hashes(path, 10, 0) == {"0000000000000001", "0000000000000002"}
    path.write_text("pipeline_hash\n1\n0000000000000001\n")
    with pytest.raises(audit.IsaRepeatAuditError, match="duplicate"):
        audit.sample_hashes(path, 10, 0)
    path.write_text("pipeline_hash\nnot-hex\n")
    with pytest.raises(audit.IsaRepeatAuditError, match="malformed"):
        audit.sample_hashes(path, 10, 0)
