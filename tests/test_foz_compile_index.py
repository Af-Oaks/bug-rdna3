import json

import pytest

from analysis.foz_compile_index import (
    FozIndexError,
    cleanup_staging,
    create_staging,
    identity_key,
    job_identity,
    lookup,
    register,
)


def test_selection_identity_receipt_and_owned_temporary_cleanup(tmp_path):
    paths = [tmp_path / name for name in ('game.foz', 'replayer', 'compiler', 'profile', 'selection', 'environment', 'analyzer')]
    for path in paths:
        path.write_text(path.name)
    ids = ['0000000000000001', '0000000000000002']
    paths[4].write_text('\n'.join(ids) + '\n')
    identity = job_identity(*paths)
    index = tmp_path / 'compiled-index'
    stage = create_staging(index, identity)
    (stage / 'compiled.bin').write_bytes(b'discard after checked result')
    with pytest.raises(FozIndexError, match='before'):
        cleanup_staging(index, identity)
    result = tmp_path / 'counts.csv'
    result.write_text('mnemonic,count\nv_add_f32,3\n')
    coverage = tmp_path / 'coverage.json'
    data = {'scope': 'batch', 'status': 'pass', 'failed': 0, 'missing': 0,
            'requested': 2, 'replayed': 2, 'requested_ids': ids, 'replayed_ids': list(reversed(ids)),
            'selection_sha256': identity['sha256']['selection']}
    coverage.write_text(json.dumps(data))
    receipt, created = register(index, identity, result, coverage)
    assert created and lookup(index, identity)['scope'] == 'batch'
    assert register(index, identity, result, coverage) == (receipt, False)
    assert cleanup_staging(index, identity) > 0
    assert result.exists() and coverage.exists() and not stage.exists()
    paths[0].write_text('different corpus')
    assert identity_key(job_identity(*paths)) != identity_key(identity)
    paths[0].write_text('game.foz')
    paths[6].write_text('changed analyzer')
    assert identity_key(job_identity(*paths)) != identity_key(identity)
    result.write_text('changed')
    with pytest.raises(FozIndexError, match='changed'):
        lookup(index, identity)


def test_refuses_unverified_coverage_and_mismatched_selection(tmp_path):
    paths = [tmp_path / name for name in ('foz', 'replayer', 'compiler', 'profile', 'selection', 'environment', 'analyzer')]
    for p in paths:
        p.write_text('x')
    paths[4].write_text('0000000000000001\n')
    identity = job_identity(*paths)
    result = tmp_path / 'result'
    result.write_text('x')
    coverage = tmp_path / 'coverage'
    data = {'scope': 'full', 'status': 'pass', 'requested': 1, 'replayed': 1, 'failed': 0, 'missing': 0}
    coverage.write_text(json.dumps(data))
    with pytest.raises(FozIndexError, match='sample/batch'):
        register(tmp_path / 'index', identity, result, coverage)
    data.update(scope='batch', requested_ids=['0000000000000002'], replayed_ids=['0000000000000002'],
                selection_sha256=identity['sha256']['selection'])
    coverage.write_text(json.dumps(data))
    with pytest.raises(FozIndexError, match='do not match'):
        register(tmp_path / 'index', identity, result, coverage)
