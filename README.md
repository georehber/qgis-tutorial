# GeoRehber Tutorial

Hands-on QGIS lessons inside QGIS. The panel says what to do, a frame shows where, and each step is checked.

![A step of the second lesson](docs/lesson_en.png)

## Lessons

1. The QGIS window, plugins and a first map
2. Attribute table, selection, expressions and filters
3. Colouring by population, class methods and labels
4. Coordinate systems and true area
5. Hillshade, slope, aspect and the raster calculator
6. A location map and page layout by hand
7. The same map with the GeoRehber Location Map plugin

The map made in the last lesson:

![Location map of Ödemiş](docs/map.png)

## Features

- Each lesson opens in its own project with data that comes with the plugin.
- "Show me" points to the button, row or box to use, also in lists and other windows.
- Expressions are built from lists, and each part is explained.
- Questions explain why an answer is right or wrong.
- Progress is remembered.
- The panel and the lessons are in English and Turkish. Button names are shown in the language of QGIS.

## Installation

Plugins > Manage and Install Plugins, then search for "GeoRehber Tutorial". Or download the ZIP from [Releases](https://github.com/georehber/qgis-tutorial/releases) and use Install from ZIP.

QGIS 3.34 or later, QGIS 4.x. No extra Python packages. An internet connection is only used in the steps that install another plugin, and those can be skipped.

## Development

```
pytest tests
python tests/qgis_integration.py
python scripts/build_zip.py
```

`QGIS_BIN` sets the QGIS program used by the integration test.

## Data and licence

- Natural Earth, public domain. Crimea is shown as part of Ukraine.
- District boundaries: © OpenStreetMap contributors, via geoBoundaries, simplified, ODbL 1.0.
- Elevation: Copernicus DEM GLO-30, resampled and clipped. Produced using Copernicus WorldDEM-30 © DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH 2014-2018 provided under COPERNICUS by the European Union and ESA; all rights reserved.

Code: GPL-2.0-or-later, see [LICENSE](LICENSE).

## Türkçe

QGIS içinde uygulamalı QGIS dersleri. Panel ne yapılacağını söyler, çerçeve yerini gösterir, her adım denetlenir. Yedi ders: ilk harita, öznitelik tablosu ve ifadeler, nüfusa göre renklendirme, koordinat sistemi ve alan, arazi analizi, elle lokasyon haritası, aynı haritanın eklentiyle yapılması.

![İkinci dersten bir adım](docs/lesson_tr.png)

Kurulum: Eklentiler > Eklentileri Yönet ve Kur, "GeoRehber Tutorial" araması. Kullanım: GeoRehber > Tutorial.
