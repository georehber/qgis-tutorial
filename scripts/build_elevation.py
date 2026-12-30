import json
import os
import sys

from osgeo import gdal, ogr

gdal.UseExceptions()
ogr.UseExceptions()
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "georehber_tutorial", "data")
RASTERS = {
    "elevation": ((580000, 4231000, 610000, 4253000), 60),
    "region": ((517000, 4192000, 661000, 4266000), 50),
}
PROVINCE = "İzmir"
LAYERS = (("en", "districts", "name", "province"), ("tr", "ilceler", "ad", "il"))


def raster(source, name):
    bounds, cell = RASTERS[name]
    os.makedirs(os.path.join(DATA, "shared"), exist_ok=True)
    gdal.Warp(
        os.path.join(DATA, "shared", name + ".tif"), source, dstSRS="EPSG:32635", outputBounds=bounds, xRes=cell,
        yRes=cell, resampleAlg="average", outputType=gdal.GDT_Int16, dstNodata=-32768, multithread=True,
        creationOptions=["COMPRESS=DEFLATE", "PREDICTOR=2", "ZLEVEL=9", "TILED=YES"])


def ring(arcs, numbers):
    points = []
    for number in numbers:
        part = arcs[number] if number >= 0 else arcs[~number][::-1]
        points += part[1:] if points else part
    return points


def whole(parts):
    shape = ogr.CreateGeometryFromJson(json.dumps({"type": "MultiPolygon", "coordinates": parts}))
    if not shape.IsValid():
        shape = ogr.ForceToMultiPolygon(shape.MakeValid())
    return json.loads(shape.ExportToJson(["COORDINATE_PRECISION=5"]))


def districts(folder):
    with open(os.path.join(folder, "boundaries.json"), encoding="utf-8") as f:
        shapes = json.load(f)
    with open(os.path.join(folder, "population.json"), encoding="utf-8") as f:
        provinces = json.load(f)
    grid, arcs = shapes["grid"], []
    for steps in shapes["arcs"]:
        x = y = 0
        arc = []
        for dx, dy in zip(steps[::2], steps[1::2]):
            x, y = x + dx, y + dy
            arc.append([x / grid, y / grid])
        arcs.append(arc)
    names = {str(d["code"]): name for name, d in provinces["provinces"][PROVINCE]["districts"].items()}
    found = sorted((name, [[ring(arcs, r) for r in part] for part in shapes["districts"][code]])
                   for code, name in names.items())
    for lang, layer, title, province in LAYERS:
        features = [{
            "type": "Feature", "properties": {title: name, province: PROVINCE},
            "geometry": whole(parts)} for name, parts in found]
        with open(os.path.join(DATA, lang, layer + ".geojson"), "w", encoding="utf-8", newline="\n") as f:
            json.dump({"type": "FeatureCollection", "name": layer, "features": features}, f, ensure_ascii=False)
            f.write("\n")


def main(source, folder):
    for name in RASTERS:
        raster(source, name)
    districts(folder)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
