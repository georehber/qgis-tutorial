import copy
import json
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PLUGIN = os.path.join(ROOT, "georehber_tutorial")
sys.path.insert(0, PLUGIN)

from core import lesson as L  # noqa: E402
from core.english import STRINGS  # noqa: E402
from core.progress import Progress  # noqa: E402

LESSONS = os.path.join(PLUGIN, "lessons")
FILES = sorted(os.listdir(LESSONS))


def raw(name):
    with open(os.path.join(LESSONS, name), encoding="utf-8") as f:
        return json.load(f)


@pytest.mark.parametrize("name", FILES)
def test_lesson_is_valid(name):
    assert L.problems(raw(name)) == []


@pytest.mark.parametrize("name", FILES)
def test_lesson_files_exist(name):
    data = raw(name)
    for key in data["files"]:
        for lang in L.LANGUAGES:
            vector = os.path.join(PLUGIN, "data", lang, data["words"][key][lang] + ".geojson")
            assert os.path.exists(vector) or os.path.exists(os.path.join(PLUGIN, "data", "shared", key + ".tif"))


def test_ids_and_order_are_unique():
    lessons = L.load_all(LESSONS)
    assert len({x.id for x in lessons}) == len({x.order for x in lessons}) == len(lessons)


@pytest.mark.parametrize("change,message", [
    (lambda d: d["steps"][0]["text"].pop("tr"), "missing in en or tr"),
    (lambda d: d["steps"][0]["check"].update(type="magic"), "bad check"),
    (lambda d: d["steps"][19]["check"].update(layer="rivers"), "unknown word"),
    (lambda d: d["steps"][0]["targets"].append({"type": "action"}), "bad target"),
    (lambda d: d["steps"][26]["check"].update(answer=9), "out of range"),
    (lambda d: d["steps"][0]["title"].update(en="{word:cities}"), "placeholders differ"),
    (lambda d: d["steps"][0]["title"].update(en="{x:y}", tr="{x:y}"), "unknown placeholder"),
    (lambda d: d["steps"][0]["targets"][0].update(name="sky"), "unknown area"),
    (lambda d: d["steps"][2].pop("hint"), "hint"),
    (lambda d: d["steps"][26]["check"]["options"][0].pop("why"), "option why"),
    (lambda d: d["steps"][26]["check"].pop("explain"), "explain"),
    (lambda d: d.pop("words"), "words is missing"),
])
def test_mistakes_are_reported(change, message):
    data = copy.deepcopy(raw("01-first-map.json"))
    change(data)
    assert any(message in p for p in L.problems(data))


def test_html_is_escaped():
    text = L.to_html("**a** < {word:x}\nb", lambda k, v: "<i>" + v)
    assert text == "<b>a</b> &lt; <b>&lt;i&gt;x</b><br>b"


def test_code_is_marked():
    assert "monospace" in L.to_html('`"{word:x}" = 1`', lambda k, v: v)


def test_plain_text():
    assert L.to_plain("**a** {word:x}", lambda k, v: v) == "a x"


def test_progress_round_trip():
    p = Progress()
    p.begin("a", "tr")
    p.move("a", 4)
    q = Progress(p.dump())
    assert (q.step("a", 10), q.language("a"), q.started("a"), q.finished("a")) == (4, "tr", True, False)
    assert q.step("a", 3) == 0
    q.finish("a")
    assert (q.started("a"), q.finished("a")) == (False, True)
    q.begin("a", "en")
    assert q.finished("a")


@pytest.mark.parametrize("bad", ["", "x", "[]", '{"a": 5}', '{"a": {"step": "z", "language": 4}}'])
def test_broken_progress_is_ignored(bad):
    p = Progress(bad)
    assert (p.step("a", 5), p.language("a"), p.started("a")) == (0, "", False)


def test_every_string_is_translated():
    import ast
    used = set()
    for name in ("builder.py", "panel.py", "plugin.py", "targets.py"):
        with open(os.path.join(PLUGIN, name), encoding="utf-8") as f:
            for node in ast.walk(ast.parse(f.read())):
                if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "tr":
                    used |= {n.value for n in ast.walk(node.args[0]) if isinstance(n, ast.Constant)}
    assert used == set(STRINGS)


def _written(kind, value, words):
    if kind == "band":
        return f'"{{{"word" if value in words else "raster"}:{value}}}@1"'
    shapes = {"field": '"{word:%s}"', "value": "'{word:%s}'", "function": "%s("}
    return shapes.get(kind, "%s") % value


def test_listed_parts_make_the_shown_expression():
    found = 0
    for name in sorted(os.listdir(LESSONS)):
        with open(os.path.join(LESSONS, name), encoding="utf-8") as f:
            data = json.load(f)
        for step in data["steps"]:
            for target in step.get("targets", []):
                if target["type"] == "build":
                    found += 1
                    made = "".join(_written(*next(iter(p.items())), data["words"]) for p in target["parts"])
                    for text in step["text"].values():
                        shown = "".join(text.split("`")[1::2])
                        assert "".join(shown.split()) == "".join(made.split())
    assert found == 6
