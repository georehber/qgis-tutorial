import filecmp
import os
import shutil

from qgis.core import (
    QgsColorRampShader,
    QgsCoordinateTransform,
    QgsFeatureRequest,
    QgsFillSymbol,
    QgsPalLayerSettings,
    QgsProject,
    QgsRasterLayer,
    QgsRasterShader,
    QgsSingleBandPseudoColorRenderer,
    QgsSingleSymbolRenderer,
    QgsTextBufferSettings,
    QgsTextFormat,
    QgsVectorLayer,
    QgsVectorLayerSimpleLabeling,
)
from qgis.PyQt.QtCore import QStandardPaths
from qgis.PyQt.QtGui import QColor

from .core.lesson import pick, to_plain

DATA_DIR = os.path.join(os.path.dirname(__file__), "data")
FOLDER = "GeoRehber Tutorial"


def root():
    base = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DocumentsLocation)
    return os.path.join(base or os.path.expanduser("~"), FOLDER)


def folder(lesson, language):
    return os.path.join(root(), language, f"{lesson.order:02d}-{lesson.id}")


def project_path(lesson, language):
    return os.path.join(folder(lesson, language), f"{lesson.id}.qgz")


def data_file(lesson, key, language):
    name = lesson.word(key, language)
    vector = os.path.join(DATA_DIR, language, name + ".geojson")
    return (vector, name + ".geojson") if os.path.exists(vector) else (
        os.path.join(DATA_DIR, "shared", key + ".tif"), name + ".tif")


def copy_files(lesson, language):
    target = folder(lesson, language)
    os.makedirs(target, exist_ok=True)
    for key in lesson.files:
        source, name = data_file(lesson, key, language)
        out = os.path.join(target, name)
        if not os.path.exists(out) or not filecmp.cmp(source, out, shallow=False):
            shutil.copyfile(source, out)
    return target


def is_open(lesson, language):
    current = QgsProject.instance().fileName()
    if not current:
        return False
    a, b = (os.path.normcase(os.path.realpath(p)) for p in (current, project_path(lesson, language)))
    return a == b


def start(iface, lesson, language):
    if not iface.newProject(True):
        return False
    copy_files(lesson, language)
    path = project_path(lesson, language)
    prepare(lesson, language)
    if not QgsProject.instance().write(path):
        raise OSError(QgsProject.instance().error() or path)
    if not iface.addProject(path):
        return False
    show(iface, lesson, language)
    return True


def prepare(lesson, language):
    for item in lesson.setup:
        name = lesson.word(item["layer"], language)
        path = os.path.join(folder(lesson, language), data_file(lesson, item["layer"], language)[1])
        name = pick(item.get("name"), language) or name
        layer = QgsRasterLayer(path, name) if item.get("raster") else QgsVectorLayer(path, name, "ogr")
        if not layer.isValid():
            raise OSError(name)
        if item.get("filter"):
            layer.setSubsetString(to_plain(item["filter"], lambda kind, value: lesson.word(value, language)))
        dress(layer, item, lesson, language)
        QgsProject.instance().addMapLayer(layer)
        if item.get("hidden"):
            QgsProject.instance().layerTreeRoot().findLayer(layer.id()).setItemVisibilityChecked(False)
        if item.get("raster") and item.get("active"):
            QgsProject.instance().setCrs(layer.crs())


def dress(layer, item, lesson, language):
    if item.get("classes"):
        ramp = QgsColorRampShader(0, item["classes"][-1][0], None, QgsColorRampShader.Type.Discrete)
        ramp.setColorRampItemList([
            QgsColorRampShader.ColorRampItem(top, QColor(color), text) for top, color, text in item["classes"]])
        shader = QgsRasterShader()
        shader.setRasterShaderFunction(ramp)
        layer.setRenderer(QgsSingleBandPseudoColorRenderer(layer.dataProvider(), 1, shader))
    if item.get("color"):
        layer.renderer().symbol().setColor(QColor(item["color"]))
    if item.get("line"):
        layer.setRenderer(QgsSingleSymbolRenderer(QgsFillSymbol.createSimple(
            {"style": "no", "outline_color": item["line"], "outline_width": "0.6"})))
    if item.get("label"):
        settings, look, halo = QgsPalLayerSettings(), QgsTextFormat(), QgsTextBufferSettings()
        look.setSize(item.get("size", 8))
        look.setColor(QColor("#1F2937"))
        halo.setEnabled(True)
        halo.setSize(0.8)
        look.setBuffer(halo)
        settings.fieldName = lesson.word(item["label"], language)
        if item.get("only"):
            field, wanted = settings.fieldName, lesson.word(item["only"], language)
            settings.fieldName = f"if(\"{field}\" = '{wanted}', \"{field}\", '')"
            settings.isExpression = True
        settings.setFormat(look)
        layer.setLabeling(QgsVectorLayerSimpleLabeling(settings))
        layer.setLabelsEnabled(True)


def show(iface, lesson, language):
    if not lesson.setup:
        return
    iface.mapCanvas().zoomToFullExtent()
    for item in lesson.setup:
        name = pick(item.get("name"), language) or lesson.word(item["layer"], language)
        found = QgsProject.instance().mapLayersByName(name)[0]
        if item.get("active"):
            iface.setActiveLayer(found)
        if item.get("zoom"):
            text = to_plain(item["zoom"], lambda kind, value: lesson.word(value, language))
            box = next(found.getFeatures(QgsFeatureRequest().setFilterExpression(text))).geometry().boundingBox()
            box = QgsCoordinateTransform(
                found.crs(), QgsProject.instance().crs(), QgsProject.instance()).transformBoundingBox(box)
            box.scale(1.15)
            iface.mapCanvas().setExtent(box)
            iface.mapCanvas().refresh()
    QgsProject.instance().setDirty(False)


def resume(iface, lesson, language):
    path = project_path(lesson, language)
    if not os.path.exists(path):
        return start(iface, lesson, language)
    if is_open(lesson, language):
        return True
    copy_files(lesson, language)
    if QgsProject.instance().isDirty() and not iface.newProject(True):
        return False
    return bool(iface.addProject(path))
