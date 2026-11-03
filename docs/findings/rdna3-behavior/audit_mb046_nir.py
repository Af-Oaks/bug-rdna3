"""Audit MB-046 shared-memory address and output dependencies in retained NIR.

This is an intermediate-representation audit, not a proof of final ISA semantics.
Fail closed on an unfamiliar expression or a changed dump format.
"""

import hashlib
import json
import re
import sys
from pathlib import Path


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def audit(nir, stride):
    defs = {}
    for line in nir.splitlines():
        match = re.search(r"(%\d+) = ([^\s]+)(.*)", line)
        if match:
            defs[match[1]] = (match[2], match[3])
    lane = [k for k, (op, args) in defs.items()
            if op == "@load_vector_arg_amd" and "base=5" in args]
    if len(lane) != 1:
        raise ValueError("cannot uniquely identify local lane argument")

    def value(name, lid):
        if name == lane[0]:
            return lid
        op, args = defs[name]
        if op == "load_const":
            return int(re.search(r"0x([0-9a-fA-F]+)", args).group(1), 16)
        refs = re.findall(r"%\d+", args)
        if op not in ("iadd", "iand", "ishl") or len(refs) != 2:
            raise ValueError(f"unsupported address expression {name}: {op} {args}")
        a, b = (value(ref, lid) for ref in refs)
        return {"iadd": lambda: (a + b) & 0xFFFFFFFF,
                "iand": lambda: a & b,
                "ishl": lambda: (a << b) & 0xFFFFFFFF}[op]()

    loop = nir.split("loop {", 1)[1].split("con block b11:", 1)[0]
    # ACO NIR labels blocks as 'con block'; LLVM omits 'con'. The loop
    # operations end before the final SSBO store in both formats.
    loop = loop.split("@store_ssbo", 1)[0]
    events = []
    loaded = []
    for line in loop.splitlines():
        if "@store_shared" in line and "base=0," in line:
            match = re.search(r"@store_shared \((%\d+), (%\d+)\)", line)
            if not match:
                raise ValueError("unrecognized shared store")
            events.append("store")
            val, address = match.groups()
            for lid in range(64):
                if value(val, lid) != lid + 1 or value(address, lid) != lid * stride * 4:
                    raise ValueError("store lane/value/address mismatch")
        elif "@load_shared" in line and "base=0," in line:
            match = re.search(r"(%\d+) = @load_shared \((%\d+)\)", line)
            if not match:
                raise ValueError("unrecognized shared load")
            loaded.append(match.group(1))
            events.append("load")
            for lid in range(64):
                if value(match.group(2), lid) != ((lid + 1) & 63) * stride * 4:
                    raise ValueError("load neighbor/address mismatch")
        elif "@barrier" in line:
            if "execution_scope=WORKGROUP" not in line or "mem_modes=shared" not in line:
                raise ValueError("unexpected barrier scope")
            events.append("barrier")
    if events != ["store", "barrier", "load", "barrier"] * 4:
        raise ValueError(f"unexpected shared operation sequence: {events}")

    stores = re.findall(r"@store_ssbo \((%\d+),", nir)
    if len(stores) != 1:
        raise ValueError("cannot uniquely identify output store")
    seen = set()

    def visit(name):
        if name in seen or name not in defs:
            return
        seen.add(name)
        for ref in re.findall(r"%\d+", defs[name][1]):
            visit(ref)

    visit(stores[0])
    if not set(loaded) <= seen:
        raise ValueError("a shared load is not in the output dataflow")
    return {"lanes_checked": 64, "shared_loads_in_output": len(loaded),
            "shared_events": events}


def main():
    summary_path, output = map(Path, sys.argv[1:3])
    summary = json.loads(summary_path.read_text())
    if summary["ladder"] != "MB-046" or len(summary["results"]) != 35:
        raise ValueError("expected full MB-046 sweep")
    rows = []
    for row in summary["results"]:
        nir_path = Path(row["runs"]["compile"]) / "result.json.ir0.txt"
        evidence = audit(nir_path.read_text(errors="replace"), row["value"])
        rows.append({"slot": row["slot"], "stride": row["value"], "nir": str(nir_path),
                     "nir_sha256": digest(nir_path), **evidence})
    if len({(row["slot"], row["stride"]) for row in rows}) != 35:
        raise ValueError("duplicate slot/stride")
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x") as stream:
        json.dump({"summary_sha256": digest(summary_path), "script_sha256": digest(Path(__file__)),
                   "rows": rows}, stream, indent=2)
        stream.write("\n")


if __name__ == "__main__":
    main()
