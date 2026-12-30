from qgis.core import QgsCoordinateReferenceSystem, QgsCoordinateTransform, QgsCsException, QgsProject, QgsRectangle
from qgis.PyQt.QtCore import QCoreApplication, QPoint, QRect, Qt
from qgis.PyQt.QtWidgets import (
    QAbstractButton,
    QAbstractItemView,
    QApplication,
    QComboBox,
    QDialogButtonBox,
    QDockWidget,
    QListView,
    QListWidget,
    QLineEdit,
    QMenu,
    QMenuBar,
    QScrollArea,
    QTextEdit,
    QToolBar,
    QToolButton,
    QTreeView,
    QWidget,
)

try:
    from qgis.PyQt.QtGui import QAction
except ImportError:
    from qgis.PyQt.QtWidgets import QAction

from . import builder, checks, pages
from .common import tr, ui_language
from .core.lesson import pick


STYLE_DOCK = "LayerStyling"
BESIDE = (STYLE_DOCK, "IdentifyResultsDock")
MARGIN, TITLE_WIDTH = 6, 470
PROJECT_WINDOW = "QgsProjectPropertiesBase"


def clean(text):
    return text.replace("&&", "\0").replace("&", "").replace("\0", "&").rstrip(".").rstrip("…")


def find_action(iface, name):
    found = iface.mainWindow().findChild(QAction, name)
    if found is not None or not name.startswith("mProcessing"):
        return found
    return next((a for a in _menu_actions(iface.mainWindow().menuBar()) if a.objectName() == name), None)


def _menu_actions(menu):
    for action in menu.actions():
        if action.menu() is not None:
            yield from _menu_actions(action.menu())
        else:
            yield action


def find_dock(iface, name):
    return iface.mainWindow().findChild(QDockWidget, name)


def action_text(iface, name):
    action = find_action(iface, name)
    return clean(action.text()) if action is not None else name


def dock_text(iface, name):
    dock = find_dock(iface, name)
    return clean(dock.windowTitle()) if dock is not None else name


def home_text():
    return QCoreApplication.translate("QgsBrowserModel", "Project Home")


def action_button(iface, name):
    action = find_action(iface, name)
    if action is None:
        return None
    window = iface.mainWindow()
    for button in window.findChildren(QToolButton):
        if not button.isVisible() or button.visibleRegion().isEmpty():
            continue
        if button.defaultAction() is action or action in button.actions():
            return button
    return None


def item_action(iface, item):
    if item.startswith("panel:"):
        dock = find_dock(iface, item[6:])
        return dock.toggleViewAction() if dock is not None else None
    if item.startswith("submenu:"):
        _, name, number = item.split(":")
        menu = iface.mainWindow().findChild(QMenu, name)
        actions = menu.actions() if menu is not None else []
        if number == "end":
            last = next((i for i, a in enumerate(actions) if a.isSeparator()), 0)
            return actions[last - 1] if last else None
        return actions[int(number)] if int(number) < len(actions) else None
    return find_action(iface, item)


def menu_trail(iface, item):
    action = item_action(iface, item)

    def walk(menu, trail):
        for entry in menu.actions():
            here = trail + [(menu, entry)]
            if entry is action:
                return here
            sub = entry.menu()
            if isinstance(sub, QMenu):
                found = walk(sub, here)
                if found:
                    return found
        return []

    if action is None:
        return []
    bar = iface.mainWindow().menuBar()
    for top in bar.actions():
        if isinstance(top.menu(), QMenu):
            found = walk(top.menu(), [(bar, top)])
            if found:
                return found
    return []


def menu_path(iface, item):
    return " > ".join(clean(action.text()) for _, action in menu_trail(iface, item))


def _widget_rect(widget):
    return widget, QRect(QPoint(0, 0), widget.size())


def _tree_rows(view, texts):
    model = view.model()
    best = None
    index = model.index(0, 0, view.rootIndex()) if model is not None else None
    guard = 0
    while index is not None and index.isValid() and guard < 5000:
        guard += 1
        text = str(index.data() or "").lower()
        for rank, wanted in enumerate(texts):
            if text == wanted.lower() and (best is None or rank < best[0]):
                best = (rank, index)
        if best is not None and best[0] == 0:
            break
        index = view.indexBelow(index)
    return best[1] if best else None


def _row(view, index):
    rect = view.visualRect(index)
    port = view.viewport()
    rect.setLeft(max(0, rect.left() - 4))
    rect.setRight(min(rect.right() + 8, port.width() - 2))
    if rect.isEmpty() or not port.rect().intersects(rect):
        return None
    return port, rect.intersected(port.rect())


def _tree(iface, lesson, language, target):
    dock = find_dock(iface, target["dock"])
    if dock is None or not dock.isVisible():
        return None
    texts = []
    for key in target.get("items", []):
        word = home_text() if key == "home" else lesson.word(key, language) + ".geojson"
        texts.append(word)
    for view in dock.findChildren(QTreeView):
        if view.isVisible():
            index = _tree_rows(view, texts)
            found = _row(view, index) if index is not None else None
            if found:
                return found
    return _widget_rect(dock)


def _layer(iface, lesson, target):
    view = iface.layerTreeView()
    layer = checks.find_layer(lesson, target["layer"])
    if layer is None or not view.isVisible():
        return None
    index = _tree_rows(view, [layer.name()])
    return _row(view, index) if index is not None else None


def _map(iface, target):
    canvas = iface.mapCanvas()
    crs = canvas.mapSettings().destinationCrs()
    box = QgsRectangle(*target["box"])
    try:
        if crs.isValid():
            world = QgsCoordinateReferenceSystem("EPSG:4326")
            box = QgsCoordinateTransform(world, crs, QgsProject.instance()).transformBoundingBox(box)
    except QgsCsException:
        return None
    pixels = canvas.mapSettings().mapToPixel()
    a = pixels.transform(box.xMinimum(), box.yMaximum())
    b = pixels.transform(box.xMaximum(), box.yMinimum())
    rect = QRect(QPoint(int(a.x()), int(a.y())), QPoint(int(b.x()), int(b.y())))
    port = canvas.viewport()
    rect = rect.intersected(port.rect().adjusted(6, 6, -6, -6))
    return (port, rect) if rect.width() > 8 and rect.height() > 8 else None


def in_group(iface, name):
    button = action_button(iface, name)
    return button is not None and button.defaultAction() not in (None, find_action(iface, name))


def _action(iface, name):
    button = action_button(iface, name)
    if button is None:
        return None
    if not in_group(iface, name):
        return _widget_rect(button)
    action, menu = find_action(iface, name), QApplication.activePopupWidget()
    if isinstance(menu, QMenu) and action in menu.actions():
        rect = menu.actionGeometry(action)
        return (menu, rect) if not rect.isEmpty() else None
    return _widget_rect(button)


def _menu(iface, target):
    for owner, action in reversed(menu_trail(iface, target["item"])):
        if isinstance(owner, QMenuBar) and owner.isNativeMenuBar():
            return None
        if owner.isVisible():
            rect = owner.actionGeometry(action)
            return (owner, rect) if not rect.isEmpty() else None
    return None


def _area(iface, name):
    window = iface.mainWindow()
    if name == "canvas":
        return _widget_rect(iface.mapCanvas().viewport())
    if name == "crs":
        button = window.statusBar().findChild(QToolButton, "mOntheFlyProjectionStatusButton")
        return _widget_rect(button) if button is not None and button.isVisible() else None
    if name == "statusbar":
        bar = window.statusBar()
        return _widget_rect(bar) if bar.isVisible() else None
    area = QRect()
    for bar in window.findChildren(QToolBar):
        if bar.isVisible() and not bar.isFloating() and bar.parentWidget() is window:
            if window.toolBarArea(bar) == Qt.ToolBarArea.TopToolBarArea:
                area = area.united(bar.geometry())
    return (window, area) if not area.isEmpty() else None


def _close_button(iface, name):
    dock = find_dock(iface, name)
    button = dock.findChild(QAbstractButton, "qt_dockwidget_closebutton") if dock is not None else None
    return _widget_rect(button) if button is not None and button.isVisible() else None


def _dialog_window(target):
    return checks.find_window(target.get("window", checks.PLUGIN_WINDOW))


def _dialog_widget(target):
    window = _dialog_window(target)
    if window is None:
        return None
    if target["widget"] == "editor":
        return next((w for w in window.findChildren(QWidget) if w.inherits("QgsCodeEditor") and w.isVisible()), None)
    buttons = {"close": QDialogButtonBox.StandardButton.Close, "ok": QDialogButtonBox.StandardButton.Ok}
    if target["widget"] in buttons:
        box = window.findChild(QDialogButtonBox)
        return box.button(buttons[target["widget"]]) if box is not None else None
    return window.findChild(QWidget, target["widget"])


def _dialog(target):
    widget = _dialog_widget(target)
    return _widget_rect(widget) if widget is not None and widget.isVisible() else None


def _filled(target):
    widget = _dialog_widget(target)
    if "checked" in target:
        return widget is not None and widget.isChecked() == target["checked"]
    if isinstance(widget, QTextEdit):
        text = widget.toPlainText()
    else:
        text = widget.text() if widget is not None and hasattr(widget, "text") else ""
    return target["until"].lower() in text.lower() if target["until"] else not text.strip()


def _style_dock(iface):
    dock = find_dock(iface, STYLE_DOCK)
    return dock if dock is not None and dock.isVisible() else None


def _style_widget(iface, target):
    dock = _style_dock(iface)
    if dock is None:
        return None
    name = target["widget"]
    if name == "tab":
        name = "mOptionsListWidget"
    if name in ("value", "expression"):
        found = [w for n in ("mExpressionWidget", "mFieldExpressionWidget") for w in dock.findChildren(QWidget, n)]
        kind = QComboBox if name == "value" else QToolButton
        combos = [c for w in found if w.isVisible() for c in w.findChildren(kind) if c.parentWidget() is w]
        return combos[0] if combos else None
    return next((w for w in dock.findChildren(QWidget, name) if w.isVisible()), None)


def _style_done(iface, target):
    widget = _style_widget(iface, target)
    if widget is None:
        return False
    if target["widget"] == "tab":
        return widget.currentRow() == target["row"]
    if "data" in target:
        return widget.currentData() == target["data"]
    if "holds" in target:
        value = _style_widget(iface, {"widget": "value"})
        return value is not None and target["holds"] in value.currentText()
    if "number" in target:
        return widget.value() == target["number"]
    if "row" in target:
        return widget.currentIndex() == target["row"]
    if target.get("filled"):
        return bool(widget.currentText().strip())
    return False


def _style(iface, target):
    widget = _style_widget(iface, target)
    if widget is None:
        return None
    if target["widget"] == "tab":
        rect = widget.visualItemRect(widget.item(target["row"]))
        return widget.viewport(), rect.intersected(widget.viewport().rect())
    visible = widget.visibleRegion().boundingRect()
    return (widget, visible) if visible.height() > 4 else None


def _crs_row(target):
    window = checks.find_window(PROJECT_WINDOW)
    if window is None:
        return None, None
    for view in window.findChildren(QTreeView):
        if not view.isVisible():
            continue
        found = view.model().match(
            view.model().index(0, 1), Qt.ItemDataRole.DisplayRole, target["code"], 1,
            Qt.MatchFlag.MatchExactly | Qt.MatchFlag.MatchRecursive) if view.model() is not None else []
        if found:
            return view, found[0]
    return None, None


def _crs(target):
    view, index = _crs_row(target)
    if view is None:
        return None
    rect = view.visualRect(index.siblingAtColumn(0)).united(view.visualRect(index))
    rect = rect.intersected(view.viewport().rect())
    return (view.viewport(), rect) if rect.height() > 4 else _widget_rect(view)


def _crs_done(target):
    view, index = _crs_row(target)
    if view is None:
        return False
    chosen = view.currentIndex()
    return chosen.isValid() and chosen.siblingAtColumn(1).data() == target["code"]


def _tool_button(target):
    window = checks.tool_window()
    if window is None:
        return None
    if target["button"] == "input":
        return next((c for c in window.findChildren(QComboBox) if c.inherits("QgsMapLayerComboBox")), None)
    box = next((b for b in window.findChildren(QDialogButtonBox) if b.isVisible()), None)
    if box is None:
        return None
    if target["button"] == "close":
        return box.button(QDialogButtonBox.StandardButton.Close)
    names = {"Run", clean(QCoreApplication.translate("QgsProcessingAlgorithmDialogBase", "Run")),
             clean(QCoreApplication.translate("AlgorithmDialog", "Run"))}
    return next((b for b in box.buttons() if b.isVisible() and clean(b.text()) in names), None)


def _tool(target):
    button = _tool_button(target)
    return _widget_rect(button) if button is not None and button.isVisible() else None


def _tool_done(lesson, target):
    button = _tool_button(target)
    if button is None or not button.isVisible():
        return True
    if target["button"] == "input":
        wanted = lesson.all_words(target["layer"])
        return any(button.currentText().split(" [")[0] == word for word in wanted)
    return False


def style_button(iface):
    layers, dock = find_dock(iface, "Layers"), find_dock(iface, STYLE_DOCK)
    if layers is None or dock is None or not layers.isVisible():
        return None
    title = clean(dock.windowTitle())
    for button in layers.findChildren(QToolButton):
        action = button.defaultAction()
        if action is None or not button.isVisible():
            continue
        if clean(action.text()) == title or action.shortcut().toString() == "F7":
            return button
    return None


def _title_bar(holder, view):
    if not holder.isWindow():
        return holder, QRect(0, 0, holder.width(), view.mapTo(holder, QPoint(0, 0)).y())
    height = holder.geometry().top() - holder.frameGeometry().top()
    return holder, QRect(0, -height + MARGIN, min(TITLE_WIDTH, holder.width()), height - 2 * MARGIN)


def _table(lesson, language, target):
    found = checks.table_place(lesson, target.get("layer", "countries"))
    if found is None:
        return None
    view, holder = found
    header, side = view.horizontalHeader(), view.verticalHeader()
    if target["part"] == "title":
        return _title_bar(holder, view)
    if target["part"] == "headers":
        return _widget_rect(header.viewport())
    if target["part"] == "line":
        row = target["row"]
        rect = QRect(0, side.sectionViewportPosition(row), view.viewport().width(), side.sectionSize(row))
        return view.viewport(), rect
    column = checks.table_column(lesson, view, target["field"])
    if column < 0:
        return None
    if target["part"] == "header":
        return header.viewport(), QRect(header.sectionViewportPosition(column), 0, header.sectionSize(column),
                                        header.height())
    row = _table_row(lesson, view, target, column)
    if row is None:
        return None
    rect = QRect(0, side.sectionViewportPosition(row), side.width(), side.sectionSize(row))
    inside = rect.intersected(side.viewport().rect())
    return (side.viewport(), inside) if inside.height() > 6 else _widget_rect(view)


def _table_row(lesson, view, target, column):
    model, wanted = view.model(), lesson.all_words(target["word"])
    return next((x for x in range(model.rowCount()) if str(model.index(x, column).data() or "") in wanted), None)


def show_row(lesson, target):
    view = checks.table_view(lesson, target.get("layer", "countries"))
    if view is None or target["part"] not in ("row", "line"):
        return
    row = target.get("row")
    if row is None:
        row = _table_row(lesson, view, target, checks.table_column(lesson, view, target["field"]))
    if row is not None:
        view.scrollTo(view.model().index(row, 0))


def _plugin(target):
    window = checks.plugin_window()
    view = window.findChild(QListView, "vwPlugins") if window is not None else None
    model = view.model() if view is not None else None
    if model is None:
        return None
    for number in range(model.rowCount(view.rootIndex())):
        index = model.index(number, 0, view.rootIndex())
        if str(index.data() or "").lower() == target["text"].lower():
            return _row(view, index) or _widget_rect(view)
    return _all_tab(window)


def _all_tab(window):
    tabs = window.findChild(QListWidget, "mOptionsListWidget")
    if tabs is None or tabs.currentRow() == 0:
        return None
    return tabs.viewport(), tabs.visualItemRect(tabs.item(0))


def _resolve(iface, lesson, language, target):
    kind = target["type"]
    if kind == "menu":
        return _menu(iface, target)
    if kind == "area":
        return _area(iface, target["name"])
    if kind == "dock_close":
        return _close_button(iface, target["name"])
    if kind == "dialog":
        return _dialog(target)
    if kind == "build":
        found = builder.place(lesson, language, target)
        return found[:2] if found is not None else None
    if kind == "plugin":
        return _plugin(target)
    if kind == "table":
        return _table(lesson, language, target)
    if kind == "style":
        return _style(iface, target)
    if kind == "plugin_part":
        widget = _own_widget(target)
        return _widget_rect(widget) if widget is not None and widget.isVisible() else None
    if kind.startswith("layout_"):
        if kind == "layout_name":
            widget = _name_widget(target)
            return _widget_rect(widget) if widget is not None else None
        return {"layout_tool": pages.tool, "layout_page": pages.page, "layout_button": pages.button,
                "layout_property": pages.prop}[kind](iface, target)
    if kind == "tool":
        return _tool(target)
    if kind == "crs":
        return _crs(target)
    if kind == "style_button":
        button = style_button(iface)
        return _widget_rect(button) if button is not None else None
    if kind == "action":
        return _action(iface, target["name"])
    if kind == "tree":
        return _tree(iface, lesson, language, target)
    if kind == "layer":
        return _layer(iface, lesson, target)
    if kind == "map":
        return _map(iface, target)
    dock = find_dock(iface, target["name"])
    return _widget_rect(dock) if dock is not None and dock.isVisible() else None


def current(iface, lesson, language, items):
    for number, target in enumerate(items):
        if target["type"] == "build" and number + 1 < len(items) and builder.done(lesson, language, target):
            continue
        if target["type"] == "action" and number + 1 < len(items):
            action = find_action(iface, target["name"])
            if action is not None and action.isCheckable() and action.isChecked():
                continue
        if target["type"] in ("dialog", "plugin") and number + 1 < len(items):
            if _dialog_window(target) is None or (("until" in target or "checked" in target) and _filled(target)):
                continue
        if target["type"] == "style" and number + 1 < len(items):
            if _style_dock(iface) is None or _style_done(iface, target):
                continue
        if target["type"] == "plugin_part" and number + 1 < len(items) and _own_done(lesson, target):
            continue
        if target["type"].startswith("layout_") and number + 1 < len(items) and _layout_done(iface, lesson, target):
            continue
        if target["type"] == "tool" and number + 1 < len(items) and _tool_done(lesson, target):
            continue
        if target["type"] == "crs" and number + 1 < len(items):
            if checks.find_window(PROJECT_WINDOW) is None or _crs_done(target):
                continue
        if target["type"] == "table" and number + 1 < len(items) and not checks.any_table():
            continue
        if target["type"] == "plugin" and number + 1 < len(items) and checks.plugin_selected(iface, None, target):
            continue
        return target
    return None


def seen(iface, lesson, language, target):
    return target["type"] != "menu" and _resolve(iface, lesson, language, target) is not None


def locate(iface, lesson, language, items):
    target = current(iface, lesson, language, items)
    return _resolve(iface, lesson, language, target) if target is not None else None


def short_note(iface, lesson, language, items, target, place):
    if target is None or target not in items:
        return None
    if target["type"] == "build":
        found = builder.place(lesson, language, target)
        return found[2] if found is not None else None
    if target["type"] == "plugin":
        window = checks.plugin_window()
        tabs = window.findChild(QListWidget, "mOptionsListWidget") if window is not None else None
        if tabs is not None and place[0] is tabs.viewport():
            return tr("Önce **{x}** sekmesine tıklanır.").format(x=tabs.item(0).text())
    if target["type"] == "layout_property":
        back = pages.back_button(iface)
        if back is not None and place[0] is back:
            return tr("Önce geri okuna basılır.")
        if "symbol" not in target and isinstance(place[0].parentWidget(), QAbstractItemView):
            return tr("Önce bu satıra tıklanır.")
    if "note" in target:
        return pick(target["note"], ui_language())
    if target["type"] == "action" and in_group(iface, target["name"]) and isinstance(place[0], QToolButton):
        return tr("Bu düğmenin sağındaki küçük oka basılır, açılan listeden **{x}** seçilir.").format(
            x=action_text(iface, target["name"]))
    if target["type"] != "dialog" or not any(x["type"] == "build" for x in items[:items.index(target)]):
        return None
    widget = _dialog_widget(target)
    if not isinstance(widget, QAbstractButton):
        return None
    if "checked" in target:
        return tr("**{x}** kutusu işaretlenir.").format(x=clean(widget.text()))
    return tr("İfade tamam. **{x}** düğmesine basılır.").format(x=clean(widget.text()))


def _own_widget(target):
    return getattr(checks.plugin_own(target["package"]), target["attr"], None)


def _own_done(lesson, target):
    widget = _own_widget(target)
    if widget is None:
        return True
    if "want" in target:
        return checks.widget_is(widget, target["want"])
    if "layer" in target:
        return widget.currentLayer() is not None and widget.currentLayer() == checks.find_layer(lesson, target["layer"])
    return bool(target.get("filled")) and bool(widget.filePath().strip())


def _name_widget(target):
    box = pages.name_box()
    if box is None:
        return None
    if target["field"] == "text":
        return box.findChild(QLineEdit)
    return box.findChild(QDialogButtonBox).button(QDialogButtonBox.StandardButton.Ok)


def _name_done(target):
    widget = _name_widget(target)
    return widget is None or (target["field"] == "text" and bool(widget.text().strip()))


def _layout_done(iface, lesson, target):
    kind = target["type"]
    if kind == "layout_name":
        return _name_done(target)
    if kind == "layout_tool":
        return pages.tool_done(iface, target)
    return kind == "layout_property" and pages.prop_done(iface, lesson, target)


def reveal(iface, target):
    if target["type"].startswith("layout_") and target["type"] != "layout_name":
        pages.reveal(iface, target)
        return
    if target["type"] == "style":
        widget = _style_widget(iface, target)
        area = widget.parentWidget() if widget is not None else None
        while area is not None and not isinstance(area, QScrollArea):
            area = area.parentWidget()
        if area is not None:
            area.ensureWidgetVisible(widget)
        return
    name = {"tree": target.get("dock"), "layer": "Layers", "dock": target.get("name"),
            "dock_close": target.get("name")}.get(target["type"])
    dock = find_dock(iface, name) if name else None
    if dock is not None:
        dock.show()
        dock.raise_()
