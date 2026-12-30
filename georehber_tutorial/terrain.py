import os
import struct

from osgeo import gdal
from qgis.core import Qgis, QgsApplication, QgsPointXY, QgsProject, QgsRasterBandStats, QgsRasterLayer
from qgis.PyQt.QtCore import QCoreApplication

SAMPLES = 24
NAMES = {"hillshade": "Hillshade", "slope": "Slope", "aspect": "Aspect"}
_made = {}


def usual_name(kind):
    algorithm = QgsApplication.processingRegistry().algorithmById("gdal:" + kind)
    return algorithm.displayName() if algorithm is not None else QCoreApplication.translate(kind, NAMES[kind])


def _rasters():
    return [x for x in QgsProject.instance().mapLayers().values() if isinstance(x, QgsRasterLayer) and x.isValid()]


def ground(lesson, key):
    names = {w.lower() for w in lesson.all_words(key)}
    for layer in _rasters():
        if os.path.splitext(os.path.basename(layer.source()))[0].lower() in names:
            return layer
    return None


def expected(layer, kind):
    key = (layer.source(), kind)
    if key not in _made:
        _made[key] = gdal.DEMProcessing("", layer.source(), kind, format="MEM")
    return _made[key]


def points(layer):
    box = layer.extent()
    for row in range(1, SAMPLES):
        for column in range(1, SAMPLES):
            yield QgsPointXY(
                box.xMinimum() + box.width() * column / SAMPLES + 1, box.yMaximum() - box.height() * row / SAMPLES - 1)


def read(dataset, point):
    left, width, _, top, _, height = dataset.GetGeoTransform()
    column, row = int((point.x() - left) / width), int((point.y() - top) / height)
    raw = dataset.GetRasterBand(1).ReadRaster(column, row, 1, 1, buf_type=gdal.GDT_Float32)
    value = struct.unpack("f", raw)[0]
    return None if value <= -9998 else value


def _largest(layer):
    return layer.dataProvider().bandStatistics(1, QgsRasterBandStats.Stats.Max).maximumValue


def _same(layer, dataset, base):
    close = total = 0
    for point in points(base):
        want = read(dataset, point)
        value, valid = layer.dataProvider().sample(point, 1)
        if want is None or not valid:
            continue
        total += 1
        close += abs(value - want) < 0.5
    return total > 50 and close >= total * 0.95


def find(lesson, kind, key="elevation"):
    base = ground(lesson, key)
    if base is None:
        return None
    for layer in _rasters():
        if layer is base or layer.source() == base.source() or layer.providerType() != "gdal":
            continue
        if kind == "hillshade":
            if layer.dataProvider().dataType(1) == Qgis.DataType.Byte and _largest(layer) > 180:
                return layer
        elif layer.dataProvider().dataType(1) == Qgis.DataType.Float32 and _same(layer, expected(base, kind), base):
            return layer
    return None


def _wanted(base, check, point):
    if "above" in check:
        value, valid = base.dataProvider().sample(point, 1)
        if not valid or value <= check["above"]:
            return False
    if "steeper" in check:
        value = read(expected(base, "slope"), point)
        if value is None or value <= check["steeper"]:
            return False
    if check.get("facing") == "north":
        value = read(expected(base, "aspect"), point)
        if value is None or 45 <= value <= 315:
            return False
    return True


def has_where(lesson, check):
    base = ground(lesson, check["layer"])
    if base is None:
        return False
    places = list(points(base))
    wanted = [_wanted(base, check, p) for p in places]
    for layer in _rasters():
        if layer is base or _largest(layer) > 1:
            continue
        found = []
        for place in places:
            value, valid = layer.dataProvider().sample(place, 1)
            found.append(bool(valid and value))
        if sum(a != b for a, b in zip(found, wanted)) <= len(places) * 0.01:
            return True
    return False
