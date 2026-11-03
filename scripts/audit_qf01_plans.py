#!/usr/bin/env python3
"""Inspect original qf01 plan coverage without loading or altering a plan."""

import hashlib
import json

from microbench.mechanisms import quiet

for label in ("qf01_b01", "qf01_b02", "qf01_b03", "qf01_b03_retry01"):
    path = quiet.root(label) / "plan.json"
    raw = path.read_bytes()
    plan = json.loads(raw)
    refused = [(u["id"], u.get("reason")) for u in plan["units"] if u.get("status") != "ok"]
    print(f"{label}: units={len(plan['units'])} refused={refused} rotation={plan['battery']['rotation']} "
          f"sha256={hashlib.sha256(raw).hexdigest()}")
