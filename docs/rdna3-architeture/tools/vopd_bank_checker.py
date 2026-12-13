#!/usr/bin/env python3
"""VOPD Operand Bank and Destination Parity Checker for RDNA3 / GFX11.

Validates VOPD instruction pairs against:
1. AMD RDNA3 ISA Manual §7.6 (Table 15: Operand Bank Selection)
2. Valve Mesa ACO implementation (aco_scheduler_ilp.cpp: get_vopd_info, are_src_banks_compatible)

Usage:
  python3 vopd_bank_checker.py --check "v_dual_add_f32 v5, v5, v7 :: v_dual_add_f32 v4, v4, v6"
  python3 vopd_bank_checker.py --test-ports --dst-x 5 --src0-x 5 --src1-x 7 --dst-y 4 --src0-y 4 --src1-y 6
"""

from __future__ import annotations

import argparse
import re
import sys

BANK_MASK = (0x3, 0x3, 0x1)  # Port 0 (bank & 3), Port 1 (bank & 3), Port 2 (bank & 1)

VOPD_REGEX = re.compile(
    r"v_dual_([a-z0-9_]+)\s+v(\d+),\s*([^\s,]+),\s*([^\s,:]+)"
    r"\s*::\s*"
    r"v_dual_([a-z0-9_]+)\s+v(\d+),\s*([^\s,]+),\s*([^\s,]+)"
)


def parse_reg(operand_str: str) -> tuple[str, int | None]:
    operand_str = operand_str.strip()
    if operand_str.startswith("v") and operand_str[1:].isdigit():
        return "vgpr", int(operand_str[1:])
    elif operand_str.startswith("s") and operand_str[1:].isdigit():
        return "sgpr", int(operand_str[1:])
    else:
        return "literal_or_const", None


def compute_src_banks(operands: list[tuple[str, int | None]]) -> tuple[int, list[int | None]]:
    src_banks = 0
    port_vgprs = [None, None]
    for port, (op_type, reg_num) in enumerate(operands):
        if op_type == "vgpr" and reg_num is not None:
            bank = reg_num & BANK_MASK[port] if port < len(BANK_MASK) else 0
            src_banks |= 1 << (port * 4 + bank)
            if port < 2:
                port_vgprs[port] = reg_num
    return src_banks, port_vgprs


def check_compatibility(
    dst_x: int,
    operands_x: list[tuple[str, int | None]],
    dst_y: int,
    operands_y: list[tuple[str, int | None]],
    commutative_x: bool = True,
    commutative_y: bool = True,
) -> dict:
    # Rule 1: Destination Parity (One Even, One Odd)
    x_odd = (dst_x & 1) == 1
    y_odd = (dst_y & 1) == 1
    parity_ok = x_odd != y_odd

    banks_x, port_vgprs_x = compute_src_banks(operands_x)
    banks_y, port_vgprs_y = compute_src_banks(operands_y)

    # Direct bank conflict check
    direct_ok = (banks_x & banks_y) == 0

    # Swap check
    swap_ok = False
    if not direct_ok and (commutative_x or commutative_y):
        # Swap operands on X
        if len(operands_x) >= 2:
            swapped_x = [operands_x[1], operands_x[0]] + operands_x[2:]
            swapped_banks_x, _ = compute_src_banks(swapped_x)
            if (swapped_banks_x & banks_y) == 0:
                swap_ok = True

    return {
        "destination_parity_valid": parity_ok,
        "dst_x": f"v{dst_x} ({'odd' if x_odd else 'even'})",
        "dst_y": f"v{dst_y} ({'odd' if y_odd else 'even'})",
        "banks_x_mask": hex(banks_x),
        "banks_y_mask": hex(banks_y),
        "bank_overlap_mask": hex(banks_x & banks_y),
        "direct_compatible": direct_ok,
        "swap_compatible": swap_ok,
        "is_legal_vopd": parity_ok and (direct_ok or swap_ok),
    }


def analyze_instruction_string(instr_str: str) -> dict:
    match = VOPD_REGEX.search(instr_str)
    if not match:
        raise ValueError(f"Could not parse instruction string as VOPD: {instr_str}")

    op_x, dx, s0x, s1x, op_y, dy, s0y, s1y = match.groups()
    operands_x = [parse_reg(s0x), parse_reg(s1x)]
    operands_y = [parse_reg(s0y), parse_reg(s1y)]

    result = check_compatibility(int(dx), operands_x, int(dy), operands_y)
    result["op_x"] = op_x
    result["op_y"] = op_y
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description="VOPD Bank and Parity Compatibility Checker")
    parser.add_argument("--check", type=str, help="VOPD assembly string to analyze")
    parser.add_argument("--test-ports", action="store_true", help="Run test on specific register IDs")
    parser.add_argument("--dst-x", type=int, default=5)
    parser.add_argument("--src0-x", type=int, default=5)
    parser.add_argument("--src1-x", type=int, default=7)
    parser.add_argument("--dst-y", type=int, default=4)
    parser.add_argument("--src0-y", type=int, default=4)
    parser.add_argument("--src1-y", type=int, default=6)

    args = parser.parse_args()

    if args.check:
        res = analyze_instruction_string(args.check)
    else:
        operands_x = [("vgpr", args.src0_x), ("vgpr", args.src1_x)]
        operands_y = [("vgpr", args.src0_y), ("vgpr", args.src1_y)]
        res = check_compatibility(args.dst_x, operands_x, args.dst_y, operands_y)

    print("==================================================")
    print("        RDNA3 VOPD Compatibility Analysis        ")
    print("==================================================")
    for k, v in res.items():
        print(f"  {k:<28}: {v}")
    print("==================================================")
    if res["is_legal_vopd"]:
        print("RESULT: LEGAL VOPD Instruction Bundle (Hardware Eligible)")
        return 0
    else:
        print("RESULT: ILLEGAL VOPD Instruction (Will cause HW fault or compile reject)")
        return 1


if __name__ == "__main__":
    sys.exit(main())
