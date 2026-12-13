"""Content-address recorded Fossilize compilation jobs, including selection and compiler.

The index never declares a whole corpus covered from a sample. It records an
existing derived artifact only; running/replaying pipelines is a separate owner.
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
from pathlib import Path

from core.errors import TccError
from core.provenance import sha256_file


class FozIndexError(TccError):
    """Compilation identity or stored result is invalid."""


def job_identity(foz: Path, replayer: Path, compiler: Path, profile: Path, selection: Path,
                 environment: Path, analyzer: Path) -> dict:
    paths = {'foz': foz, 'fossilize_replayer': replayer, 'driver_compiler': compiler,
             'profile': profile, 'selection': selection, 'environment': environment, 'analyzer': analyzer}
    hashes = {name: sha256_file(path) for name, path in paths.items()}
    ids = selection.read_text(encoding='utf-8').splitlines()
    if not ids or len(ids) != len(set(ids)) or any(not re.fullmatch(r'[0-9a-f]{16}', x) for x in ids):
        raise FozIndexError('selection must contain unique lowercase 16-digit pipeline hashes, one per line')
    return {'version': 1, 'sha256': hashes, 'selected_count': len(ids),
            'selected_ids_sha256': hashlib.sha256(('\n'.join(sorted(ids)) + '\n').encode()).hexdigest()}


def identity_key(identity: dict) -> str:
    return hashlib.sha256(json.dumps(identity, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def lookup(root: Path, identity: dict) -> dict | None:
    path = root / (identity_key(identity) + '.json')
    if not path.is_file():
        return None
    item = json.loads(path.read_text(encoding='utf-8'))
    if item.get('identity') != identity:
        raise FozIndexError(f'{path}: identity mismatch')
    artifact = Path(item['artifact'])
    if not artifact.is_file() or sha256_file(artifact) != item.get('artifact_sha256'):
        raise FozIndexError(f'{path}: processed output missing or changed')
    coverage = Path(item['coverage'])
    if not coverage.is_file() or sha256_file(coverage) != item.get('coverage_sha256'):
        raise FozIndexError(f'{path}: coverage evidence missing or changed')
    return item


def validate_coverage(identity: dict, coverage: Path) -> dict:
    """Validate retained selection-level coverage independently of registration."""
    evidence = json.loads(coverage.read_text(encoding='utf-8'))
    if evidence.get('scope') not in ('sample', 'batch'):
        raise FozIndexError('only explicitly scoped sample/batch receipts are supported')
    if evidence.get('status') != 'pass' or evidence.get('failed') != 0 or evidence.get('missing') != 0:
        raise FozIndexError('coverage receipt is incomplete or has failed/missing items')
    if not isinstance(evidence.get('requested'), int) or evidence['requested'] < 1:
        raise FozIndexError('coverage receipt has no requested denominator')
    if evidence.get('replayed') != evidence['requested']:
        raise FozIndexError('requested and replayed counts differ')
    if evidence.get('selection_sha256') != identity['sha256']['selection']:
        raise FozIndexError('coverage receipt is not bound to the selected pipeline file')
    requested_ids, replayed_ids = evidence.get('requested_ids'), evidence.get('replayed_ids')
    if (not isinstance(requested_ids, list) or not isinstance(replayed_ids, list)
            or any(not isinstance(x, str) or not re.fullmatch(r'[0-9a-f]{16}', x)
                   for x in requested_ids + replayed_ids)
            or len(requested_ids) != evidence['requested']
            or len(set(requested_ids)) != evidence['requested']
            or len(replayed_ids) != evidence['replayed'] or set(requested_ids) != set(replayed_ids)):
        raise FozIndexError('pipeline identity coverage is not one-to-one')
    if (evidence['requested'] != identity['selected_count']
            or hashlib.sha256(('\n'.join(sorted(requested_ids)) + '\n').encode()).hexdigest() != identity['selected_ids_sha256']):
        raise FozIndexError('requested identities do not match the selection')
    return evidence


def register(root: Path, identity: dict, artifact: Path, coverage: Path) -> tuple[Path, bool]:
    """Index a checked result and explicit selection; refuse unverified full-corpus claims."""
    evidence = validate_coverage(identity, coverage)
    existing = lookup(root, identity)
    path = root / (identity_key(identity) + '.json')
    if existing is not None:
        return path, False
    if not artifact.is_file():
        raise FozIndexError(f'missing artifact: {artifact}')
    root.mkdir(parents=True, exist_ok=True)
    payload = {'identity': identity, 'artifact': str(artifact.resolve()), 'artifact_sha256': sha256_file(artifact),
               'coverage': str(coverage.resolve()), 'coverage_sha256': sha256_file(coverage),
               'scope': evidence['scope']}
    with path.open('x', encoding='utf-8') as f:
        json.dump(payload, f, indent=2)
        f.write('\n')
    return path, True


def create_staging(root: Path, identity: dict) -> Path:
    """Allocate a fresh, marked scratch directory owned by this exact job."""
    key = identity_key(identity)
    parent = root.parent / 'staging'
    if parent.is_symlink():
        raise FozIndexError('staging root is a symlink')
    directory = parent / key
    directory.mkdir(parents=True, exist_ok=False)
    (directory / '.foz-inventory-staging.json').write_text(
        json.dumps({'identity_key': key, 'kind': 'foz_inventory_temporary'}) + '\n', encoding='utf-8')
    return directory


def cleanup_staging(root: Path, identity: dict) -> int:
    """Remove only marked, job-owned temporary compilation output after registration."""
    if lookup(root, identity) is None:
        raise FozIndexError('cannot clean staging before a verified receipt')
    key = identity_key(identity)
    parent = root.parent / 'staging'
    if parent.is_symlink():
        raise FozIndexError('staging root is a symlink')
    directory = parent / key
    if directory.is_symlink() or not directory.is_dir():
        raise FozIndexError('job staging directory missing or a symlink')
    marker = directory / '.foz-inventory-staging.json'
    if marker.is_symlink() or not marker.is_file():
        raise FozIndexError('job-owned staging marker missing')
    metadata = json.loads(marker.read_text(encoding='utf-8'))
    if metadata != {'identity_key': key, 'kind': 'foz_inventory_temporary'}:
        raise FozIndexError('job-owned staging marker mismatch')
    receipt = lookup(root, identity)
    artifact = Path(receipt['artifact']).resolve()
    coverage = Path(receipt['coverage']).resolve()
    if artifact.is_relative_to(directory.resolve()) or coverage.is_relative_to(directory.resolve()):
        raise FozIndexError('retained result or coverage is inside staging')
    size = sum(p.stat().st_size for p in directory.rglob('*') if p.is_file() and not p.is_symlink())
    shutil.rmtree(directory)
    return size
