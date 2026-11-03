"""The chart payload is built column-wise; it must stay valid JSON.

Under pandas 3 a missing cell survives `astype(str)` as NaN, which `json.dumps`
writes as the bare token NaN -- invalid JSON that breaks the page silently.
"""
import json

import numpy as np
import pandas as pd

from analysis import chart


def test_payload_numbers_keep_ints_and_round_the_rest():
    df = pd.DataFrame({"pipeline_hash": ["00ab", "00cd", "00ef"], "stage": ["vs", "fs", "cs"],
                       "vgprs": [3, 4, 5], "ratio": [0.123456, np.nan, 2.0]})
    payload = chart.build_payload(df)
    assert payload["cols"]["vgprs"] == [3, 4, 5]
    assert payload["cols"]["ratio"] == [0.1235, 0, 2]
    assert all(type(v) is int for v in payload["cols"]["vgprs"])


def test_missing_text_cells_take_the_default_and_the_payload_is_strict_json():
    df = pd.DataFrame({"pipeline_hash": ["00ab", None], "stage": ["vs", None], "vgprs": [1, 2]})
    payload = chart.build_payload(df)
    assert payload["stage"] == ["vs", "?"]
    assert payload["provenance"] == ["unknown", "unknown"]
    json.loads(json.dumps(payload, allow_nan=False))
