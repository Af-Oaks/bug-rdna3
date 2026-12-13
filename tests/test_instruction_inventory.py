from collections import Counter

import pytest

from analysis.instruction_inventory import (
    InventoryError,
    count_dump,
    inventory,
    request_corpus_inventory,
    write_inventory,
)


def test_stream_counts_repeats_pairs_unknown_and_bad_decoding(tmp_path):
    dump = tmp_path / 'asm.log'
    dump.write_text('header\nPixel Shader\ndisasm:\nBB0:\n'
                    '  v_add_f32_e32 v0, v1, v2\n'
                    '  (then repeated 2 times)\n'
                    '  v_dual_add_f32 v0, v1 :: v_dual_mul_f32 v2, v3\n'
                    '  (invalid instruction) ; 1234\n\n')
    counts, info = count_dump(dump)
    assert counts == Counter({'v_add_f32_e32': 3, 'v_dual_add_f32': 1,
                              'v_dual_mul_f32': 1, 'invalid_instruction': 1})
    assert info['shader_bodies'] == 1
    assert info['static_operations'] == 6
    dump.write_text('disasm:\n (then repeated 2 times)\n\n')
    with pytest.raises(InventoryError, match='repeat'):
        count_dump(dump)


def test_multiset_percentages_and_fresh_output(tmp_path):
    frame = inventory({'a': Counter({'v_add_f32_e32': 3, 's_waitcnt': 1}),
                       'b': Counter({'v_add_f32_e32': 1})}, {'v_add_f32': 'MB-test'})
    assert not frame.duplicated(['game', 'mnemonic']).any()
    row = frame[(frame.game == 'a') & (frame.mnemonic == 'v_add_f32_e32')].iloc[0]
    assert row.game_percent == 75
    assert row.aggregate_count == 4
    assert row.aggregate_percent == 80
    assert row.latency_evidence == 'measured_mnemonic_conditions_apply'
    assert frame.loc[frame.mnemonic == 's_waitcnt', 'latency_evidence'].iloc[0] == 'control_or_no_result'
    write_inventory(frame, tmp_path / 'snapshot', {'source': 'test'})
    with pytest.raises(FileExistsError):
        write_inventory(frame, tmp_path / 'snapshot', {})


def test_corpus_request_is_bound_to_hash_and_never_claims_replay(tmp_path):
    import json

    index = tmp_path / 'corpus.json'
    index.write_text(json.dumps({'slug': 'game', 'sha256': 'a' * 64}))
    path = request_corpus_inventory('game', index, tmp_path / 'requests')
    assert json.loads(path.read_text())['status'] == 'waiting_for_recorded_isa'
    assert request_corpus_inventory('game', index, tmp_path / 'requests') == path
    index.write_text(json.dumps({'slug': 'other', 'sha256': 'a' * 64}))
    with pytest.raises(InventoryError, match='identity'):
        request_corpus_inventory('game', index, tmp_path / 'requests')


def test_corpus_build_cli_creates_pending_inventory_request(tmp_path, monkeypatch):
    import json
    from types import SimpleNamespace

    import cli

    index = tmp_path / 'corpus.json'
    index.write_text(json.dumps({'slug': 'game', 'sha256': 'b' * 64}))
    result = SimpleNamespace(slug='game', index_path=index, source_count=1,
                             foz_path=tmp_path / 'corpus.foz', gain=lambda _: (1, 1))
    monkeypatch.setattr(cli.corpus_mod, 'build', lambda slug, force: result)
    monkeypatch.setattr(cli.paths_mod, 'data_dir', lambda: tmp_path)
    assert cli.cmd_corpus_build(SimpleNamespace(game='game', force=False)) == 0
    request = tmp_path / 'analysis/instruction_inventory/requests/game' / ('b' * 64 + '.json')
    assert json.loads(request.read_text())['status'] == 'waiting_for_recorded_isa'
