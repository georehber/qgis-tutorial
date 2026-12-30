import os
import shutil
import subprocess
import sys
import tempfile
import traceback

ROOT = os.environ.get("TUTORIAL_ROOT") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FOUND_TYPES = {"action", "menu", "layer", "map", "tree", "area", "dock_close"}


def launch():
    work = tempfile.mkdtemp(prefix="tutorial", dir=os.path.expanduser("~"))
    report = os.path.join(work, "report.txt")
    env = dict(os.environ, TUTORIAL_ROOT=ROOT, TUTORIAL_WORK=work, TUTORIAL_REPORT=report)
    env.setdefault("QT_QPA_PLATFORM", "offscreen")
    try:
        subprocess.run(
            [os.environ.get("QGIS_BIN", "qgis"), "--profiles-path", os.path.join(work, "profiles"), "--nologo",
             "--noversioncheck", "--code", os.path.abspath(__file__)], env=env, timeout=400)
    except subprocess.TimeoutExpired:
        print("TIMEOUT")
    text = ""
    if os.path.exists(report):
        with open(report, encoding="utf-8") as f:
            text = f.read()
    print(text)
    shutil.rmtree(work, ignore_errors=True)
    sys.exit(0 if text.rstrip().endswith("ALL PASSED") else 1)


def inside():
    from qgis.core import Qgis, QgsApplication, QgsLayoutItemMap, QgsPrintLayout, QgsProject
    from qgis.PyQt.QtCore import QEventLoop, QTimer
    from qgis.utils import iface

    sys.path.insert(0, ROOT)
    work = os.environ["TUTORIAL_WORK"]
    failures = []
    report = open(os.environ["TUTORIAL_REPORT"], "w", encoding="utf-8")

    def say(text):
        report.write(text + "\n")
        report.flush()

    def check(cond, label):
        if not cond:
            failures.append(label)
        say(("OK   " if cond else "FAIL ") + label)

    def wait(ms):
        loop = QEventLoop()
        QTimer.singleShot(ms, loop.quit)
        loop.exec()

    def broken(kind, value, trace):
        check(False, "exception " + "".join(traceback.format_exception(kind, value, trace)))

    def logged(message, tag, level):
        if "georehber_tutorial" in message or ("utorial" in tag and "Traceback" in message):
            check(False, "log " + message)

    def walk(plugin, lesson, language, targets, pages, practice):
        plugin.begin(lesson.id, True)
        wait(300)
        check(plugin.lesson is lesson, f"{language} {lesson.order} opened")
        for layer in QgsProject.instance().mapLayers().values():
            check(layer.isValid(), f"{language} {lesson.order} layer {layer.name()}")
        if any(step.get("window") == "layout" for step in lesson.steps):
            page = QgsPrintLayout(QgsProject.instance())
            page.initializeDefaults()
            page.setName("Test")
            item = QgsLayoutItemMap(page)
            page.addLayoutItem(item)
            QgsProject.instance().layoutManager().addLayout(page)
            iface.openLayoutDesigner(page)
            wait(500)
            check(pages.window(iface) is not None, f"{language} {lesson.order} page window")
        missing = []
        for number, step in enumerate(lesson.steps):
            plugin.enter(number, False)
            plugin.done = False
            plugin.tick()
            wait(30)
            for target in step.get("targets", []):
                place = targets._resolve(iface, lesson, language, target)
                if place is None and target["type"] in FOUND_TYPES:
                    missing.append(f"{number + 1}:{target['type']}:{target.get('name') or target.get('action') or ''}")
        say(f"     {language} {lesson.order} not on screen: {' '.join(missing) or '-'}")
        plugin.leave()
        for designer in iface.openLayoutDesigners():
            designer.close()
        QgsProject.instance().setDirty(False)
        wait(100)

    def work_through():
        from georehber_tutorial import classFactory, common, pages, practice, targets
        practice.root = lambda: os.path.join(work, "files")
        plugin = classFactory(iface)
        plugin.initGui()
        plugin.open_panel()
        plugin.panel.show()
        names = {t["name"] for x in plugin.lessons for s in x.steps for t in s.get("targets", [])
                 if t["type"] == "action"}
        for name in sorted(names):
            check(targets.find_action(iface, name) is not None, f"action {name}")
        check(len(plugin.lessons) == 7, "seven lessons")
        for language in ("en", "tr"):
            common.set_ui_language(language)
            plugin.panel.retranslate()
            for lesson in plugin.lessons:
                walk(plugin, lesson, language, targets, pages, practice)
        plugin.unload()
        check(plugin.panel is None, "unloaded")

    def run():
        sys.excepthook = broken
        say(f"QGIS {Qgis.QGIS_VERSION}")
        try:
            work_through()
        except Exception:
            check(False, traceback.format_exc())
        say(f"{len(failures)} FAILED" if failures else "ALL PASSED")
        report.close()
        os._exit(0)

    QgsApplication.messageLog().messageReceived.connect(logged)
    QTimer.singleShot(3000, run)


if os.environ.get("TUTORIAL_WORK"):
    inside()
else:
    launch()
