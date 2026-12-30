import json
import os
import sys

from osgeo import gdal, ogr, osr

gdal.UseExceptions()
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "georehber_tutorial", "data")
CONTINENTS_TR = {
    "Africa": "Afrika", "Antarctica": "Antarktika", "Asia": "Asya", "Europe": "Avrupa",
    "North America": "Kuzey Amerika", "Oceania": "Okyanusya", "South America": "Güney Amerika",
    "Seven seas (open ocean)": "Açık okyanus",
}
NAMES = {
    "en": {"countries": "countries", "cities": "cities", "name": "name", "continent": "continent",
           "country": "country", "population": "population", "area": "area_km2"},
    "tr": {"countries": "ulkeler", "cities": "sehirler", "name": "ad", "continent": "kita",
           "country": "ulke", "population": "nufus", "area": "alan_km2"},
}


def read(folder, name):
    with open(os.path.join(folder, name + ".geojson"), encoding="utf-8") as f:
        return json.load(f)["features"]


def write(path, layer, kind, fields, rows, digits=4):
    if os.path.exists(path):
        os.remove(path)
    ds = ogr.GetDriverByName("GeoJSON").CreateDataSource(path)
    lyr = ds.CreateLayer(layer, None, kind, [f"COORDINATE_PRECISION={digits}"])
    for name, ftype in fields:
        lyr.CreateField(ogr.FieldDefn(name, ftype))
    for geometry, values in rows:
        feature = ogr.Feature(lyr.GetLayerDefn())
        for (name, _), value in zip(fields, values):
            feature.SetField(name, value)
        g = ogr.CreateGeometryFromJson(json.dumps(geometry))
        feature.SetGeometry(ogr.ForceToMultiPolygon(g) if kind == ogr.wkbMultiPolygon else g)
        lyr.CreateFeature(feature)
    ds = None


def area_km2(geometry):
    wgs84 = osr.SpatialReference()
    wgs84.ImportFromEPSG(4326)
    wgs84.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
    shape = ogr.CreateGeometryFromJson(json.dumps(geometry))
    shape.AssignSpatialReference(wgs84)
    return round(shape.GeodesicArea() / 1e6)


def move_crimea(countries):
    point = ogr.CreateGeometryFromWkt("POINT(34.3 45.2)")
    by_code = {f["properties"]["ADM0_A3"]: f for f in countries}
    russia, ukraine = by_code["RUS"]["geometry"], by_code["UKR"]
    parts = [
        ogr.CreateGeometryFromJson(json.dumps({"type": "Polygon", "coordinates": c})) for c in russia["coordinates"]]
    index = next(i for i, g in enumerate(parts) if g.Contains(point))
    if parts[index].GetArea() > 10:
        raise SystemExit("Crimea is not a separate part")
    russia["coordinates"].pop(index)
    joined = ogr.CreateGeometryFromJson(json.dumps(ukraine["geometry"])).Union(parts[index])
    ukraine["geometry"] = json.loads(joined.ExportToJson())


def main(folder):
    countries = read(folder, "ne_110m_admin_0_countries")
    detailed = {f["properties"]["ADM0_A3"]: f["geometry"] for f in read(folder, "ne_50m_admin_0_countries")}
    for f in countries:
        f["geometry"] = detailed[f["properties"]["ADM0_A3"]]
    move_crimea(countries)
    cities = read(folder, "ne_110m_populated_places")
    for lang, n in NAMES.items():
        key = "NAME_" + lang.upper()
        by_code = {f["properties"]["ADM0_A3"]: f["properties"][key] for f in countries}
        out = os.path.join(OUT, lang)
        os.makedirs(out, exist_ok=True)
        rows = []
        for f in countries:
            p = f["properties"]
            continent = CONTINENTS_TR[p["CONTINENT"]] if lang == "tr" else p["CONTINENT"]
            rows.append((f["geometry"], (p[key], continent, int(p["POP_EST"]), area_km2(f["geometry"]))))
        rows.sort(key=lambda r: r[1][0])
        write(os.path.join(out, n["countries"] + ".geojson"), n["countries"], ogr.wkbMultiPolygon,
              [(n["name"], ogr.OFTString), (n["continent"], ogr.OFTString), (n["population"], ogr.OFTInteger64),
               (n["area"], ogr.OFTInteger64)], rows, 3)
        rows = []
        for f in cities:
            p = f["properties"]
            country = by_code.get(p["ADM0_A3"]) or p["ADM0NAME"]
            rows.append((f["geometry"], (p[key] or p["NAME"], country, int(p["POP_MAX"]))))
        rows.sort(key=lambda r: r[1][0])
        write(os.path.join(out, n["cities"] + ".geojson"), n["cities"], ogr.wkbPoint,
              [(n["name"], ogr.OFTString), (n["country"], ogr.OFTString), (n["population"], ogr.OFTInteger64)], rows)


if __name__ == "__main__":
    main(sys.argv[1])
