"""Final-ISA LDS address and dataflow audit for MB-044/045/046 (plan step 1.4, 2026-11-05).

The NIR audit (MB-046) and two hand-read listings left the emitted code unchecked. This module
evaluates the reported final assembly per lane, fail-closed:

- `v0` is the local invocation index (1D workgroups of 64: lanes 0..63; the two wave32 waves of a
  workgroup run the same code on 0..31 and 32..63, so one 64-lane evaluation covers both);
- a small set of integer VALU/SALU instructions is evaluated per lane; any other write makes its
  destination unknown, and an unknown LDS address fails the audit;
- every LDS access inside the work loop block must hit the designed byte address for every lane
  (`ds_*` offsets included), stores must write the designed value, and each loaded value must reach
  the final output store (taint propagated through every vector instruction, both VOPD halves).

The listing is evaluated once in textual order. The audited kernels define their addresses before
the loop and branch only around it, so this is sufficient for them; it is not a general CFG
analysis. The scope is the driver-reported listing (INCREMENTS correction 2026-11-02).
"""

from __future__ import annotations

import re

from core.errors import TccError

from . import explore

LANES = 64
MASK = 0xFFFFFFFF


class LdsAuditError(TccError):
    pass


_LINE = re.compile(r"^\s*([a-z_0-9]+)\s*(.*?)\s*(?:;.*)?$")
_RANGE = re.compile(r"^([vs])\[(\d+):(\d+)\]$")


def _regs(op: str) -> list[str]:
    m = _RANGE.match(op)
    if m:
        return [f"{m.group(1)}{i}" for i in range(int(m.group(2)), int(m.group(3)) + 1)]
    return [op] if re.fullmatch(r"[vs]\d+", op) else []


def _imm(op: str) -> int | None:
    try:
        return int(op, 0) & MASK
    except ValueError:
        return None


def _value(op: str, v: dict, s: dict) -> list[int | None]:
    if re.fullmatch(r"v\d+", op):
        return v.get(op, [None] * LANES)
    if re.fullmatch(r"s\d+", op):
        return [s.get(op)] * LANES
    x = _imm(op)
    return [x] * LANES


def _lanes(fn, *cols):
    return [None if any(c[i] is None for c in cols) else fn(*(c[i] for c in cols)) & MASK for i in range(LANES)]


_BIN = {
    "v_add_nc_u32": lambda a, b: a + b, "v_add_u32": lambda a, b: a + b,
    "v_sub_nc_u32": lambda a, b: a - b, "v_subrev_nc_u32": lambda a, b: b - a,
    "v_and_b32": lambda a, b: a & b, "v_or_b32": lambda a, b: a | b, "v_xor_b32": lambda a, b: a ^ b,
    "v_lshlrev_b32": lambda a, b: b << (a & 31), "v_lshrrev_b32": lambda a, b: b >> (a & 31),
    "v_mul_u32_u24": lambda a, b: (a & 0xFFFFFF) * (b & 0xFFFFFF), "v_mul_lo_u32": lambda a, b: a * b,
}
_TER = {
    "v_lshl_add_u32": lambda a, b, c: (a << (b & 31)) + c, "v_add_lshl_u32": lambda a, b, c: (a + b) << (c & 31),
    "v_lshl_or_b32": lambda a, b, c: (a << (b & 31)) | c, "v_and_or_b32": lambda a, b, c: (a & b) | c,
    "v_add3_u32": lambda a, b, c: a + b + c, "v_mad_u32_u24": lambda a, b, c: (a & 0xFFFFFF) * (b & 0xFFFFFF) + c,
}
_SBIN = {"s_add_u32": lambda a, b: a + b, "s_add_i32": lambda a, b: a + b, "s_lshl_b32": lambda a, b: a << (b & 31),
         "s_and_b32": lambda a, b: a & b, "s_or_b32": lambda a, b: a | b, "s_mul_i32": lambda a, b: a * b}


def _split(rest: str) -> list[str]:
    return [x.strip() for x in rest.split(",") if x.strip()]


def _ds_offset(ops: list[str]) -> int:
    for x in ops:
        m = re.match(r"offset:(\d+)", x)
        if m:
            return int(m.group(1))
    return 0


def evaluate(assembly: str, loop_label: str) -> dict:
    """Per-lane address/value of every LDS access and the taint reaching the output stores."""
    lines = explore.expand_repetitions(assembly).splitlines()
    v: dict[str, list] = {"v0": list(range(LANES))}
    s: dict[str, int | None] = {}
    taint: dict[str, frozenset] = {}
    block, accesses, out_taint, unknown_ops = None, [], [], set()
    for raw in lines:
        line = raw.strip()
        if not line or line.startswith(";"):
            continue
        if re.fullmatch(r"\.?L?BB\w*:|\w+:", line):
            block = line[:-1].lstrip(".")
            continue
        m = _LINE.match(line)
        if not m:
            continue
        op, rest = m.group(1), m.group(2)
        halves = [h.strip() for h in rest.split("::")] if op.startswith("v_dual_") else [rest]
        if op.startswith("v_dual_"):
            second = re.match(r"(v_dual_\w+)\s+(.*)", halves[1]) if len(halves) > 1 else None
            parts = [(op, halves[0])] + ([(second.group(1), second.group(2))] if second else [])
        else:
            parts = [(op, rest)]
        for opc, args in parts:
            ops = _split(args)
            base = re.sub(r"_e(32|64)$", "", opc)
            if base.startswith("v_dual_"):
                base = "v_" + base[len("v_dual_"):]
                base = {"v_add_nc_u32": "v_add_nc_u32", "v_mov_b32": "v_mov_b32"}.get(base, base)
            if base.startswith("ds_"):
                in_loop = block == loop_label
                load = base.startswith("ds_load") or base.endswith("_rtn_b32") or base.startswith("ds_read")
                store = base.startswith("ds_store") or base.startswith("ds_write") or "_rtn_" in base
                addr_i = 1 if load else 0
                if len(ops) <= addr_i:
                    continue
                addr = _value(ops[addr_i], v, s)
                off = _ds_offset(ops)
                rec = {"op": base, "block": block, "in_loop": in_loop, "load": load, "store": store,
                       "address": [None if a is None else (a + off) & MASK for a in addr]}
                if store:
                    data_i = addr_i + 1
                    rec["data"] = _value(ops[data_i], v, s) if len(ops) > data_i else [None] * LANES
                if load:
                    dst = ops[0]
                    tid = f"load{len([a for a in accesses if a['load'] and a['in_loop']])}" if in_loop else None
                    v[dst] = [None] * LANES
                    taint[dst] = frozenset({tid}) if tid else frozenset()
                    rec["taint_id"] = tid
                accesses.append(rec)
                continue
            if base.startswith(("buffer_store", "global_store")):
                data = [r for o in ops[:1] for r in _regs(o)]
                out_taint.append(frozenset().union(*(taint.get(r, frozenset()) for r in data)))
                continue
            if not base.startswith(("v_", "s_")) or not ops:
                continue
            dst = ops[0]
            srcs = ops[1:]
            if base.startswith("v_") and re.fullmatch(r"v\d+", dst):
                if base in ("v_add_co_u32", "v_sub_co_u32") and len(ops) >= 4:
                    srcs = ops[2:4]
                t = frozenset().union(*(taint.get(r, frozenset()) for o in srcs for r in _regs(o)))
                if base == "v_mov_b32" and len(srcs) == 1:
                    v[dst] = list(_value(srcs[0], v, s))
                elif base in _BIN and len(srcs) >= 2:
                    v[dst] = _lanes(_BIN[base], _value(srcs[0], v, s), _value(srcs[1], v, s))
                elif base in _TER and len(srcs) >= 3:
                    v[dst] = _lanes(_TER[base], *(_value(x, v, s) for x in srcs[:3]))
                elif base in ("v_add_co_u32", "v_sub_co_u32") and len(srcs) >= 2:
                    fn = (lambda a, b: a + b) if base == "v_add_co_u32" else (lambda a, b: a - b)
                    v[dst] = _lanes(fn, _value(srcs[0], v, s), _value(srcs[1], v, s))
                else:
                    v[dst] = [None] * LANES
                    unknown_ops.add(base)
                taint[dst] = t
            elif base.startswith("s_") and re.fullmatch(r"s\d+", dst):
                if base in ("s_mov_b32", "s_movk_i32") and len(srcs) == 1:
                    s[dst] = _imm(srcs[0]) if _imm(srcs[0]) is not None else s.get(srcs[0])
                elif base in _SBIN and len(srcs) >= 2:
                    a = _imm(srcs[0]) if _imm(srcs[0]) is not None else s.get(srcs[0])
                    b = _imm(srcs[1]) if _imm(srcs[1]) is not None else s.get(srcs[1])
                    s[dst] = None if a is None or b is None else _SBIN[base](a, b) & MASK
                else:
                    s[dst] = None
    return {"accesses": accesses, "output_taint": [sorted(t) for t in out_taint],
            "unmodeled_writes": sorted(unknown_ops)}


def audit(assembly: str, gate: dict, stride: int, kind: str) -> dict:
    """kind 'exchange' (MB-045/046: store lid+1 at lid*STRIDE, load slot ((lid+1)&63)*STRIDE) or
    'private' (MB-044: atomic exchange and OR on slot lid*STRIDE). Four of each per loop pass."""
    if kind not in ("exchange", "private"):
        raise LdsAuditError(f"unknown kind {kind!r}")
    loop = explore.work_loop_audit(assembly, gate)
    if not loop.get("passed"):
        return {"passed": False, "reason": "work-loop gate failed", "loop": loop}
    ev = evaluate(assembly, loop["loop_label"])
    lanes = range(LANES)
    own = [lane * stride * 4 for lane in lanes]
    nxt = [((lane + 1) & 63) * stride * 4 for lane in lanes]
    in_loop = [a for a in ev["accesses"] if a["in_loop"]]
    problems = []
    if kind == "exchange":
        stores = [a for a in in_loop if a["store"] and not a["load"]]
        loads = [a for a in in_loop if a["load"] and not a["store"]]
        for i, a in enumerate(stores):
            if a["address"] != own:
                problems.append(f"store {i} address {a['address'][:4]}... != lid*{stride}*4")
            if a.get("data") != [lane + 1 for lane in lanes]:
                problems.append(f"store {i} data != lid+1")
        for i, a in enumerate(loads):
            if a["address"] != nxt:
                problems.append(f"load {i} address {a['address'][:4]}... != ((lid+1)&63)*{stride}*4")
    else:
        # atomicExchange(slot, 0) with an unused result and atomicOr(slot, 0) are lowered by both
        # compilers to ds_store_b32 (value 0) and ds_load_b32; the returning atomics are accepted too.
        stores = [a for a in in_loop if a["op"].startswith(("ds_store", "ds_write")) or "xchg" in a["op"]]
        loads = [a for a in in_loop if a["op"].startswith(("ds_load", "ds_read", "ds_or_rtn"))]
        for i, a in enumerate(stores + loads):
            if a["address"] != own:
                problems.append(f"{a['op']} {i} address {a['address'][:4]}... != lid*{stride}*4")
        for i, a in enumerate(stores):
            if a.get("data") != [0] * LANES:
                problems.append(f"store {i} data != 0")
    if len(stores) != 4 or len(loads) != 4:
        problems.append(f"expected 4 stores and 4 loads in the loop, found {len(stores)} and {len(loads)}")
    reached = set().union(*(set(t) for t in ev["output_taint"])) if ev["output_taint"] else set()
    loaded = {a["taint_id"] for a in loads if a.get("taint_id")}
    if not loaded <= reached:
        problems.append(f"loaded values not reaching the output: {sorted(loaded - reached)}")
    return {"passed": not problems, "problems": problems, "loop_label": loop["loop_label"],
            "stores": len(stores), "loads": len(loads), "loads_reaching_output": sorted(loaded & reached),
            "unmodeled_writes": ev["unmodeled_writes"]}
