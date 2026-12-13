#!/usr/bin/env python3
"""Bitfield Decoder and Hazard Mapper for s_waitcnt_depctr on RDNA3 / GFX11.

AMD omitted s_waitcnt_depctr bit definitions from public ISA manuals.
Valve reverse-engineered the fields in Mesa ACO (aco_ir.cpp: depctr_wait::pack).

Bitfield layout (16-bit packed unsigned):
  [15:12] va_vdst   (VALU completion / writeback wait; 0 = wait for all VALU to finish)
  [11:9]  va_sdst   (VALU SGPR write; 0 = wait)
  [8]     va_ssrc   (VALU SGPR read; 0 = wait)
  [7]     hold_cnt  (Internal queue hold counter)
  [6:5]   reserved  (Always 0x3 in ACO)
  [4:2]   vm_vsrc   (VMEM / DS VGPR read; 0 = wait)
  [1]     va_vcc    (VALU VCC write; 0 = wait)
  [0]     sa_sdst   (SALU SGPR/VCC/SCC write; 0 = wait)

Max values in fields represent 'no wait'. Lower values represent wait distances.
"""

from __future__ import annotations

import argparse
import sys


KNOWN_GFX11_HAZARDS = {
    0x0FFF: {
        "hazard": "VALUTransUseHazard / VALUPartialForwardingHazard",
        "description": "VALU reads VGPR written by transcendental instruction without 6+ VALU in between, or VALU reads across an EXEC write in Wave64.",
        "effect": "va_vdst = 0 (Waits for all pending VALU writebacks to complete).",
        "reference": "lib/mesa/src/amd/compiler/aco_insert_NOPs.cpp:1475",
    },
    0xFFFE: {
        "hazard": "VALUMaskWriteHazard (SALU write)",
        "description": "SALU writes an SGPR that was previously used as a lane mask for VALU in Wave64.",
        "effect": "sa_sdst = 0 (Waits for previous SALU SGPR write to clear forwarding bus).",
        "reference": "lib/mesa/src/amd/compiler/aco_insert_NOPs.cpp:1503",
    },
    0xFFE3: {
        "hazard": "LdsDirectVMEMHazard",
        "description": "LDSDIR writes a VGPR after that VGPR was read/written by a VMEM/DS instruction.",
        "effect": "vm_vsrc = 0 (Clears VMEM/DS operand read port lock).",
        "reference": "lib/mesa/src/amd/compiler/aco_insert_NOPs.cpp:1742",
    },
    0xF1FF: {
        "hazard": "VALUMaskWriteHazard (VALU non-VCC write)",
        "description": "VALU writes a non-VCC SGPR that was previously used as a lane mask in Wave64.",
        "effect": "va_sdst = 0 (Waits for VALU SGPR write to retire).",
        "reference": "lib/mesa/src/amd/compiler/aco_insert_NOPs.cpp:1514",
    },
    0xFFFD: {
        "hazard": "VALUMaskWriteHazard (VALU VCC write)",
        "description": "VALU writes VCC/VCC_HI that was previously used as a lane mask in Wave64.",
        "effect": "va_vcc = 0 (Waits for VALU VCC write to clear forwarding bus).",
        "reference": "lib/mesa/src/amd/compiler/aco_insert_NOPs.cpp:1511",
    },
}


def decode_depctr(imm: int) -> dict:
    imm &= 0xFFFF
    va_vdst = (imm >> 12) & 0xF
    va_sdst = (imm >> 9) & 0x7
    va_ssrc = (imm >> 8) & 0x1
    hold_cnt = (imm >> 7) & 0x1
    reserved = (imm >> 5) & 0x3
    vm_vsrc = (imm >> 2) & 0x7
    va_vcc = (imm >> 1) & 0x1
    sa_sdst = imm & 0x1

    known = KNOWN_GFX11_HAZARDS.get(imm, None)

    return {
        "raw_hex": f"0x{imm:04x}",
        "raw_binary": f"{imm:016b}",
        "fields": {
            "va_vdst": (va_vdst, "VALU writeback wait (0 = wait for all)" if va_vdst == 0 else f"wait <= {va_vdst}"),
            "va_sdst": (va_sdst, "VALU SGPR write wait (0 = wait)" if va_sdst == 0 else f"wait <= {va_sdst}"),
            "va_ssrc": (va_ssrc, "VALU SGPR read wait (0 = wait)" if va_ssrc == 0 else "no wait"),
            "hold_cnt": (hold_cnt, "Hold counter active" if hold_cnt == 0 else "inactive"),
            "reserved": (reserved, f"Reserved bits (expected 0x3, got {reserved:#x})"),
            "vm_vsrc": (vm_vsrc, "VMEM/DS operand read wait (0 = wait)" if vm_vsrc == 0 else f"wait <= {vm_vsrc}"),
            "va_vcc": (va_vcc, "VALU VCC write wait (0 = wait)" if va_vcc == 0 else "no wait"),
            "sa_sdst": (sa_sdst, "SALU SGPR write wait (0 = wait)" if sa_sdst == 0 else "no wait"),
        },
        "known_hazard_mapping": known,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Decode s_waitcnt_depctr immediate on RDNA3")
    parser.add_argument("immediate", nargs="?", default="0x0fff", help="16-bit hex immediate (e.g. 0x0fff, 0xfffe)")
    parser.add_argument("--all-known", action="store_true", help="Dump all known GFX11 hazards and their encodings")

    args = parser.parse_args()

    if args.all_known:
        print("=========================================================================")
        print("         Known RDNA3 / GFX11 s_waitcnt_depctr Encodings in Mesa ACO       ")
        print("=========================================================================")
        for hex_code, info in KNOWN_GFX11_HAZARDS.items():
            print(f"Code: 0x{hex_code:04x}")
            print(f"  Hazard:      {info['hazard']}")
            print(f"  Description: {info['description']}")
            print(f"  Effect:      {info['effect']}")
            print(f"  Reference:   {info['reference']}")
            print()
        return 0

    try:
        imm = int(args.immediate, 0)
    except ValueError:
        print(f"Invalid integer string: {args.immediate}", file=sys.stderr)
        return 1

    dec = decode_depctr(imm)
    print("=========================================================================")
    print(f"  s_waitcnt_depctr Immediate Analysis: {dec['raw_hex']} ({dec['raw_binary']})")
    print("=========================================================================")
    print("Bitfields:")
    for field_name, (val, desc) in dec["fields"].items():
        print(f"  {field_name:<10}: value={val:<2} -> {desc}")

    print("-------------------------------------------------------------------------")
    if dec["known_hazard_mapping"]:
        m = dec["known_hazard_mapping"]
        print(f"Matched Known Hazard: {m['hazard']}")
        print(f"  Details:   {m['description']}")
        print(f"  Effect:    {m['effect']}")
        print(f"  Source:    {m['reference']}")
    else:
        print("Custom or unmapped dependency mask.")
    print("=========================================================================")
    return 0


if __name__ == "__main__":
    sys.exit(main())
