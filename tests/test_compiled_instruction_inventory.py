import json
from pathlib import Path

import pandas as pd
import pytest

from analysis.compiled_instruction_inventory import ingest
from analysis.foz_compile_index import FozIndexError, create_staging, job_identity
from analysis.instruction_inventory import InventoryError
from core.provenance import sha256_file


def compiled(tmp_path, name='batch', ids=('0000000000000001',), corpus='same corpus'):
    directory = tmp_path / name
    directory.mkdir()
    files = [directory / n for n in ('corpus.foz', 'replayer', 'compiler', 'profile', 'selection', 'environment', 'reader')]
    for path in files:
        path.write_text(path.name)
    files[0].write_text(corpus)
    files[4].write_text('\n'.join(ids) + '\n')
    identity = job_identity(*files)
    dump, stats, coverage = (directory / name for name in ('dump', 'stats.csv', 'coverage.json'))
    dump.write_text('disasm:\nBB0:\nv_mul_f32_e32 v0, v1, v2\n'
                    '(then repeated 2 times)\ns_waitcnt vmcnt(0)\n\n' * len(ids))
    stats.write_text('Pipeline hash\n' + '\n'.join(ids) + '\n')
    payload = {'scope': 'batch', 'status': 'pass', 'requested': len(ids), 'replayed': len(ids),
               'failed': 0, 'missing': 0, 'requested_ids': list(ids), 'replayed_ids': list(ids),
               'selection_sha256': identity['sha256']['selection'], 'threads': 1, 'returncode': 0,
               'assembly_sha256': sha256_file(dump), 'stats_sha256': sha256_file(stats), 'shader_bodies': len(ids)}
    coverage.write_text(json.dumps(payload))
    return identity, dump, stats, coverage


def test_ingestion_skips_repeats_preserves_order_and_cleans_only_marked_staging(tmp_path):
    root = tmp_path / 'inventory'
    identity, dump, stats, coverage = compiled(tmp_path)
    stage = create_staging(root / 'compiled-index', identity)
    (stage / 'compiled.bin').write_bytes(b'compiled temporary')
    first = ingest(root, 'game', identity, dump, stats, coverage, {}, cleanup=True)
    assert first['temporary_bytes_removed'] > 0 and not stage.exists()
    assert dump.is_file() and stats.is_file() and coverage.is_file()
    table = pd.read_csv(first['per_game_csv'])
    assert table['count'].sum() == 4
    assert table.set_index('mnemonic').loc['v_mul_f32_e32', 'game_percent'] == 75
    artifact = json.loads(next((root / 'jobs').glob('*/counts.json')).read_text())
    import gzip

    assert gzip.decompress(Path(artifact['ordered_assembly']).read_bytes()) == dump.read_bytes()
    dump.unlink()  # Reader can reuse its verified derived result without the scratch input.
    second = ingest(root, 'game', identity, dump, stats, coverage, {}, cleanup=True)
    assert second['snapshot'] == first['snapshot'] and second['temporary_bytes_removed'] == 0
    assert len(second['games']['game']['jobs']) == 1


def test_disjoint_batches_aggregate_but_overlap_and_epoch_mixing_are_refused(tmp_path):
    root = tmp_path / 'inventory'
    a = compiled(tmp_path, 'a')
    b = compiled(tmp_path, 'b', ('0000000000000002',))
    ingest(root, 'game', *a, {})
    out = ingest(root, 'game', *b, {})
    assert pd.read_csv(out['per_game_csv'])['count'].sum() == 8
    c = compiled(tmp_path, 'c', ('0000000000000001', '0000000000000003'))
    with pytest.raises(InventoryError, match='overlapping'):
        ingest(root, 'game', *c, {})
    d = compiled(tmp_path, 'd', corpus='new corpus')
    with pytest.raises(InventoryError, match='epoch changed'):
        ingest(root, 'game', *d, {})
    replaced = ingest(root, 'game', *d, {}, replace_game=True)
    assert pd.read_csv(replaced['per_game_csv'])['count'].sum() == 4
    assert len(list((root / 'snapshots').iterdir())) == 3


@pytest.mark.parametrize('fault', ['dump', 'stats_hash', 'stats_ids', 'body_count', 'threads', 'missing', 'duplicate', 'bad_id'])
def test_unbound_incomplete_and_misleading_compilation_cannot_publish(tmp_path, fault):
    identity, dump, stats, coverage = compiled(tmp_path)
    data = json.loads(coverage.read_text())
    if fault == 'dump':
        dump.write_text('changed')
    elif fault == 'stats_hash':
        stats.write_text('changed')
    elif fault == 'stats_ids':
        stats.write_text('Pipeline hash\n0000000000000002\n')
        data['stats_sha256'] = sha256_file(stats)
    elif fault == 'body_count':
        data['shader_bodies'] = 2
    elif fault == 'threads':
        data['threads'] = 4
    elif fault == 'missing':
        data['missing'] = 1
    elif fault == 'duplicate':
        data['requested_ids'] *= 2
    else:
        data['requested_ids'] = [None]
    coverage.write_text(json.dumps(data))
    with pytest.raises((InventoryError, FozIndexError)):
        ingest(tmp_path / 'inventory', 'game', identity, dump, stats, coverage, {})
    assert not (tmp_path / 'inventory/current.json').exists()


@pytest.mark.parametrize('target', ['assembly', 'counts', 'csv', 'stats'])
def test_changed_retained_outputs_cannot_be_reused(tmp_path, target):
    root = tmp_path / 'inventory'
    args = compiled(tmp_path)
    out = ingest(root, 'game', *args, {})
    paths = {'assembly': next((root / 'jobs').glob('*/ordered-assembly.log.gz')),
             'counts': next((root / 'jobs').glob('*/counts.json')), 'csv': out['per_game_csv'],
             'stats': next((root / 'jobs').glob('*/stats.csv'))}
    Path(paths[target]).write_text('changed')
    with pytest.raises((InventoryError, FozIndexError), match='changed'):
        ingest(root, 'game', *args, {})
