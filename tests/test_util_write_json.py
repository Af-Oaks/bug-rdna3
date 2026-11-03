import json

import pytest

from core import util


class Boom:
    pass


def test_write_json_failure_keeps_previous_file(tmp_path):
    target = tmp_path / "artifacts.json"
    util.write_json(target, {"artifacts": [1, 2, 3]})
    with pytest.raises(TypeError):
        util.write_json(target, {"artifacts": [Boom()]})
    assert json.loads(target.read_text(encoding="utf-8")) == {"artifacts": [1, 2, 3]}
    assert [p.name for p in tmp_path.iterdir()] == ["artifacts.json"]


def test_write_json_creates_parent(tmp_path):
    target = tmp_path / "a" / "b.json"
    util.write_json(target, {"x": 1})
    assert util.read_json(target) == {"x": 1}
