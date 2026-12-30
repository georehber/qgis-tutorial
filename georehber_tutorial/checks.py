import os
import unicodedata

from qgis import utils
from qgis.core import (
    QgsApplication,
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsCsException,
    QgsExpression,
    QgsExpressionContext,
    QgsExpressionContextUtils,
    QgsFeatureRequest,
    QgsProject,
    QgsRectangle,
    QgsSettings,
)
from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtWidgets import (
    QApplication,
    QComboBox,
    QDockWidget,
    QLineEdit,
    QListView,
    QTableView,
    QTreeWidget,
    QTreeWidgetItemIterator,
    QWidget,
)

from . import pages, terrain
from .core.lesson import LANGUAGES, to_plain

TOOL_WINDOW = "QgsProcessingDialogBase"
IDENTIFY_TREE = "lstResults"
PLUGIN_WINDOW = "QgsPluginManagerBase"


def find_layer(lesson, key):
    names = {w.lower() for w in lesson.all_words(key)}
    for layer in QgsProject.instance().mapLayers().values():
        source = layer.source().split("|")[0]
        if os.path.splitext(os.path.basename(source))[0].lower() in names:
            return layer
    return None


def map_extent(iface):
    canvas = iface.mapCanvas()
    crs = canvas.mapSettings().destinationCrs()
    if not crs.isValid():
        return canvas.extent()
    world = QgsCoordinateReferenceSystem("EPSG:4326")
    transform = QgsCoordinateTransform(crs, world, QgsProject.instance())
    try:
        return transform.transformBoundingBox(canvas.extent())
    except QgsCsException:
        return None


def layer_added(iface, lesson, check):
    return find_layer(lesson, check["layer"]) is not None


def layer_visible(iface, lesson, check):
    layer = find_layer(lesson, check["layer"])
    if layer is None:
        return False
    node = QgsProject.instance().layerTreeRoot().findLayer(layer.id())
    return node is not None and node.isVisible() == check["visible"]


def active_layer(iface, lesson, check):
    layer = find_layer(lesson, check["layer"])
    return layer is not None and iface.activeLayer() == layer


def zoomed_to(iface, lesson, check):
    extent = map_extent(iface)
    if extent is None or extent.isEmpty():
        return False
    return extent.contains(QgsRectangle(*check["box"])) and extent.height() <= check["max_height"]


def zoomed_out(iface, lesson, check):
    extent = map_extent(iface)
    return extent is None or extent.width() >= check["min_width"]


def identified(iface, lesson, check):
    words = set(lesson.all_words(check["word"]))
    for tree in iface.mainWindow().findChildren(QTreeWidget, IDENTIFY_TREE):
        it = QTreeWidgetItemIterator(tree)
        while it.value():
            item = it.value()
            if any(item.text(c) in words for c in range(item.columnCount())):
                return True
            it += 1
    return False


def project_saved(iface, lesson, check):
    project = QgsProject.instance()
    return bool(project.fileName()) and not project.isDirty() and bool(project.mapLayers())


def dock(iface, lesson, check):
    found = iface.mainWindow().findChild(QDockWidget, check["name"])
    return found is not None and found.toggleViewAction().isChecked() == check["visible"]


def find_window(name):
    for widget in QApplication.topLevelWidgets():
        if widget.objectName() == name and widget.isVisible():
            return widget
    return None


def tool_window():
    for widget in QApplication.topLevelWidgets():
        if not widget.isVisible() or not widget.inherits("QDialog"):
            continue
        if widget.objectName() == TOOL_WINDOW or widget.findChild(QWidget, TOOL_WINDOW) is not None:
            return widget
    return None


def plugin_window():
    return find_window(PLUGIN_WINDOW)


def renderer(iface, lesson, check):
    layer = find_layer(lesson, check["layer"])
    return layer is not None and layer.renderer() is not None and layer.renderer().type() == check["kind"]


def ranges_fit(layer, style):
    expression = QgsExpression(style.classAttribute())
    context = QgsExpressionContext(QgsExpressionContextUtils.globalProjectLayerScopes(layer))
    values = []
    for feature in layer.getFeatures(QgsFeatureRequest().setFlags(QgsFeatureRequest.Flag.NoGeometry)):
        context.setFeature(feature)
        try:
            values.append(float(expression.evaluate(context)))
        except (TypeError, ValueError):
            continue
    if not values:
        return False
    top = max(r.upperValue() for r in style.ranges())
    return abs(top - max(values)) <= 0.01 * abs(max(values))


def same_values(lesson, layer, written, wanted):
    lang = data_language(lesson, layer)
    first = QgsExpression(written)
    second = QgsExpression(to_plain(wanted, lambda kind, value: lesson.word(value, lang)))
    if first.hasParserError() or not written.strip():
        return False
    context = QgsExpressionContext(QgsExpressionContextUtils.globalProjectLayerScopes(layer))
    request = QgsFeatureRequest().setFlags(QgsFeatureRequest.Flag.NoGeometry).setLimit(30)
    for feature in layer.getFeatures(request):
        context.setFeature(feature)
        try:
            a, b = float(first.evaluate(context)), float(second.evaluate(context))
        except (TypeError, ValueError):
            return False
        if abs(a - b) > 1e-6 * max(1.0, abs(b)):
            return False
    return True


def graduated(iface, lesson, check):
    if not renderer(iface, lesson, dict(check, kind="graduatedSymbol")):
        return False
    layer = find_layer(lesson, check["layer"])
    style = layer.renderer()
    if len(style.ranges()) < check["classes"]:
        return False
    method = check.get("method")
    if method and (style.classificationMethod() is None or style.classificationMethod().id() != method):
        return False
    if not same_values(lesson, layer, style.classAttribute(), check["expression"]):
        return False
    return ranges_fit(layer, style)


def categorized(iface, lesson, check):
    if not renderer(iface, lesson, dict(check, kind="categorizedSymbol")):
        return False
    style = find_layer(lesson, check["layer"]).renderer()
    field = style.classAttribute().strip().strip('"')
    return field in lesson.all_words(check["field"]) and len(style.categories()) >= check["classes"]


def labels(iface, lesson, check):
    layer = find_layer(lesson, check["layer"])
    if layer is None or not layer.labelsEnabled() or layer.labeling() is None:
        return False
    return layer.labeling().settings().fieldName.strip().strip('"') in lesson.all_words(check["field"])


def project_crs(iface, lesson, check):
    return QgsProject.instance().crs().authid() == check["code"]


def identified_value(iface, lesson, check):
    for tree in iface.mainWindow().findChildren(QTreeWidget, IDENTIFY_TREE):
        it = QTreeWidgetItemIterator(tree)
        while it.value():
            try:
                if check["min"] <= float(it.value().text(1)) <= check["max"]:
                    return True
            except ValueError:
                pass
            it += 1
    return False


def terrain_made(iface, lesson, check):
    return tool_window() is None and terrain.find(lesson, check["kind"], check["layer"]) is not None


def plugin_own(package):
    dialog = getattr(utils.plugins.get(package), "dialog", None)
    return dialog if dialog is not None and dialog.isVisible() else None


def plugin_dialog(iface, lesson, check):
    return plugin_own(check["package"]) is not None


def plugin_input(iface, lesson, check):
    dialog = plugin_own(check["package"])
    return dialog is not None and all(
        layer is not None and layer == find_layer(lesson, check[key])
        for key, layer in (("raster", dialog.dem_layer()), ("polygons", dialog.poly_layer())))


def fold(text):
    plain = unicodedata.normalize("NFKD", str(text or "").replace("ı", "i").replace("İ", "I"))
    return "".join(c for c in plain if not unicodedata.combining(c)).lower()


def holds(text, wanted):
    return all(any(fold(x) in fold(text) for x in part.split("|")) for part in wanted)


def widget_is(widget, wanted):
    if widget is None:
        return False
    if isinstance(widget, QComboBox):
        return widget.currentData() == wanted
    if isinstance(widget, QLineEdit):
        return holds(widget.text(), wanted)
    if hasattr(widget, "filePath"):
        return os.path.isdir(widget.filePath().strip()) == wanted
    if hasattr(widget, "isChecked"):
        return widget.isChecked() == wanted
    return widget.value() == wanted


def plugin_set(iface, lesson, check):
    dialog = plugin_own(check["package"])
    return dialog is not None and all(
        widget_is(getattr(dialog, name, None), wanted) for name, wanted in check["values"].items())


def typed(iface, check):
    if check["type"] == "layout":
        return pages.written(iface)
    if check["type"] == "plugin_set":
        dialog = plugin_own(check["package"])
        fields = [getattr(dialog, name, None) for name in check["values"]]
        return "|".join(x.text() for x in fields if isinstance(x, QLineEdit))
    if check["type"] == "plugins_search":
        window = plugin_window()
        box = window.findChild(QLineEdit, "leFilter") if window is not None else None
        return box.text() if box is not None else ""
    return ""


def plugin_area(iface, lesson, check):
    dialog = plugin_own(check["package"])
    names = [name for _, name in dialog.areas()] if dialog is not None else []
    return len(names) == 1 and names[0] in lesson.all_words(check["word"])


def layout_named(iface, lesson, check):
    names = [x.name().lower() for x in QgsProject.instance().layoutManager().printLayouts()]
    return any(word.lower() in name for word in lesson.all_words(check["word"]) for name in names)


def layout_open(iface, lesson, check):
    return pages.designer(iface) is not None


def layout(iface, lesson, check):
    return pages.has(iface, lesson, check, QgsProject.instance().homePath())


def country_view(iface, lesson, check):
    extent = map_extent(iface)
    return extent is not None and extent.contains(QgsRectangle(*check["box"])) and extent.width() <= check["max_width"]


def layers_shown(iface, lesson, check):
    return all(
        layer_visible(iface, lesson, {"layer": key, "visible": state})
        for state, keys in ((True, check["shown"]), (False, check["hidden"])) for key in keys)


def raster_where(iface, lesson, check):
    return terrain.has_where(lesson, check)


def full_view(iface, lesson, check):
    canvas = iface.mapCanvas()
    seen, full = canvas.extent(), canvas.projectExtent()
    if full.isEmpty() or seen.isEmpty():
        return False
    inner = QgsRectangle(full)
    inner.scale(0.98)
    return seen.contains(inner) and (seen.width() <= full.width() * 1.6 or seen.height() <= full.height() * 1.6)


def value_of(layer, text):
    expression = QgsExpression(text)
    if expression.hasParserError():
        return None
    context = QgsExpressionContext(QgsExpressionContextUtils.globalProjectLayerScopes(layer))
    feature = next(layer.getFeatures(QgsFeatureRequest().setLimit(1)), None)
    if feature is not None:
        context.setFeature(feature)
    try:
        return float(expression.evaluate(context))
    except (TypeError, ValueError):
        return None


def expression_value(iface, lesson, check):
    layer, found = find_layer(lesson, check["layer"]), find_window(check["window"])
    if layer is None or found is None:
        return False
    written = [w.text() for w in found.findChildren(QWidget) if w.inherits("QgsCodeEditor") and w.isVisible()]
    lang = data_language(lesson, layer)
    wanted = value_of(layer, to_plain(check["expression"], lambda kind, value: lesson.word(value, lang)))
    value = value_of(layer, written[0]) if written and written[0].strip() else None
    return None not in (value, wanted) and abs(value - wanted) <= 1e-6 * max(1.0, abs(wanted))


def window(iface, lesson, check):
    return (find_window(check["name"]) is not None) == check["visible"]


def any_table():
    tops = QApplication.topLevelWidgets()
    return any(v.isVisible() for top in tops for v in top.findChildren(QTableView, "mTableView"))


def table_view(lesson, key):
    found = table_place(lesson, key)
    return found[0] if found is not None else None


def table_place(lesson, key):
    layer = find_layer(lesson, key)
    if layer is None:
        return None
    for top in QApplication.topLevelWidgets():
        for view in top.findChildren(QTableView, "mTableView"):
            holder = view.parentWidget()
            while holder is not None and not holder.windowTitle().strip().startswith(layer.name()):
                holder = holder.parentWidget()
            if holder is not None and view.isVisible():
                return view, holder
    return None


def table_column(lesson, view, key):
    words = lesson.all_words(key)
    model = view.model()
    for column in range(model.columnCount()):
        if str(model.headerData(column, Qt.Orientation.Horizontal) or "") in words:
            return column
    return -1


def table_open(iface, lesson, check):
    return table_view(lesson, check["layer"]) is not None


def table_sorted(iface, lesson, check):
    view = table_view(lesson, check.get("layer", "countries"))
    if view is None:
        return False
    header = view.horizontalHeader()
    order = Qt.SortOrder.DescendingOrder if check["descending"] else Qt.SortOrder.AscendingOrder
    column = table_column(lesson, view, check["field"])
    return column >= 0 and header.sortIndicatorSection() == column and header.sortIndicatorOrder() == order


def data_language(lesson, layer):
    source = os.path.splitext(os.path.basename(layer.source().split("|")[0]))[0].lower()
    for key in lesson.files:
        for lang in LANGUAGES:
            if lesson.words[key][lang].lower() == source:
                return lang
    return "en"


def expected_ids(lesson, layer, expression):
    lang = data_language(lesson, layer)
    text = to_plain(expression, lambda kind, value: lesson.word(value, lang))
    request = QgsFeatureRequest(QgsExpression(text)).setFlags(QgsFeatureRequest.Flag.NoGeometry)
    return {f.id() for f in layer.getFeatures(request)}


def selection_is(iface, lesson, check):
    layer = find_layer(lesson, check["layer"])
    if layer is None or not layer.selectedFeatureCount():
        return False
    return set(layer.selectedFeatureIds()) == expected_ids(lesson, layer, check["expression"])


def selection_empty(iface, lesson, check):
    layer = find_layer(lesson, check["layer"])
    return layer is not None and layer.selectedFeatureCount() == 0


def zoomed_to_selection(iface, lesson, check):
    layer, extent = find_layer(lesson, check["layer"]), map_extent(iface)
    if layer is None or extent is None or not layer.selectedFeatureCount():
        return False
    box = layer.boundingBoxOfSelected()
    return extent.contains(box) and (extent.width() <= box.width() * 3 or extent.height() <= box.height() * 3)


def filtered(iface, lesson, check):
    layer = find_layer(lesson, check["layer"])
    return layer is not None and bool(layer.subsetString()) and layer.featureCount() == check["count"]


def unfiltered(iface, lesson, check):
    layer = find_layer(lesson, check["layer"])
    return layer is not None and not layer.subsetString()


def plugins_open(iface, lesson, check):
    return (plugin_window() is not None) == check["visible"]


def plugins_search(iface, lesson, check):
    window = plugin_window()
    box = window.findChild(QLineEdit, "leFilter") if window is not None else None
    return box is not None and check["text"].lower() in box.text().lower()


def plugin_selected(iface, lesson, check):
    window = plugin_window()
    view = window.findChild(QListView, "vwPlugins") if window is not None else None
    if view is None or view.selectionModel() is None:
        return False
    return any(str(i.data() or "").lower() == check["text"].lower() for i in view.selectionModel().selectedIndexes())


def installed(package):
    folder = os.path.join(QgsApplication.qgisSettingsDirPath(), "python", "plugins", package)
    return package in utils.available_plugins and os.path.exists(os.path.join(folder, "metadata.txt"))


def plugin_installed(iface, lesson, check):
    return installed(check["package"])


def setting(iface, lesson, check):
    return QgsSettings().value(check["key"], "") in check["values"]


FUNCTIONS = {
    "dock": dock,
    "plugins_open": plugins_open,
    "plugins_search": plugins_search,
    "plugin_selected": plugin_selected,
    "plugin_installed": plugin_installed,
    "setting": setting,
    "window": window,
    "table_open": table_open,
    "table_sorted": table_sorted,
    "selection_is": selection_is,
    "selection_empty": selection_empty,
    "zoomed_to_selection": zoomed_to_selection,
    "filtered": filtered,
    "unfiltered": unfiltered,
    "renderer": renderer,
    "graduated": graduated,
    "categorized": categorized,
    "labels": labels,
    "project_crs": project_crs,
    "full_view": full_view,
    "identified_value": identified_value,
    "terrain": terrain_made,
    "layout_open": layout_open,
    "layout_named": layout_named,
    "plugin_dialog": plugin_dialog,
    "plugin_input": plugin_input,
    "plugin_set": plugin_set,
    "plugin_area": plugin_area,
    "layout": layout,
    "country_view": country_view,
    "layers_shown": layers_shown,
    "raster_where": raster_where,
    "expression_value": expression_value,
    "layer_added": layer_added,
    "layer_visible": layer_visible,
    "active_layer": active_layer,
    "zoomed_to": zoomed_to,
    "zoomed_out": zoomed_out,
    "identified": identified,
    "project_saved": project_saved,
}


def passed(iface, lesson, check):
    function = FUNCTIONS.get(check["type"])
    return bool(function and function(iface, lesson, check))
