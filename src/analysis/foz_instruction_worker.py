"""Bounded, resumable Fossilize compilation feeding the static instruction CSV."""
from __future__ import annotations

import fcntl
import json
import shutil
import uuid
from pathlib import Path

import pandas as pd

from analysis import compiled_instruction_inventory as compiled
from analysis import foz_compile_index as index
from analysis.instruction_inventory import InventoryError, count_dump, measured_map
from core import config, gpuclock, gpuguard, paths, provenance
from shader_extractor import foz, fozgraph


def _write(path: Path, data: dict) -> None:
    path.write_text(json.dumps(data, sort_keys=True, indent=2) + '\n', encoding='utf-8')


def _process(session, corpus: Path, root: Path, *, batch_size: int = 16, max_batches: int = 1,
            selection: Path | None = None) -> dict:
    """Compile at most max_batches, resume verified coverage, preserve every failure.

    The complete payload-pipeline set is the denominator, including unsupported
    pipelines. A failure stops this invocation and never creates a processed receipt.
    This owner reports compile coverage, not dynamic usage or uploaded-code identity.
    """
    if not 1 <= batch_size <= 64 or max_batches < 1:
        raise InventoryError('batch size must be 1..64 and max batches must be positive')
    root.mkdir(parents=True, exist_ok=True)
    profile = config.load_profile_config('stock')
    env = config.profile_env(profile, root, force_nocache=True)
    env['RADV_DEBUG'] = ','.join(dict.fromkeys([*env.get('RADV_DEBUG', '').split(','), 'asm', 'nocache']))
    icd = Path(env['VK_ICD_FILENAMES'])
    library = Path(json.loads(icd.read_text())['ICD']['library_path'])
    if not library.is_absolute():
        library = (icd.parent / library).resolve(strict=True)
    device = gpuclock.find_amd_device()
    replayer = Path(foz.replayer_identity()['path'])
    reader = paths.repo_root() / 'src/analysis/instruction_inventory.py'
    profile_path = config.profiles_dir() / 'stock.toml'
    context = {'environment': env, 'device_id': device.device_id,
               'device_pci': str(device.device_dir.resolve()), 'icd_sha256': provenance.sha256_file(icd),
               'worker_sha256': provenance.sha256_file(Path(__file__)),
               'ingestor_sha256': provenance.sha256_file(Path(compiled.__file__)),
               'index_sha256': provenance.sha256_file(Path(index.__file__)),
               'foz_owner_sha256': provenance.sha256_file(Path(foz.__file__)),
               'recording_owner_sha256': provenance.sha256_file(Path(provenance.__file__))}
    context_dir = root / 'compiler-inputs' / compiled._digest(context)
    context_dir.mkdir(parents=True, exist_ok=True)
    environment_path = context_dir / 'environment.json'
    _write(environment_path, context)
    eligible = foz.payload_pipeline_hashes(corpus)
    if selection is not None:
        selected = selection.read_text().splitlines()
        if not selected or len(set(selected)) != len(selected) or not set(selected) <= eligible:
            raise InventoryError('selection must be unique payload pipeline IDs from this FOZ')
        requested = set(selected)
    else:
        requested = eligible
    if not requested:
        raise InventoryError('no payload pipelines in the requested corpus')
    # A stable probe supplies the epoch without using a changing batch selection.
    probe = context_dir / 'epoch-probe.txt'
    probe.write_text(min(requested) + '\n')
    identity = index.job_identity(corpus, replayer, library, profile_path, probe, environment_path, reader)
    epoch = compiled._digest({k: v for k, v in identity['sha256'].items() if k != 'selection'})
    pointer = root / 'current.json'
    current = json.loads(pointer.read_text()) if pointer.exists() else {'games': {}}
    for name, digest in current.get('snapshot_files', {}).items():
        path = Path(current['snapshot']) / name
        if not path.is_file() or provenance.sha256_file(path) != digest:
            raise InventoryError('published static inventory missing or changed')
    active = current['games'].get(session.game, {})
    covered = set()
    if active.get('epoch') == epoch:
        for old in active['jobs'].values():
            _, evidence = compiled._checked(root, old)
            covered.update(evidence['requested_ids'])
    pending = sorted(requested - covered)
    completed = 0
    for start in range(0, min(len(pending), max_batches * batch_size), batch_size):
        if shutil.disk_usage(root).free < 20 * 1024 ** 3:
            raise InventoryError('less than 20 GiB free; no new compilation started')
        picked = pending[start:start + batch_size]
        selection_path = context_dir / (compiled._digest({'ids': picked}) + '.txt')
        selection_path.write_text('\n'.join(picked) + '\n')
        identity = index.job_identity(corpus, replayer, library, profile_path, selection_path, environment_path, reader)
        key = index.identity_key(identity)
        stage = root / 'staging' / key
        if stage.exists():
            marker = json.loads((stage / '.foz-inventory-staging.json').read_text())
            if stage.is_symlink() or marker != {'identity_key': key, 'kind': 'foz_inventory_temporary'}:
                raise InventoryError('refusing unowned existing compilation staging')
            failed = root / 'failed'
            failed.mkdir(exist_ok=True)
            stage.rename(failed / f'{key}-{uuid.uuid4().hex}')
        stage = index.create_staging(root / 'compiled-index', identity)
        whitelist = stage / 'selection.whitelist.foz'
        fozgraph.write_whitelist(corpus, whitelist, set(picked))
        step = 'instruction_' + key[:24]
        stats = stage / 'stats.csv'
        mark = gpuguard.dmesg_mark()
        with gpuclock.lease():
            replay = foz.replay_stats(session, step, corpus, stats, env, threads=1,
                                      whitelist=whitelist, single_process=True,
                                      log_dir=stage / 'logs', overall_timeout_s=120)
        reset, excerpt = gpuguard.scan_for_reset(mark)
        _write(stage / 'attempt.json', {'returncode': replay.returncode, 'failures': replay.failure_count,
                                       'reset': reset, 'reset_excerpt': excerpt, 'identity': identity})
        if replay.returncode != 0 or replay.failure_count or reset is not False:
            raise InventoryError(f'compilation failed or reset status unproven; retained {stage}')
        if index.job_identity(corpus, replayer, library, profile_path, selection_path, environment_path, reader) != identity:
            raise InventoryError('compilation input or tool changed during the batch')
        dump = stage / 'logs' / f'{step}.stderr.log'
        if dump.stat().st_size > compiled.MAX_DUMP_BYTES:
            raise InventoryError('assembly exceeded 128 MiB; retry with smaller batch size')
        replayed = sorted(set(pd.read_csv(stats, usecols=['Pipeline hash'], dtype=str)['Pipeline hash']))
        _, details = count_dump(dump)
        coverage = stage / 'coverage.json'
        _write(coverage, {'scope': 'batch', 'status': 'pass', 'requested': len(picked),
                          'replayed': len(replayed), 'requested_ids': picked, 'replayed_ids': replayed,
                          'missing': len(set(picked) - set(replayed)), 'failed': 0,
                          'selection_sha256': identity['sha256']['selection'],
                          'assembly_sha256': provenance.sha256_file(dump),
                          'stats_sha256': provenance.sha256_file(stats),
                          'shader_bodies': details['shader_bodies'], 'threads': 1, 'returncode': 0})
        # Preserve execution metadata and stats outside marked scratch before any
        # cleanup. The compressed stderr retains every ordered assembly byte.
        retained = root / 'compile-records' / key
        retained.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(stats, retained / 'stats.csv')
        shutil.copyfile(stage / 'logs' / f'{step}.stdout.log', retained / 'stdout.log')
        _write(retained / 'execution.json', {'identity': identity, 'context': context,
                                           'steps': [row for row in session.steps if row['name'] == step],
                                           'assembly_sha256': provenance.sha256_file(dump), 'reset': reset})
        result = compiled.ingest(root, session.game, identity, dump, stats, coverage,
                                 measured_map(), replace_game=True, cleanup=True)
        for path in retained.iterdir():
            session.record_artifact(path, kind='compiled_instruction_batch', producer='analysis.foz_instruction_worker')
        session.record_artifact(Path(result['per_game_csv']), kind='instruction_multiset', producer='analysis.foz_instruction_worker')
        covered.update(picked)
        completed += 1
    result = {'game': session.game, 'corpus_sha256': provenance.sha256_file(corpus),
              'payload_pipelines': len(eligible), 'requested_pipelines': len(requested),
              'covered_payload_pipelines': len(covered & eligible),
              'pending_requested_pipelines': len(requested - covered), 'batches_this_invocation': completed,
              'status': 'complete' if covered >= eligible else 'pending',
              'scope': 'pipeline compilation coverage; body mapping and dynamic usage unproven'}
    progress = context_dir / f'{session.game}-progress.json'
    _write(progress, result)
    session.record_artifact(progress, kind='instruction_inventory_progress', producer='analysis.foz_instruction_worker')
    return result


def process(session, corpus: Path, root: Path, *, batch_size: int = 16, max_batches: int = 1,
            selection: Path | None = None) -> dict:
    root.mkdir(parents=True, exist_ok=True)
    with (root / '.worker.lock').open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise InventoryError('another instruction compilation worker is active') from exc
        return _process(session, corpus, root, batch_size=batch_size,
                         max_batches=max_batches, selection=selection)
