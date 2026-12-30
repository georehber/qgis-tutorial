import glob
import os

from qgis.core import (
    QgsLayoutItemLabel,
    QgsLayoutItemLegend,
    QgsLayoutItemMap,
    QgsLayoutItemPicture,
    QgsLayoutItemRegistry,
    QgsLayoutItemScaleBar,
    QgsPrintLayout,
    QgsProject,
)
from qgis.gui import QgsGui, QgsLayoutView
from qgis.PyQt.QtCore import QRect
from qgis.PyQt.QtWidgets import (
    QAbstractItemView,
    QAction,
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDockWidget,
    QGroupBox,
    QMainWindow,
    QTabBar,
    QToolButton,
    QWidget,
)

from . import checks

ITEM_DOCK, LIST_DOCK = "ItemDock", "ItemsDock"
TYPES = QgsLayoutItemRegistry.ItemType
KINDS = {
    "map": (TYPES.LayoutMap, 0), "label": (TYPES.LayoutLabel, 0), "legend": (TYPES.LayoutLegend, 0),
    "scalebar": (TYPES.LayoutScaleBar, 0), "arrow": (TYPES.LayoutPicture, -1)}
SMALLEST_MAIN, WIDER, STRONG = 0.35, 3, 0.8
SYMBOL_HEIGHT = 60


def designer(iface):
    project = QgsProject.instance()
    for found in reversed(iface.openLayoutDesigners()):
        layout = found.layout()
        if layout is not None and layout.project() is project and found.window().isVisible():
            return found
    return None


def window(iface):
    found = designer(iface)
    return found.window() if found is not None else None


def _layout(iface):
    found = designer(iface)
    if found is not None:
        return found.layout()
    saved = QgsProject.instance().layoutManager().printLayouts()
    return saved[-1] if saved else None


def _items(iface, kind):
    layout = _layout(iface)
    return [x for x in layout.items() if isinstance(x, kind)] if layout is not None else []


def _area(item):
    size = item.sceneBoundingRect()
    return size.width() * size.height()


def main_map(iface):
    layout, maps = _layout(iface), _items(iface, QgsLayoutItemMap)
    if not maps:
        return None
    found, page = max(maps, key=_area), layout.pageCollection().page(0)
    return found if page is not None and _area(found) >= SMALLEST_MAIN * _area(page) else None


def inset(iface):
    main = main_map(iface)
    others = [x for x in _items(iface, QgsLayoutItemMap) if x is not main]
    others = [x for x in others if main is not None and _area(x) < _area(main) * 0.5]
    return others[0] if others else None


def _names(layers, words):
    return any(os.path.splitext(os.path.basename(x.source().split("|")[0]))[0].lower() in words for x in layers)


def _shows(item, words):
    layers = item.layers() if item.keepLayerSet() else QgsProject.instance().layerTreeRoot().checkedLayers()
    return _names(layers, words)


def written(iface):
    return "|".join(x.text() for x in _items(iface, QgsLayoutItemLabel))


def _title(iface, wanted=()):
    for label in _items(iface, QgsLayoutItemLabel):
        text = label.text().strip()
        if text and text != "Lorem ipsum" and checks.holds(text, wanted):
            return label
    return None


def _listed(legend):
    return [x.layer() for x in legend.model().rootGroup().findLayers() if x.layer() is not None]


def _exported(iface, folder):
    found = designer(iface)
    if found is None:
        return False
    if glob.glob(os.path.join(folder, "*.pdf")):
        return True
    item = found.messageBar().currentItem()
    return item is not None and ".pdf" in item.text().lower() and "href" in item.text().lower()


def _strong(symbol):
    return any(x.color().alphaF() * symbol.opacity() >= STRONG for x in symbol.symbolLayers())


def has(iface, lesson, check, folder):
    part, main, small = check["part"], main_map(iface), inset(iface)
    words = {w.lower() for w in lesson.all_words(check["layer"])} if "layer" in check else set()
    if part == "main":
        return main is not None and _shows(main, words)
    if part == "locked":
        return main is not None and main.keepLayerSet() and _names(main.layers(), words)
    if part == "inset":
        return small is not None and _shows(small, words) and small.scale() >= main.scale() * WIDER
    if part == "inset_locked":
        return small is not None and small.keepLayerSet() and _names(small.layers(), words)
    if part == "overview":
        return small is not None and any(x.linkedMap() is main for x in small.overviews().asList())
    if part == "overview_strong":
        return small is not None and any(
            x.linkedMap() is main and _strong(x.frameSymbol())
            for x in small.overviews().asList())
    if part == "framed":
        return small is not None and small.frameEnabled()
    if part == "large_text":
        return any(x.textFormat().size() >= check["size"] for x in _items(iface, QgsLayoutItemLabel))
    if part == "text":
        return _title(iface, check.get("contains", ())) is not None
    if part == "scalebar":
        return main is not None and any(x.linkedMap() is main for x in _items(iface, QgsLayoutItemScaleBar))
    if part == "arrow":
        return bool(_items(iface, QgsLayoutItemPicture))
    if part == "legend":
        return main is not None and any(
            x.linkedMap() is main and _names(_listed(x), words) for x in _items(iface, QgsLayoutItemLegend))
    return part == "pdf" and _exported(iface, folder)


def _tools(iface, kind):
    found = window(iface)
    if found is None:
        return []
    wanted, place = KINDS[kind]
    menu = next((a.menu() for a in found.menuBar().actions()
                 if a.menu() is not None and a.menu().objectName() == "mItemMenu"), None)
    registry, same = QgsGui.layoutItemGuiRegistry(), []
    for action in menu.actions() if menu is not None else []:
        if isinstance(action.data(), int):
            metadata = registry.itemMetadata(action.data())
            if metadata is not None and int(metadata.type()) == int(wanted):
                same.append(action)
    return [same[place]] if same else []


def tool_text(iface, kind):
    found = _tools(iface, kind)
    if found:
        return found[0].text().replace("&", "")
    registry, (wanted, place) = QgsGui.layoutItemGuiRegistry(), KINDS[kind]
    same = [registry.itemMetadata(x) for x in registry.itemMetadataIds()]
    same = [x for x in same if int(x.type()) == int(wanted)]
    return same[place].visibleName() if same else kind


def _button(found, action):
    for button in found.findChildren(QToolButton):
        if button.defaultAction() is action and button.isVisible() and not button.visibleRegion().isEmpty():
            return button
    return None


def _whole(widget):
    return widget, widget.rect()


def tool(iface, target):
    found, actions = window(iface), _tools(iface, target["item"])
    if found is None or not actions:
        return None
    button = _button(found, actions[0])
    if button is not None:
        return _whole(button)
    bar = found.menuBar()
    owner = next(a for a in bar.actions() if a.menu() is not None and a.menu().objectName() == "mItemMenu")
    return bar, bar.actionGeometry(owner)


def tool_done(iface, target):
    actions = _tools(iface, target["item"])
    return not actions or actions[0].isChecked()


def page(iface, target):
    found = window(iface)
    view = found.findChild(QgsLayoutView) if found is not None else None
    if view is None:
        return None
    left, top, right, bottom = target["page"]
    start = _layout(iface).pageCollection().page(0).scenePos()
    rect = QRect(view.mapFromScene(start.x() + left, start.y() + top),
                 view.mapFromScene(start.x() + right, start.y() + bottom)).normalized()
    rect = rect.intersected(view.viewport().rect())
    return (view.viewport(), rect) if rect.width() > 8 and rect.height() > 8 else _whole(view.viewport())


def button(iface, target):
    found = window(iface)
    action = found.findChild(QAction, target["press"]) if found is not None else None
    shown = _button(found, action) if action is not None else None
    if shown is not None:
        return _whole(shown)
    if action is None:
        return None
    bar = found.menuBar()
    owner = next((a for a in bar.actions() if a.menu() is not None and action in a.menu().actions()), None)
    return (bar, bar.actionGeometry(owner)) if owner is not None else None


def _part(iface, name):
    if name in ("main", "inset"):
        return main_map(iface) if name == "main" else inset(iface)
    kind = {"text": QgsLayoutItemLabel, "scalebar": QgsLayoutItemScaleBar, "legend": QgsLayoutItemLegend}[name]
    found = _items(iface, kind)
    return next((x for x in found if x.isSelected()), found[0] if found else None)


def _tab(found, dock):
    for bar in found.findChildren(QTabBar):
        for number in range(bar.count()):
            shown = bar.isVisible() and bar.count() > 1 and not bar.visibleRegion().isEmpty()
            if shown and bar.tabText(number) == dock.windowTitle() and bar.currentIndex() != number:
                return bar, bar.tabRect(number)
    return None


def _row(found, item):
    dock = found.findChild(QDockWidget, LIST_DOCK)
    view = dock.findChild(QAbstractItemView) if dock is not None else None
    if view is None or view.model() is None:
        return None
    if view.visibleRegion().isEmpty():
        return _tab(found, dock)
    model = view.model()
    for number in range(model.rowCount()):
        for column in range(model.columnCount()):
            index = model.index(number, column)
            if index.data() == item.displayName():
                return view.viewport(), view.visualRect(index)
    return None


def _named(dock, name):
    same = dock.findChildren(QWidget, name)
    return next((w for w in same if w.isVisible()), same[0] if same else None)


def _property_widget(found, target):
    dock = found.findChild(QDockWidget, ITEM_DOCK)
    if dock is None:
        return None
    widget = _named(dock, target["property"])
    if "opened_by" in target and (widget is None or not widget.isVisible()):
        return _named(dock, target["opened_by"])
    return widget


def back_button(iface):
    found = window(iface)
    dock = found.findChild(QDockWidget, ITEM_DOCK) if found is not None else None
    button = _named(dock, "mBackButton") if dock is not None else None
    return button if button is not None and button.isVisible() else None


def _symbol(view, name):
    model, root = view.model(), view.rootIndex()
    for number in range(model.rowCount(root)):
        index = model.index(number, 0, root)
        if index.data() == name:
            shown = view.viewport().visibleRegion().boundingRect()
            if view.visualRect(index).intersected(view.viewport().rect()).height() < SYMBOL_HEIGHT:
                view.scrollTo(index)
            rect = view.visualRect(index).intersected(shown)
            return (view.viewport(), rect) if rect.height() > 4 else None
    return _whole(view)


def prop(iface, target):
    found, item = window(iface), _part(iface, target["part"]) if window(iface) is not None else None
    if item is None:
        return None
    if not item.isSelected():
        return _row(found, item)
    dock, widget = found.findChild(QDockWidget, ITEM_DOCK), _property_widget(found, target)
    if widget is None:
        return None
    if dock.visibleRegion().isEmpty():
        return _tab(found, dock)
    if not widget.isVisible() and back_button(iface) is not None:
        return _whole(back_button(iface))
    if not widget.isVisible():
        box = widget.parentWidget()
        while box is not None and not (isinstance(box, QGroupBox) and box.isVisible()):
            box = box.parentWidget()
        widget = box
    if widget is None:
        return None
    if "symbol" in target and isinstance(widget, QAbstractItemView):
        return _symbol(widget, target["symbol"])
    shown = widget.visibleRegion().boundingRect()
    if isinstance(widget, QGroupBox):
        shown.setHeight(min(shown.height(), 24))
    return (widget, shown) if shown.height() > 4 else None


def prop_done(iface, lesson, target):
    found, item = window(iface), _part(iface, target["part"]) if window(iface) is not None else None
    if item is None:
        return True
    if not item.isSelected():
        return False
    widget = _property_widget(found, target)
    if widget is None:
        return False
    if "checked" in target:
        if isinstance(widget, QGroupBox):
            return widget.isChecked() == target["checked"]
        return isinstance(widget, QCheckBox) and widget.isChecked() == target["checked"]
    if target.get("has_overview"):
        return bool(item.overviews().asList())
    if target.get("holds_main") and isinstance(widget, QComboBox):
        main = main_map(iface)
        return main is not None and widget.currentText() == main.displayName()
    return False


def reopen(iface):
    saved = _layout(iface)
    if saved is None:
        saved = QgsPrintLayout(QgsProject.instance())
        saved.initializeDefaults()
        saved.setName("GeoRehber")
        QgsProject.instance().layoutManager().addLayout(saved)
    iface.openLayoutDesigner(saved)


def reveal(iface, target):
    found = window(iface)
    if found is None or target.get("type") != "layout_property":
        return
    item = _part(iface, target["part"])
    if item is None:
        return
    if not item.isSelected():
        _layout(iface).setSelectedItem(item)
    dock = found.findChild(QDockWidget, ITEM_DOCK)
    dock.show()
    dock.raise_()


def property_state(iface, target):
    found = window(iface)
    widget = _property_widget(found, target) if found is not None else None
    return (widget.objectName(), widget.isVisible()) if widget is not None else None


def scroll_to(iface, target):
    found = window(iface)
    widget = _property_widget(found, target) if found is not None else None
    if widget is None:
        return
    while widget is not None and not widget.isVisible():
        widget = widget.parentWidget()
    area = widget
    while area is not None and not area.inherits("QScrollArea"):
        if isinstance(area, (QMainWindow, QDockWidget)):
            return
        area = area.parentWidget()
    if area is not None and widget is not None:
        area.ensureWidgetVisible(widget)


def name_box():
    for widget in QApplication.topLevelWidgets():
        if isinstance(widget, QDialog) and widget.isVisible() and widget.inherits("QgsNewNameDialog"):
            return widget
    return None


def fit(iface):
    found = designer(iface)
    if found is not None:
        found.view().zoomFull()
