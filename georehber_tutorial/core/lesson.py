import html
import json
import os
import re

LANGUAGES = ("en", "tr")
TARGETS = {
    "action": "name", "tree": "dock", "layer": "layer", "map": "box", "dock": "name", "dock_close": "name",
    "menu": "item", "area": "name", "dialog": "widget", "plugin": "text", "table": "part",
    "style": "widget", "style_button": "dock", "crs": "code", "tool": "button",
    "layout_tool": "item", "layout_page": "page", "layout_button": "press", "layout_property": "property",
    "layout_name": "field", "plugin_part": "attr", "build": "parts",
}
PARTS = ("field", "value", "band", "function", "key", "type")
AREAS = ("canvas", "toolbars", "statusbar", "crs")
KINDS = ("action", "dock", "word", "home", "path", "renderer", "method", "qgis", "raster", "tool", "time")
CHECKS = {
    "layer_added": ("layer",),
    "layer_visible": ("layer", "visible"),
    "active_layer": ("layer",),
    "zoomed_to": ("box", "max_height"),
    "zoomed_out": ("min_width",),
    "identified": ("word",),
    "project_saved": (),
    "choice": ("options", "answer"),
    "read": (),
    "dock": ("name", "visible"),
    "plugins_open": ("visible",),
    "plugins_search": ("text",),
    "plugin_selected": ("text",),
    "plugin_installed": ("package",),
    "setting": ("key", "values"),
    "window": ("name", "visible"),
    "table_open": ("layer",),
    "table_sorted": ("field", "descending"),
    "selection_is": ("layer", "expression"),
    "selection_empty": ("layer",),
    "zoomed_to_selection": ("layer",),
    "filtered": ("layer", "count"),
    "unfiltered": ("layer",),
    "renderer": ("layer", "kind"),
    "graduated": ("layer", "expression", "classes"),
    "categorized": ("layer", "field", "classes"),
    "labels": ("layer", "field"),
    "project_crs": ("code",),
    "full_view": (),
    "identified_value": ("min", "max"),
    "terrain": ("layer", "kind"),
    "layout_open": (),
    "layout_named": ("word",),
    "plugin_dialog": ("package",),
    "plugin_set": ("package", "values"),
    "plugin_input": ("package", "raster", "polygons"),
    "plugin_area": ("package", "word"),
    "layout": ("part",),
    "country_view": ("box", "max_width"),
    "layers_shown": ("shown", "hidden"),
    "raster_where": ("layer",),
    "expression_value": ("window", "layer", "expression"),
}
PLACEHOLDER = re.compile(r"\{(\w+):([^{}]+)\}")
BOLD = re.compile(r"\*\*(.+?)\*\*")
CODE = re.compile(r"`(.+?)`")
CODE_HTML = r'<span style="font-family:Consolas,Menlo,monospace">\1</span>'


class LessonError(ValueError):
    pass


def pick(value, language):
    if isinstance(value, dict):
        return value.get(language) or value.get("en") or ""
    return value or ""


def to_html(text, resolve):
    parts, last = [], 0
    for m in PLACEHOLDER.finditer(text):
        parts.append(html.escape(text[last:m.start()], quote=False))
        parts.append("<b>" + html.escape(resolve(m.group(1), m.group(2)), quote=False) + "</b>")
        last = m.end()
    parts.append(html.escape(text[last:], quote=False))
    return CODE.sub(CODE_HTML, BOLD.sub(r"<b>\1</b>", "".join(parts))).replace("\n", "<br>")


def to_plain(text, resolve):
    return BOLD.sub(r"\1", PLACEHOLDER.sub(lambda m: resolve(m.group(1), m.group(2)), text))


class Lesson:
    def __init__(self, data):
        self.id = data["id"]
        self.order = data["order"]
        self.minutes = data["minutes"]
        self.title = data["title"]
        self.summary = data["summary"]
        self.video = data.get("video") or ""
        self.files = data["files"]
        self.setup = data.get("setup") or []
        self.words = data["words"]
        self.steps = data["steps"]

    def word(self, key, language):
        return pick(self.words[key], language)

    def all_words(self, key):
        return tuple(self.words[key][lang] for lang in LANGUAGES)


def _texts(value, where, errors):
    if not isinstance(value, dict) or any(not str(value.get(lang, "")).strip() for lang in LANGUAGES):
        errors.append(f"{where}: text is missing in en or tr")
        return
    found = [sorted(m.groups() for m in PLACEHOLDER.finditer(value[lang])) for lang in LANGUAGES]
    if found[0] != found[1]:
        errors.append(f"{where}: placeholders differ between languages")


def problems(data):
    errors = []
    for key in ("id", "order", "minutes", "title", "summary", "files", "words", "steps"):
        if key not in data:
            errors.append(f"{key} is missing")
    if errors:
        return errors
    words = data["words"]
    _texts(data["title"], "title", errors)
    _texts(data["summary"], "summary", errors)
    for key, value in words.items():
        _texts(value, f"words.{key}", errors)
    for key in data["files"]:
        if key not in words:
            errors.append(f"files: {key} is not in words")
    for item in data.get("setup", []):
        if item.get("layer") not in data["files"] or not (item.get("color") or item.get("raster") or item.get("line")):
            errors.append(f"setup: bad layer {item}")
    if not data["steps"]:
        errors.append("steps is empty")
    for number, step in enumerate(data["steps"], 1):
        where = f"step {number}"
        check = step.get("check") or {}
        if "section" in step:
            _texts(step["section"], f"{where} section", errors)
        for key in ("title", "text", "hint"):
            if key != "hint" or check.get("type") != "read" or key in step:
                _texts(step.get(key), f"{where} {key}", errors)
            for lang in LANGUAGES:
                for m in PLACEHOLDER.finditer(str((step.get(key) or {}).get(lang, ""))):
                    if m.group(1) not in KINDS:
                        errors.append(f"{where}: unknown placeholder {m.group(0)}")
                    if m.group(1) == "word" and m.group(2) not in words:
                        errors.append(f"{where}: unknown word {m.group(2)}")
        for target in step.get("targets", []):
            need = TARGETS.get(target.get("type"))
            if "note" in target:
                _texts(target["note"], f"{where} note", errors)
            if need is None or need not in target:
                errors.append(f"{where}: bad target {target}")
            elif target["type"] == "area" and target["name"] not in AREAS:
                errors.append(f"{where}: unknown area {target['name']}")
            elif target["type"] == "build":
                for part in target["parts"]:
                    kind, value = next(iter(part.items()))
                    if kind not in PARTS or (kind in ("field", "value") and value not in words):
                        errors.append(f"{where}: bad part {part}")
                    if "why" in part:
                        _texts(part["why"], f"{where} why", errors)
        need = CHECKS.get(check.get("type"))
        if need is None or any(k not in check for k in need):
            errors.append(f"{where}: bad check {check}")
        elif check["type"] == "choice":
            for place, option in enumerate(check["options"]):
                _texts(option, f"{where} option", errors)
                if place != check["answer"]:
                    _texts(option.get("why"), f"{where} option why", errors)
            _texts(check.get("explain"), f"{where} explain", errors)
            if not 0 <= check["answer"] < len(check["options"]):
                errors.append(f"{where}: answer is out of range")
        for key in ("layer", "word", "field"):
            if key in check and check[key] not in words:
                errors.append(f"{where}: unknown word {check[key]}")
    return errors


def load(path):
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    found = problems(data)
    if found:
        raise LessonError(os.path.basename(path) + ": " + "; ".join(found))
    return Lesson(data)


def load_all(folder):
    names = sorted(n for n in os.listdir(folder) if n.endswith(".json"))
    return sorted((load(os.path.join(folder, n)) for n in names), key=lambda x: x.order)
