#!/usr/bin/env python3
"""Check or register a previously validated Fossilize compilation selection."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from analysis.foz_compile_index import (  # noqa: E402
    cleanup_staging,
    create_staging,
    identity_key,
    job_identity,
    lookup,
    register,
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--foz', type=Path, required=True)
    parser.add_argument('--replayer', type=Path, required=True)
    parser.add_argument('--compiler', type=Path, required=True, help='actual Vulkan driver library')
    parser.add_argument('--profile', type=Path, required=True)
    parser.add_argument('--selection', type=Path, required=True, help='exact selected pipeline identity file')
    parser.add_argument('--environment', type=Path, required=True, help='recorded actual device, driver and environment')
    parser.add_argument('--analyzer', type=Path, default=ROOT / 'src/analysis/instruction_inventory.py')
    parser.add_argument('--index', type=Path, default=ROOT / 'data/analysis/instruction_inventory/compiled-index')
    parser.add_argument('--register-artifact', type=Path)
    parser.add_argument('--coverage', type=Path)
    parser.add_argument('--prepare-staging', action='store_true')
    parser.add_argument('--cleanup-staging', action='store_true')
    args = parser.parse_args()
    if bool(args.register_artifact) != bool(args.coverage):
        parser.error('--register-artifact and --coverage must be used together')
    if args.prepare_staging and (args.register_artifact or args.cleanup_staging):
        parser.error('--prepare-staging cannot be combined with registration or cleanup')
    identity = job_identity(args.foz, args.replayer, args.compiler, args.profile, args.selection, args.environment, args.analyzer)
    if args.prepare_staging:
        print(json.dumps({'key': identity_key(identity), 'staging': str(create_staging(args.index, identity))}))
    elif args.register_artifact:
        path, created = register(args.index, identity, args.register_artifact, args.coverage)
        removed = cleanup_staging(args.index, identity) if args.cleanup_staging else 0
        print(json.dumps({'key': identity_key(identity), 'receipt': str(path), 'created': created, 'temporary_bytes_removed': removed}))
    elif args.cleanup_staging:
        print(json.dumps({'key': identity_key(identity), 'temporary_bytes_removed': cleanup_staging(args.index, identity)}))
    else:
        item = lookup(args.index, identity)
        print(json.dumps({'key': identity_key(identity), 'processed': item is not None, 'receipt': item}, indent=2))


if __name__ == '__main__':
    main()
