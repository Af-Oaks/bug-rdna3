"""Final-ISA LDS audit (microbench.mechanisms.lds_audit): a correct listing passes, faults fail."""

from microbench.mechanisms import lds_audit

GATE = {"operations": {"lds_store": {"count": 4, "opcodes": {"^ds_store_b32$": 1}},
                       "lds_load": {"count": 4, "opcodes": {"^ds_load_b32$": 1}}}}

# Trimmed from a stock ACO wave32 MB-045 stride-1 listing: store lid+1 at lid*4, load the next
# lane's slot ((lid+1)&63)*4 four times, fold the loads into the output.
LISTING = """BB0:
\tv_add_nc_u32_e32 v2, 1, v0
\tv_and_b32_e32 v3, 63, v2
\tv_add_nc_u32_e32 v8, 1, v3
\ts_branch BB7
BB9:
\tv_lshlrev_b32_e32 v9, 2, v0
\tds_store_b32 v9, v2
\tv_lshlrev_b32_e32 v10, 2, v3
\tds_load_b32 v11, v10
\tv_cvt_f32_u32_e32 v12, v8
\tds_store_b32 v9, v2
\tds_load_b32 v13, v10
\tds_store_b32 v9, v2
\tds_load_b32 v14, v10
\tds_store_b32 v9, v2
\tds_load_b32 v10, v10
\tv_cvt_f32_u32_e32 v11, v11
\tv_sub_f32_e32 v11, v11, v12
\tv_dual_add_f32 v4, v4, v11 :: v_dual_add_f32 v5, v5, v7
\tv_cvt_f32_u32_e32 v13, v13
\tv_dual_sub_f32 v13, v13, v12 :: v_dual_add_f32 v4, v4, v6
\tv_dual_add_f32 v4, v4, v13 :: v_dual_add_f32 v5, v5, v14
\tv_dual_sub_f32 v10, v10, v12 :: v_dual_add_f32 v5, v5, v7
\tv_dual_add_f32 v4, v10, v4 :: v_dual_add_f32 v5, v5, v10
BB7:
\ts_cmp_ge_u32 s0, s4
\ts_cbranch_scc0 BB9
BB11:
\tbuffer_store_b128 v[4:7], v1, s[0:3], 0 offen
\ts_endpgm
"""


def test_correct_listing_passes():
    r = lds_audit.audit(LISTING, GATE, 1, "exchange")
    assert r["passed"], r["problems"]
    assert r["loads_reaching_output"] == ["load0", "load1", "load2", "load3"]


def test_wrong_neighbor_mask_fails():
    r = lds_audit.audit(LISTING.replace("v_and_b32_e32 v3, 63, v2", "v_and_b32_e32 v3, 62, v2"), GATE, 1, "exchange")
    assert not r["passed"] and any("load" in p for p in r["problems"])


def test_wrong_stride_fails():
    assert not lds_audit.audit(LISTING, GATE, 2, "exchange")["passed"]


def test_wrong_store_value_fails():
    r = lds_audit.audit(LISTING.replace("v_add_nc_u32_e32 v2, 1, v0", "v_add_nc_u32_e32 v2, 2, v0"), GATE, 1, "exchange")
    assert not r["passed"]


def test_load_not_reaching_output_fails():
    broken = LISTING.replace("v_dual_add_f32 v4, v4, v13 :: v_dual_add_f32 v5, v5, v14",
                             "v_dual_add_f32 v4, v4, v6 :: v_dual_add_f32 v5, v5, v7")
    r = lds_audit.audit(broken, GATE, 1, "exchange")
    assert not r["passed"] and any("not reaching" in p for p in r["problems"])


def test_unknown_address_fails_closed():
    r = lds_audit.audit(LISTING.replace("v_lshlrev_b32_e32 v10, 2, v3", "v_bfrev_b32_e32 v10, v3"), GATE, 1, "exchange")
    assert not r["passed"]
