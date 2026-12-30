from qgis.core import QgsProject
from qgis.PyQt.QtCore import QPoint, QRect
from qgis.PyQt.QtGui import QTextCursor
from qgis.PyQt.QtWidgets import QAbstractItemView, QListView, QPushButton, QTextEdit, QTreeView, QWidget

from . import checks, terrain
from .common import tr, ui_language
from .core.lesson import pick

QUERY_WINDOW = "QgsQueryBuilderBase"
RASTER_WINDOW = "QgsRasterCalcDialogBase"
BANDS = {}
STAGE = "georehberTutorialStage"


def _plain(text):
    return "".join(text.split()).lower()


def _bare(value):
    return str(value or "").strip().strip("'\"").lower()


def _band(lesson, value):
    if value in lesson.words:
        layer = checks.find_layer(lesson, value)
    else:
        known = tuple(sorted((x.id(), x.name()) for x in QgsProject.instance().mapLayers().values()))
        if BANDS.get(value, (None,))[0] != known:
            layer = terrain.find(lesson, value)
            BANDS[value] = known, layer.name() if layer is not None else value
        return BANDS[value][1] + "@1"
    return (layer.name() if layer is not None else value) + "@1"


def _pieces(lesson, language, target):
    found = []
    for part in target["parts"]:
        kind, value = next(iter(part.items()))
        if kind == "field":
            shown = lesson.word(value, language)
            found.append((kind, shown, f'"{shown}"'))
        elif kind == "value":
            shown = lesson.word(value, language)
            found.append((kind, shown, f"'{shown}'"))
        elif kind == "band":
            shown = _band(lesson, value)
            found.append((kind, shown, f'"{shown}"'))
        elif kind == "function":
            found.append((kind, value, value + "("))
        else:
            found.append((kind, value, value))
    return found


def _editor(window):
    if window.objectName() == RASTER_WINDOW:
        return window.findChild(QTextEdit, "mExpressionTextEdit")
    return next((w for w in window.findChildren(QWidget) if w.inherits("QgsCodeEditor") and w.isVisible()), None)


def _text(editor):
    return editor.toPlainText() if isinstance(editor, QTextEdit) else editor.text()


def _progress(text, pieces):
    text, prefix = _plain(text), ""
    for number, (_, _, written) in enumerate(pieces):
        longer = prefix + _plain(written)
        if not text.startswith(longer):
            return number if longer.startswith(text) else None
        prefix = longer
    return len(pieces) if text == prefix else None


def done(lesson, language, target):
    window = checks.find_window(target["window"])
    editor = _editor(window) if window is not None else None
    if editor is None:
        return True
    pieces = _pieces(lesson, language, target)
    return _progress(_text(editor), pieces) == len(pieces)


def _whole(widget):
    return widget, QRect(QPoint(0, 0), widget.size())


def _new_stage(widget, stage):
    if widget.property(STAGE) == stage:
        return False
    widget.setProperty(STAGE, stage)
    return True


def _to_end(editor):
    if isinstance(editor, QTextEdit):
        editor.moveCursor(QTextCursor.MoveOperation.End)
    else:
        last = editor.lines() - 1
        editor.setCursorPosition(last, editor.lineLength(last))


def _row(view, index, stage):
    if _new_stage(view, stage):
        view.scrollTo(index, QAbstractItemView.ScrollHint.PositionAtCenter)
    port = view.viewport()
    rect = view.visualRect(index).intersected(port.rect())
    if rect.isEmpty():
        return _whole(view)
    rect.setLeft(max(0, rect.left() - 4))
    rect.setRight(port.width() - 2)
    return port, rect


def _list_index(view, text):
    model = view.model() if view is not None else None
    if model is None:
        return None
    rows = (model.index(i, 0) for i in range(model.rowCount()))
    return next((x for x in rows if _bare(x.data()) == text.lower()), None)


def _tree_index(view, kind, text):
    model, first = view.model(), None
    for i in range(model.rowCount()):
        group = model.index(i, 0)
        rows = [model.index(j, 0, group) for j in range(model.rowCount(group))]
        index = next((x for x in rows if str(x.data()) == text), None)
        if index is None:
            continue
        if kind != "field" or any(x.data() == "NULL" for x in rows):
            return index
        first = first or index
    return first


def _tree_place(view, kind, text, stage, note):
    index = _tree_index(view, kind, text)
    if index is None:
        return None
    group = index.parent()
    if not view.isExpanded(group):
        note = tr("**{x}** başlığına çift tıklanıp açılır.").format(x=group.data())
        return (*_row(view, group, stage + ":group"), note)
    return (*_row(view, index, stage), note)


def _value_place(window, field, text, stage):
    query = window.objectName() == QUERY_WINDOW
    values = window.findChild(QListView, "lstValues" if query else "mValuesListView")
    note = tr("**{x}** değerine çift tıklanır.").format(x=text)
    if values is not None and values.isVisible():
        index = _list_index(values, text)
        if index is not None:
            return (*_row(values, index, stage), note)
    if query:
        fields = window.findChild(QListView, "lstFields")
    else:
        fields = window.findChild(QTreeView, "mExpressionTreeView")
    if fields is None:
        return None
    if _bare(fields.currentIndex().data()) == field.lower():
        load = window.findChild(QPushButton, "btnGetAllValues" if query else "btnLoadAll")
        if load is not None and load.isVisible():
            label = load.text().replace("&", "")
            return (*_whole(load), tr("**{x}** düğmesine basılır, alandaki değerler sıralanır.").format(x=label))
    note = tr("**{x}** satırına bir kez tıklanır, değerleri yanda gösterilir.").format(x=field)
    if query:
        index = _list_index(fields, field)
        return (*_row(fields, index, stage + ":field"), note) if index is not None else None
    return _tree_place(fields, "field", field, stage + ":field", note)


def _piece_place(window, pieces, number):
    kind, text, _ = pieces[number]
    stage = f"{number}:{text}"
    twice = tr("**{x}** satırına çift tıklanır.").format(x=text)
    if kind == "value":
        field = next(p[1] for p in reversed(pieces[:number]) if p[0] == "field")
        return _value_place(window, field, text, stage)
    if kind == "key":
        for button in window.findChildren(QPushButton):
            if button.isVisible() and button.text().replace("&", "") == text:
                return (*_whole(button), tr("**{x}** düğmesine basılır.").format(x=text))
    names = {RASTER_WINDOW: "mRasterBandsListWidget", QUERY_WINDOW: "lstFields"}
    if kind in ("band", "field") and window.objectName() in names:
        view = window.findChild(QListView, names[window.objectName()])
        index = _list_index(view, text)
        return (*_row(view, index, stage), twice) if index is not None else None
    tree = window.findChild(QTreeView, "mExpressionTreeView")
    if kind != "type" and tree is not None:
        return _tree_place(tree, kind, text, stage, twice)
    return None


def place(lesson, language, target):
    window = checks.find_window(target["window"])
    editor = _editor(window) if window is not None else None
    if editor is None:
        return None
    pieces = _pieces(lesson, language, target)
    number = _progress(_text(editor), pieces)
    if number is None:
        return (*_whole(editor), tr("Kutudaki yazı beklenenden farklı. Fazlası silinir ya da kutu boşaltılıp "
                                    "baştan başlanır."))
    if number == len(pieces):
        return (*_whole(editor), tr("İfade tamam."))
    if _new_stage(editor, str(number)):
        _to_end(editor)
    found = _piece_place(window, pieces, number)
    if found is None:
        found = (*_whole(editor), tr("Kutudaki yazının sonuna **{x}** yazılır.").format(x=pieces[number][2]))
    why = pick(target["parts"][number].get("why"), ui_language())
    return (found[0], found[1], f"{found[2]}\n{why}") if why else found
