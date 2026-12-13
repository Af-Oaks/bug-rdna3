
import pytest

from analysis.instruction_inventory import InventoryError
from analysis.replay_instruction_inventory import assembly_counts, collect, write_snapshot


def test_assembly_counts_preserves_repeat_pair_and_bad_decode(tmp_path):
    path = tmp_path / '7_0.txt'
    path.write_text('### pipeline 7 executable 0 stages 1 subgroup 32\nBB0:\n'
                    'v_add_f32_e32 v0, v1, v2\n(then repeated 2 times)\n'
                    'v_dual_add_f32 v0 :: v_dual_mul_f32 v1\n(invalid instruction) ; 123\n')
    counts, info = assembly_counts(path, 7, 0)
    assert counts['v_add_f32_e32'] == 3
    assert counts['v_dual_mul_f32'] == counts['invalid_instruction'] == 1
    assert info['subgroup'] == 32
    with pytest.raises(InventoryError, match='header'):
        assembly_counts(path, 8, 0)


def test_event_weighting_and_missing_coverage(tmp_path, monkeypatch):
    from analysis import replay_instruction_inventory as owner

    isa = tmp_path / 'isa'
    isa.mkdir()
    (isa / '1_0.txt').write_text('### pipeline 1 executable 0 stages 1 subgroup 32\nBB0:\nv_add_f32_e32 v0, v1\n')
    (isa / '2_0.txt').write_text('### pipeline 2 executable 0 stages 1 subgroup 32\nBB0:\ns_waitcnt vmcnt(0)\n')
    for name in ('meta.json', 'pipelines.jsonl', 'events.bin'):
        (tmp_path / name).write_bytes(b'fixture')
    executable = {'stages': 1, 'subgroup': 32, 'name': 'compute'}
    data = {'meta': {}, 'pipelines': {1: {'executables': [executable]}, 2: {'executables': [executable, executable]}},
            'events': [{'pipeline': 1, 'kind': 'dispatch'}] * 3 + [{'pipeline': 2, 'kind': 'draw'}]}
    monkeypatch.setattr(owner.drawtime, 'load', lambda _: data)
    table, summary, manifests = collect(tmp_path, 'game', 'replay', {'v_add_f32': 'MB-test'})
    first = table.set_index('mnemonic').loc['v_add_f32_e32']
    assert first['static_count'] == 1 and first['static_percent'] == 50
    assert first['command_weighted_count'] == 3 and first['command_weighted_percent'] == 75
    assert len(summary['missing_executables']) == 1
    assert len(manifests) == 2
    write_snapshot(table, summary, manifests, tmp_path / 'result')
    with pytest.raises(FileExistsError):
        write_snapshot(table, summary, manifests, tmp_path / 'result')


def test_automatic_publish_is_idempotent_and_detects_changed_csv(tmp_path, monkeypatch):
    import pandas as pd

    from analysis import replay_instruction_inventory as owner

    frame = pd.DataFrame([{'mnemonic': 's_waitcnt', 'static_count': 1, 'command_weighted_count': 3,
                           'latency_evidence': 'control_or_no_result', 'latency_source': '', 'latency_note': ''}])
    monkeypatch.setattr(owner, 'collect', lambda *args: (frame, {'game': 'ac6'}, [{'sha256': 'a' * 64}]))
    snapshot = owner.publish(tmp_path, 'ac6', 'scene', tmp_path / 'snapshots')
    assert owner.publish(tmp_path, 'ac6', 'scene', tmp_path / 'snapshots') == snapshot
    (snapshot / 'replay-instructions.csv').write_text('changed')
    with pytest.raises(InventoryError, match='changed'):
        owner.publish(tmp_path, 'ac6', 'scene', tmp_path / 'snapshots')


def test_drawtime_isa_cli_automatically_feeds_separate_inventory(tmp_path, monkeypatch):
    from types import SimpleNamespace

    import cli
    from launcher import capture

    session = SimpleNamespace(root=tmp_path, game='ac6')
    monkeypatch.setattr(cli.session_mod.Session, 'load', lambda _: session)
    monkeypatch.setattr(capture, 'replay', lambda *args, **kw: None)
    monkeypatch.setattr(cli, '_drawtime_report', lambda *args: None)
    published = []
    monkeypatch.setattr(cli, '_publish_replay_instructions', lambda s, label: published.append((s.game, label)))
    args = SimpleNamespace(session='test', mode='natural', frames='1-9', amplify='', top='all', isa=True,
                           counters=None, file='scene.gfxr', profile='stock', label='scene1', screenshots=False,
                           inventory_label=None, report_frames=None)
    assert cli.cmd_capture_drawtime(args) == 0
    assert published == [('ac6', 'scene1')]
    args.isa = False
    cli.cmd_capture_drawtime(args)
    assert published == [('ac6', 'scene1')]
