import contextlib
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from analysis import foz_instruction_worker as owner
from analysis.instruction_inventory import InventoryError
from core.provenance import sha256_file


def setup_worker(tmp_path, monkeypatch):
    compiler, replayer, corpus, icd = (tmp_path / n for n in ('compiler', 'replayer', 'corpus.foz', 'icd.json'))
    for path in (compiler, replayer, corpus):
        path.write_text(path.name)
    icd.write_text(json.dumps({'ICD': {'library_path': str(compiler)}}))
    (tmp_path / 'stock.toml').write_text('profile')
    monkeypatch.setattr(owner.config, 'load_profile_config', lambda _: None)
    monkeypatch.setattr(owner.config, 'profile_env', lambda *args, **kwargs: {'VK_ICD_FILENAMES': str(icd)})
    monkeypatch.setattr(owner.config, 'profiles_dir', lambda: tmp_path)
    monkeypatch.setattr(owner.gpuclock, 'find_amd_device', lambda: SimpleNamespace(device_id='0x747e', device_dir=tmp_path))
    monkeypatch.setattr(owner.gpuclock, 'lease', contextlib.nullcontext)
    monkeypatch.setattr(owner.foz, 'replayer_identity', lambda: {'path': str(replayer)})
    monkeypatch.setattr(owner.foz, 'payload_pipeline_hashes', lambda _: {'0000000000000001', '0000000000000002'})
    monkeypatch.setattr(owner.fozgraph, 'write_whitelist', lambda corpus, out, picked: out.write_text('\n'.join(sorted(picked))))
    monkeypatch.setattr(owner.gpuguard, 'dmesg_mark', lambda: 0)
    monkeypatch.setattr(owner.gpuguard, 'scan_for_reset', lambda _: (False, []))
    monkeypatch.setattr(owner.shutil, 'disk_usage', lambda _: SimpleNamespace(free=30 * 1024 ** 3))
    session = SimpleNamespace(game='game', steps=[], record_artifact=lambda *args, **kwargs: None)
    calls = []

    def replay(session, step, corpus, stats, env, **kwargs):
        picked = kwargs['whitelist'].read_text().splitlines()
        calls.append(picked)
        stats.write_text('Pipeline hash\n' + '\n'.join(picked) + '\n')
        log = kwargs['log_dir']
        log.mkdir()
        (log / f'{step}.stderr.log').write_text('disasm:\nBB0:\nv_add_f32_e32 v0, v1\n\n' * len(picked))
        (log / f'{step}.stdout.log').write_text('compiled')
        session.steps.append({'name': step, 'returncode': 0})
        assert kwargs['threads'] == 1 and kwargs['single_process']
        assert kwargs['overall_timeout_s'] == 120 and 'nocache' in env['RADV_DEBUG']
        return SimpleNamespace(returncode=0, failure_count=0)

    monkeypatch.setattr(owner.foz, 'replay_stats', replay)
    return session, corpus, tmp_path / 'inventory', calls


def test_worker_resumes_to_complete_without_recompiling_and_keeps_records(tmp_path, monkeypatch):
    session, corpus, root, calls = setup_worker(tmp_path, monkeypatch)
    first = owner.process(session, corpus, root, batch_size=1)
    assert first['status'] == 'pending' and first['covered_payload_pipelines'] == 1
    second = owner.process(session, corpus, root, batch_size=1)
    assert second['status'] == 'complete' and second['covered_payload_pipelines'] == 2
    third = owner.process(session, corpus, root, batch_size=1)
    assert third['batches_this_invocation'] == 0 and len(calls) == 2
    assert not list((root / 'staging').iterdir())
    assert len(list((root / 'compile-records').glob('*/execution.json'))) == 2
    for path in (root / 'compile-records').glob('*/stats.csv'):
        assert path.read_text().splitlines()[1].startswith('000000000000000')
    pointer = json.loads((root / 'current.json').read_text())
    for job in pointer['games']['game']['jobs'].values():
        artifact, receipt = owner.compiled._checked(root, job)
        assert receipt['stats_sha256'] in {sha256_file(p) for p in (root / 'compile-records').glob('*/stats.csv')}
        assert Path(artifact['ordered_assembly']).is_file()


@pytest.mark.parametrize('failure', ['reset', 'unknown_reset', 'replay', 'missing', 'disk'])
def test_worker_failure_never_marks_processed_and_preserves_attempt(tmp_path, monkeypatch, failure):
    session, corpus, root, _calls = setup_worker(tmp_path, monkeypatch)
    replay = owner.foz.replay_stats
    if failure in ('reset', 'unknown_reset'):
        monkeypatch.setattr(owner.gpuguard, 'scan_for_reset', lambda _: (True if failure == 'reset' else None, []))
    elif failure == 'disk':
        monkeypatch.setattr(owner.shutil, 'disk_usage', lambda _: SimpleNamespace(free=19 * 1024 ** 3))
    else:
        def broken(*args, **kwargs):
            result = replay(*args, **kwargs)
            if failure == 'replay':
                result.returncode = 1
            else:
                args[3].write_text('Pipeline hash\n0000000000000003\n')
            return result
        monkeypatch.setattr(owner.foz, 'replay_stats', broken)
    with pytest.raises((InventoryError, owner.index.FozIndexError)):
        owner.process(session, corpus, root, batch_size=1)
    assert not (root / 'current.json').exists()
    if failure != 'disk':
        assert list((root / 'staging').glob('*/attempt.json'))


def test_corpus_build_triggers_bounded_worker(tmp_path, monkeypatch):
    import cli

    index = tmp_path / 'corpus.json'
    index.write_text(json.dumps({'slug': 'game', 'sha256': 'b' * 64}))
    result = SimpleNamespace(slug='game', index_path=index, source_count=1,
                             foz_path=tmp_path / 'corpus.foz', gain=lambda _: (1, 1))
    monkeypatch.setattr(cli.corpus_mod, 'build', lambda slug, force: result)
    monkeypatch.setattr(cli.paths_mod, 'data_dir', lambda: tmp_path)
    monkeypatch.setattr(cli.session_mod.Session, 'create', lambda *args: SimpleNamespace(close=lambda: None))
    calls = []
    monkeypatch.setattr(owner, 'process', lambda *args, **kwargs: calls.append(kwargs) or {'status': 'pending'})
    assert cli.cmd_corpus_build(SimpleNamespace(game='game', force=False, inventory_batches=1)) == 0
    assert calls == [{'max_batches': 1}]
    def fail(*args, **kwargs):
        raise InventoryError('failed pilot')
    monkeypatch.setattr(owner, 'process', fail)
    assert cli.cmd_corpus_build(SimpleNamespace(game='game', force=False, inventory_batches=1)) == 1
    assert index.is_file()
