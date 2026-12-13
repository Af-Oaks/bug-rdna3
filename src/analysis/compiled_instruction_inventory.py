"""Ingest already compiled, bounded Fossilize batches into a static multiset.

Compilation is owned by Fossilize/RADV, not this reader. A recorded coverage
receipt must bind the selection AND the assembly and stats bytes. Scene replay
data has a different owner and never enters this catalog.
"""
from __future__ import annotations

import fcntl
import gzip
import hashlib
import json
import os
import re
import shutil
import tempfile
from collections import Counter
from pathlib import Path

import pandas as pd

from analysis import costmodel
from analysis import foz_compile_index as index
from analysis.instruction_inventory import InventoryError, count_dump, inventory, write_inventory
from core.provenance import sha256_file

MAX_DUMP_BYTES = 128 * 1024 * 1024


def _digest(data: dict) -> str:
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()


def _read(path: Path) -> dict:
    return json.loads(path.read_text(encoding='utf-8'))


def _checked(root: Path, identity: dict) -> tuple[dict, dict]:
    receipt = index.lookup(root / 'compiled-index', identity)
    if receipt is None:
        raise InventoryError('compiled inventory receipt is missing')
    artifact = _read(Path(receipt['artifact']))
    ordered = Path(artifact['ordered_assembly'])
    if not ordered.is_file() or sha256_file(ordered) != artifact['ordered_assembly_sha256']:
        raise InventoryError('retained ordered assembly missing or changed')
    stats = Path(artifact['stats_path'])
    if not stats.is_file() or sha256_file(stats) != artifact['stats_sha256']:
        raise InventoryError('retained compiled stats missing or changed')
    return artifact, _read(Path(receipt['coverage']))


def ingest(root: Path, game: str, identity: dict, dump: Path, stats: Path,
           coverage: Path, measured: dict, *, replace_game: bool = False,
           cleanup: bool = False) -> dict:
    """Publish one row/game/mnemonic, skip repeats and reject overlapping batches.

    New compiler/corpus epochs require explicit replacement of that game's active
    batches. Historical snapshots and ordered assembly remain available. Cleanup
    affects only index-owned staging after the durable snapshot is published.
    """
    if not re.fullmatch(r'[A-Za-z0-9_-]+', game):
        raise InventoryError('invalid game slug')
    root.mkdir(parents=True, exist_ok=True)
    with (root / '.ingest.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        key = index.identity_key(identity)
        epoch = _digest({k: v for k, v in identity['sha256'].items() if k != 'selection'})
        pointer = root / 'current.json'
        current = _read(pointer) if pointer.exists() else {'games': {}}
        for name, digest in current.get('snapshot_files', {}).items():
            path = Path(current['snapshot']) / name
            if not path.is_file() or sha256_file(path) != digest:
                raise InventoryError('published static inventory missing or changed')
        catalog = current['games']
        previous = catalog.get(game)
        if previous and previous['epoch'] != epoch:
            if not replace_game:
                raise InventoryError('corpus/compiler epoch changed; use --replace-game to select the new epoch')
            previous = None
        jobs = dict(previous['jobs']) if previous else {}
        if key not in jobs:
            incoming = index.validate_coverage(identity, coverage)
            selected = set(incoming['requested_ids'])
            for old in jobs.values():
                _, evidence = _checked(root, old)
                if selected.intersection(evidence['requested_ids']):
                    raise InventoryError('overlapping pipeline selections would double count this game')
        if index.lookup(root / 'compiled-index', identity) is None:
            evidence = index.validate_coverage(identity, coverage)
            if dump.stat().st_size > MAX_DUMP_BYTES:
                raise InventoryError('assembly batch exceeds 128 MiB; split the selection into smaller batches')
            if (evidence.get('assembly_sha256') != sha256_file(dump)
                    or evidence.get('stats_sha256') != sha256_file(stats)
                    or evidence.get('threads') != 1 or evidence.get('returncode') != 0):
                raise InventoryError('coverage must bind recorded single-thread assembly/stats and successful exit')
            table = pd.read_csv(stats, usecols=['Pipeline hash'], dtype=str, keep_default_na=False)
            # Identifiers stay strings, including leading zeroes. Multiple stage
            # rows are expected, but every requested pipeline needs a stats row.
            ids = set(table['Pipeline hash'])
            if ids != set(evidence['requested_ids']):
                raise InventoryError('compiled stats do not match the requested pipeline identities')
            counts, details = count_dump(dump)
            if details['shader_bodies'] != len(table):
                raise InventoryError('emitted assembly body count differs from executable stats rows')
            if evidence.get('shader_bodies') != details['shader_bodies']:
                raise InventoryError('coverage assembly body denominator differs')
            outputs = root / 'jobs' / key
            outputs.mkdir(parents=True, exist_ok=False)
            # Preserve order/operands for future dependency audits while discarding
            # bulky job-owned intermediates. Compression streams in bounded memory.
            ordered = outputs / 'ordered-assembly.log.gz'
            with dump.open('rb') as source, gzip.open(ordered, 'wb') as target:
                shutil.copyfileobj(source, target, length=1024 * 1024)
            retained_coverage = outputs / 'coverage.json'
            shutil.copyfile(coverage, retained_coverage)
            retained_stats = outputs / 'stats.csv'
            shutil.copyfile(stats, retained_stats)
            artifact = {'game': game, 'counting_unit': 'operations in emitted compilation bodies',
                        'executable_identity': 'batch identities and body count; individual body mapping unproven',
                        'counts': dict(sorted(counts.items())), **details,
                        'reader_sha256': sha256_file(Path(__file__)),
                        'stats_path': str(retained_stats.resolve()),
                        'stats_sha256': sha256_file(retained_stats),
                        'ordered_assembly': str(ordered.resolve()),
                        'ordered_assembly_sha256': sha256_file(ordered)}
            artifact_path = outputs / 'counts.json'
            artifact_path.write_text(json.dumps(artifact, indent=2) + '\n', encoding='utf-8')
            index.register(root / 'compiled-index', identity, artifact_path, retained_coverage)
        artifact, _ = _checked(root, identity)
        if artifact['game'] != game:
            raise InventoryError('this job is registered for another game')
        jobs[key] = identity
        catalog[game] = {'epoch': epoch, 'jobs': jobs}
        games, provenance = {}, {}
        for slug, entry in sorted(catalog.items()):
            counts = Counter()
            pipeline_ids = set()
            for job in entry['jobs'].values():
                part, evidence = _checked(root, job)
                counts.update(part['counts'])
                pipeline_ids.update(evidence['requested_ids'])
            games[slug] = counts
            provenance[slug] = {'epoch': entry['epoch'], 'pipelines': len(pipeline_ids),
                                'batches': len(entry['jobs']), 'scope': 'recorded_batches'}
        description = {'games': catalog, 'coverage': provenance, 'measured_names': measured,
                       'costmodel_sha256': sha256_file(costmodel.OPS_PATH),
                       'inventory_reader_sha256': sha256_file(Path(__file__).with_name('instruction_inventory.py')),
                       'ingestor_sha256': sha256_file(Path(__file__)),
                       'definition': 'static emitted bodies; full-corpus and individual-body coverage unproven'}
        snapshot = root / 'snapshots' / _digest(description)
        if not snapshot.exists():
            snapshot.parent.mkdir(parents=True, exist_ok=True)
            temporary = Path(tempfile.mkdtemp(prefix='.inventory-', dir=snapshot.parent))
            try:
                write_inventory(inventory(games, measured), temporary / 'snapshot', description)
                (temporary / 'snapshot').rename(snapshot)
            finally:
                shutil.rmtree(temporary)
        state = {'games': catalog, 'snapshot': str(snapshot.resolve()),
                 'snapshot_files': {path.name: sha256_file(path) for path in snapshot.iterdir()},
                 'per_game_csv': str((snapshot / 'per-game.csv').resolve())}
        pending = root / '.current.json.tmp'
        pending.write_text(json.dumps(state, indent=2) + '\n', encoding='utf-8')
        os.replace(pending, pointer)
        staging = root / 'staging' / key
        removed = index.cleanup_staging(root / 'compiled-index', identity) if cleanup and staging.exists() else 0
        return {**state, 'job_key': key, 'temporary_bytes_removed': removed}
