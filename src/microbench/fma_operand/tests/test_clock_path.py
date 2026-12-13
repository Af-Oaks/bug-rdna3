"""Local clock diagnostics checked on a different specimen's simulated ISA.

The fixture verifies the diagnostic algorithm only, not MB-065 or a target GPU.
"""
import hashlib
import json
from pathlib import Path

from microbench.fma_operand import clock_packing, clock_path

FIXTURE = Path(__file__).resolve().parents[4] / 'docs/findings/rdna3-behavior/fixtures/navi31-shim-clock8-extended-20261109'


def listing():
    data = (FIXTURE / 'clock8.isa.txt').read_bytes()
    manifest = json.loads((FIXTURE / 'manifest.json').read_text())
    assert hashlib.sha256(data).hexdigest() == manifest['artifacts']['clock8']['isa_sha256']
    return data.decode()


def ordered_realtime_starts(text):
    """Synthetic repair used only for path-algorithm regressions."""
    lines, reads = [], 0
    for line in text.splitlines():
        lines.append(line)
        if 's_sendmsg_rtn_b64' in line:
            if reads in (0, 2):
                lines.append('\ts_waitcnt lgkmcnt(0)')
            reads += 1
    return '\n'.join(lines)


def test_local_clock_diagnostic_rejects_wrong_width_and_corrupted_stamp():
    text = listing()
    assert clock_packing.audit(text, 64, extended=True)['matched']
    assert not clock_path.audit(text, 64, extended=True)['matched']
    text = ordered_realtime_starts(text)
    assert clock_path.audit(text, 64, extended=True)['matched']
    assert not clock_path.audit(text, 32, extended=True)['matched']
    assert not clock_path.audit(text.replace('0xa5c30001', '0xa5c30000'), 64, extended=True)['matched']
    assert not clock_path.audit(text.replace('offset:48', 'offset:64'), 64, extended=True)['matched']


def test_local_clock_diagnostic_rejects_missing_wait_and_reordered_reads():
    text = ordered_realtime_starts(listing())
    marker = 's_sendmsg_rtn_b64 s[18:19], sendmsg(MSG_RTN_GET_REALTIME)'
    head, tail = text.split(marker, 1)
    tail = tail.replace('s_waitcnt lgkmcnt(0)', 's_nop 0', 1)
    assert not clock_path.audit(head + marker + tail, 64, extended=True)['matched']
    line0 = next(line for line in text.splitlines() if 's_getreg_b32 s4' in line)
    line1 = next(line for line in text.splitlines() if 's_getreg_b32 s7' in line)
    reordered = text.replace(line0, 'SWAP_CLOCK_READ', 1).replace(line1, line0, 1).replace('SWAP_CLOCK_READ', line1, 1)
    assert not clock_path.audit(reordered, 64, extended=True)['matched']


def test_mb065_input_guard_moves_load_wait_outside_measured_bracket():
    from microbench.fma_operand import isa

    root = FIXTURE.parent
    before = root / 'navi31-shim-mb065-clock8-20261109'
    after = root / 'navi31-shim-mb065-clock8-guard-20261109'

    def read(folder, pattern):
        data = (folder / f'pattern{pattern}.isa.txt').read_bytes()
        manifest = json.loads((folder / 'manifest.json').read_text())
        assert hashlib.sha256(data).hexdigest() == manifest['artifacts'][str(pattern)]['isa_sha256']
        return data.decode()

    for pattern in (0, 1):
        rejected = clock_path.audit(read(before, pattern), 32, extended=True)
        assert not rejected['matched']
        assert rejected['reason'] == 'wait inside measured cycle bracket'
    for pattern in (0, 1, 2):
        text = read(after, pattern)
        assert isa.audit(text, pattern, 8)['passed']
        assert not clock_path.audit(text, 32, extended=True)['matched']
        text = ordered_realtime_starts(text)
        assert clock_path.audit(text, 32, extended=True)['matched']
        first = next(line for line in text.splitlines() if 's_getreg_b32' in line)
        corrupted = text.replace(first, first + '\n\ts_waitcnt vmcnt(0)', 1)
        assert not clock_path.audit(corrupted, 32, extended=True)['matched']


def test_actual_wave64_mask_operations_do_not_hide_clock_overwrites():
    folder = FIXTURE.parent / 'navi32-mb065-wave64-clock-path-20261109'
    raw = (folder / 'clock8.isa.txt').read_bytes()
    manifest = json.loads((folder / 'manifest.json').read_text())
    assert hashlib.sha256(raw).hexdigest() == manifest['isa_sha256']
    text = raw.decode()
    assert not clock_path.audit(text, 64, extended=True)['matched']
    text = ordered_realtime_starts(text)
    assert clock_path.audit(text, 64, extended=True)['matched']
    first = next(line for line in text.splitlines() if 's_getreg_b32' in line)
    for instruction in ('s_or_b64 s[8:9], s[8:9], 0', 's_nor_b64 s[8:9], s[8:9], 0',
                        's_waitcnt_depctr 0'):
        assert not clock_path.audit(text.replace(first, first + '\n\t' + instruction, 1),
                                    64, extended=True)['matched']


def test_actual_realtime_completion_before_both_cycle_starts():
    folder = FIXTURE.parent / 'navi32-mb065-ordered-realtime-20261109'
    raw = (folder / 'clock8.isa.txt').read_bytes()
    assert hashlib.sha256(raw).hexdigest() == json.loads((folder / 'manifest.json').read_text())['isa_sha256']
    text = raw.decode()
    assert clock_path.audit(text, 64, extended=True)['matched']
    lines = text.splitlines()
    messages = [i for i, line in enumerate(lines) if 's_sendmsg_rtn_b64' in line]
    for index in (messages[0], messages[2]):
        wait = next(i for i in range(index + 1, len(lines)) if 's_waitcnt lgkmcnt(0)' in lines[i])
        changed = '\n'.join([*lines[:wait], '\ts_nop 0', *lines[wait + 1:]])
        assert not clock_path.audit(changed, 64, extended=True)['matched']
