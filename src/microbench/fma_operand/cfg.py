"""MB-065 local CFG parser and natural-loop analysis (independent copy)."""

from __future__ import annotations

import re

_LABEL = re.compile(r"^\s*\.?L?(BB[\w]+):\s*$")
_BRANCH = re.compile(r"^\s*(s_cbranch_\w+|s_branch)\s+\.?L?(BB\w+)")
_OP = re.compile(r"^\s*([a-z][a-z0-9_]*)\b")


def _norm(label: str) -> str:
    return label.lstrip(".").removeprefix("L")


def basic_blocks(assembly: str) -> list[dict]:
    """[{name, ops: [opcode...], lines: [...], succ: [...]}] in textual order."""
    blocks: list[dict] = []
    cur = {"name": "entry", "lines": [], "ops": [], "succ": [], "falls": True}

    def close(next_name: str | None):
        nonlocal cur
        if cur["lines"] or cur["name"] == "entry":
            blocks.append(cur)
        cur = {"name": next_name or f"{blocks[-1]['name'] if blocks else 'entry'}+", "lines": [], "ops": [],
               "succ": [], "falls": True}

    for raw in assembly.splitlines():
        line = raw.split(";", 1)[0].rstrip() if not raw.strip().startswith(";") else ""
        if not line.strip():
            continue
        m = _LABEL.match(line)
        if m:
            close(_norm(m.group(1)))
            continue
        op = _OP.match(line)
        if not op:
            continue
        cur["lines"].append(line.strip())
        cur["ops"].append(op.group(1))
        b = _BRANCH.match(line)
        if b:
            cur["succ"].append(_norm(b.group(2)))
            cur["falls"] = b.group(1) != "s_branch"
            close(None)
        elif op.group(1) == "s_endpgm":
            cur["falls"] = False
            close(None)
    close(None)
    names = [b["name"] for b in blocks]
    if len(set(names)) != len(names):
        # unlabelled continuations get unique names
        seen: dict[str, int] = {}
        for b in blocks:
            seen[b["name"]] = seen.get(b["name"], 0) + 1
            if seen[b["name"]] > 1:
                b["name"] = f"{b['name']}#{seen[b['name']]}"
    for i, b in enumerate(blocks):
        if b["falls"] and i + 1 < len(blocks):
            b["succ"].append(blocks[i + 1]["name"])
    known = {b["name"] for b in blocks}
    for b in blocks:
        missing = [s for s in b["succ"] if s not in known]
        if missing:
            raise ValueError(f"branch to unknown label {missing} from {b['name']}")
    return blocks


def dominators(blocks: list[dict]) -> dict[str, set[str]]:
    if not blocks:
        return {}
    by_name = {b["name"]: b for b in blocks}
    reachable, pending = set(), [blocks[0]["name"]]
    while pending:
        name = pending.pop()
        if name not in reachable:
            reachable.add(name)
            pending.extend(by_name[name]["succ"])
    names = [b["name"] for b in blocks if b["name"] in reachable]
    preds = {n: set() for n in names}
    for b in blocks:
        if b["name"] not in reachable:
            continue
        for s in b["succ"]:
            preds[s].add(b["name"])
    dom = {n: set(names) for n in names}
    dom[names[0]] = {names[0]}
    changed = True
    while changed:
        changed = False
        for n in names[1:]:
            ps = [dom[p] for p in preds[n]]
            new = ({n} | set.intersection(*ps)) if ps else {n}
            if new != dom[n]:
                dom[n], changed = new, True
    return dom


def natural_loops(blocks: list[dict]) -> list[dict]:
    """One entry per loop header: its latches and body (union over its back edges)."""
    dom = dominators(blocks)
    preds = {name: set() for name in dom}
    for b in blocks:
        if b["name"] not in dom:
            continue
        for s in b["succ"]:
            preds[s].add(b["name"])
    loops: dict[str, dict] = {}
    for b in blocks:
        if b["name"] not in dom:
            continue
        for h in b["succ"]:
            if h in dom[b["name"]]:                      # back edge b -> h
                # A self-loop's header is already in the body; walking its
                # predecessors would incorrectly absorb the entry path.
                body, stack = {h, b["name"]}, ([] if b["name"] == h else [b["name"]])
                while stack:
                    x = stack.pop()
                    for p in preds[x]:
                        if p not in body:
                            body.add(p)
                            stack.append(p)
                entry = loops.setdefault(h, {"header": h, "latches": set(), "body": set()})
                entry["latches"].add(b["name"])
                entry["body"] |= body
    order = {b["name"]: i for i, b in enumerate(blocks)}
    return [{"header": h, "latches": sorted(e["latches"], key=order.get), "body": sorted(e["body"], key=order.get)}
            for h, e in loops.items()]


