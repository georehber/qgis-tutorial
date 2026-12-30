import html
import os
import traceback

from qgis.core import Qgis, QgsApplication, QgsSettings
from qgis.PyQt.QtCore import QCoreApplication, QElapsedTimer, QPoint, QRect, Qt, QTimer
from qgis.PyQt.QtWidgets import QAction, QApplication, QDialog

from . import checks, common, pages, practice, targets, terrain
from .common import tr, ui_language
from .core.lesson import load_all, pick, to_html, to_plain
from .core.progress import Progress
from .overlay import Highlighter
from .panel import TutorialPanel

LESSON_DIR = os.path.join(os.path.dirname(__file__), "lessons")
KEY_PROGRESS = "georehber/tutorial/progress"
POLL_MS = 300
NEXT_MS = 1100
HINT_TICKS = 50
ROOM = 400
READY_MS, SETTLE_MS, PEEK_MS = 4000, 1800, 6000
GAP = 8
PLACED = "georehberTutorialPlaced"
STYLE_WIDTH, PANEL_WIDTH = 390, 300
GUEST_WIDTH, GUEST_HEIGHT = 1280, 760


class TutorialPlugin:
    def __init__(self, iface):
        self.iface = iface
        self.action = None
        self.panel = None
        self.timer = None
        self.advance_timer = None
        self.light = None
        self.lessons = []
        self.progress = Progress()
        self.lesson = None
        self.language = "en"
        self.number = 0
        self.done = False
        self.finished = False
        self.misplaced = False
        self.answer = None
        self.ticks = 0
        self.beside = ()
        self.settled = QElapsedTimer()
        self.typed = None
        self.brought = False
        self.scrolled = None
        self.target = None
        self.guest = None
        self.closed = False
        self.clock = QElapsedTimer()

    def initGui(self):
        self.lessons = load_all(LESSON_DIR)
        self.progress = Progress(str(QgsSettings().value(KEY_PROGRESS, "") or ""))
        self.light = Highlighter()
        self.action = QAction(common.icon(), "Tutorial", self.iface.mainWindow())
        self.action.setObjectName("GeoRehberTutorialAction")
        self.action.setToolTip("GeoRehber Tutorial")
        self.action.triggered.connect(lambda *_: self.open_panel())
        common.add_action(self.iface, self.action)
        self.iface.layoutDesignerWillBeClosed.connect(self._designer_closing)

    def unload(self):
        self.iface.layoutDesignerWillBeClosed.disconnect(self._designer_closing)
        self._go_home()
        if self.panel is not None:
            self.timer.stop()
            self.advance_timer.stop()
            self.iface.removeDockWidget(self.panel)
            self.panel.deleteLater()
            self.panel = None
        if self.light is not None:
            self.light.clear()
        if self.action is not None:
            common.remove_action(self.iface, self.action)
            self.action.deleteLater()
            self.action = None

    def open_panel(self):
        if self.panel is None:
            self._build_panel()
        self.panel.show()
        self.panel.raise_()

    def _build_panel(self):
        window = self.iface.mainWindow()
        self.panel = TutorialPanel(window)
        self.panel.start_requested.connect(lambda i: self._guard(lambda: self.begin(i, True)))
        self.panel.resume_requested.connect(lambda i: self._guard(lambda: self.begin(i, False)))
        self.panel.back_requested.connect(lambda: self.go(self.number - 1))
        self.panel.next_requested.connect(lambda: self.go(self.number + 1))
        self.panel.show_requested.connect(self.show_me)
        self.panel.leave_requested.connect(self.leave)
        self.panel.reopen_requested.connect(lambda: self._guard(self.reopen))
        self.panel.answered.connect(self.give_answer)
        self.panel.language_requested.connect(self.change_language)
        self.panel.visibilityChanged.connect(self._visibility)
        self.iface.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.panel)
        self.timer = QTimer(self.panel)
        self.timer.setInterval(POLL_MS)
        self.timer.timeout.connect(self.tick)
        self.advance_timer = QTimer(self.panel)
        self.advance_timer.setSingleShot(True)
        self.advance_timer.timeout.connect(lambda: self.go(self.number + 1))
        self.panel.show_home(self.lessons, self.progress)

    def _guard(self, work):
        try:
            work()
        except Exception as e:
            common.log(traceback.format_exc(), Qgis.MessageLevel.Critical)
            self.iface.messageBar().pushMessage(
                "GeoRehber Tutorial", tr("Ders açılamadı: {e}").format(e=e), Qgis.MessageLevel.Critical, 10)

    def _save(self):
        QgsSettings().setValue(KEY_PROGRESS, self.progress.dump())

    def _visibility(self, visible):
        if self.lesson is None or self.finished:
            return
        if visible:
            self.timer.start()
        elif not self.panel.isVisible():
            self.timer.stop()
            self.light.hide()

    def begin(self, lesson_id, fresh):
        lesson = next(x for x in self.lessons if x.id == lesson_id)
        language = ui_language() if fresh else self.progress.language(lesson_id) or ui_language()
        opened = practice.start if fresh else practice.resume
        if not opened(self.iface, lesson, language):
            return
        self.lesson, self.language, self.finished = lesson, language, False
        if fresh:
            self.progress.begin(lesson_id, language)
            targets.reveal(self.iface, {"type": "tree", "dock": "Browser"})
            targets.reveal(self.iface, {"type": "layer"})
        self.enter(0 if fresh else self.progress.step(lesson_id, len(lesson.steps)))
        self.timer.start()

    def reopen(self):
        if self.lesson is not None and practice.resume(self.iface, self.lesson, self.language):
            self.enter(self.number)

    def _resolve(self, kind, value):
        if kind == "action":
            return targets.action_text(self.iface, value)
        if kind == "dock":
            return targets.dock_text(self.iface, value)
        if kind == "home":
            return targets.home_text()
        if kind == "path":
            return targets.menu_path(self.iface, value) or value
        if kind == "renderer":
            found = QgsApplication.rendererRegistry().rendererMetadata(value)
            return found.visibleName() if found is not None else value
        if kind == "method":
            found = QgsApplication.classificationMethodRegistry().method(value)
            return found.name() if found is not None else value
        if kind == "tool":
            return pages.tool_text(self.iface, value)
        if kind == "time":
            return self._time(value)
        if kind == "raster":
            found = terrain.find(self.lesson, value)
            return found.name() if found is not None else terrain.usual_name(value)
        if kind == "qgis":
            context, _, text = value.partition("|")
            return QCoreApplication.translate(context, text)
        return self.lesson.word(value, self.language)

    def step(self):
        return self.lesson.steps[self.number]

    def _passed(self):
        check = self.step()["check"]
        if check["type"] == "choice":
            return self.answer == check["answer"]
        if not checks.passed(self.iface, self.lesson, check):
            self.typed = None
            return False
        if not check.get("settle"):
            return True
        text = checks.typed(self.iface, check)
        if text != self.typed:
            self.typed = text
            self.settled.start()
        return self.settled.elapsed() >= SETTLE_MS

    def _covered(self):
        active = QApplication.activeWindow()
        return active is not None and active is not self.panel.window() and isinstance(active, QDialog)

    def _start_ready(self, forward):
        check = self.step()["check"]
        self._complete(forward and check["type"] == "plugins_open")
        if check["type"] == "plugin_installed":
            self.panel.set_state(True, tr("Bu eklenti zaten kurulu, kurulum gerekmiyor."))
        elif not check.get("explain"):
            self.panel.set_state(True, tr("Bu zaten hazır, değiştirmek gerekmiyor."))
        if forward and check["type"] != "plugins_open" and self._covered():
            self.advance_timer.start(READY_MS)

    def enter(self, number, forward=False):
        self.advance_timer.stop()
        self.number, self.answer, self.ticks, self.done = number, None, 0, False
        self.misplaced = False
        self.target = None
        self.typed = None
        self.brought = False
        self.closed = False
        self.light.clear()
        self.progress.move(self.lesson.id, number)
        self._save()
        self._draw()
        if practice.is_open(self.lesson, self.language) and self._passed():
            self._start_ready(forward)
            if self.number != number or self.finished:
                return
            self._point()
            return
        self.tick()

    def _draw(self):
        step, lang = self.step(), ui_language()
        options = step["check"].get("options")
        texts = [to_plain(pick(o, lang), self._resolve) for o in options] if options else None
        self.panel.show_step(
            self.lesson, self.number, self.section(), to_html(pick(step["title"], lang), self._resolve),
            to_html(pick(step["text"], lang), self._resolve), texts)
        self.panel.show_me.setVisible(bool(step.get("targets")))
        if step["check"]["type"] == "read":
            self.panel.set_ready()
        if self.answer is not None and self.panel.options is not None:
            self.panel.options.button(self.answer).setChecked(True)

        QTimer.singleShot(0, self._make_room)

    def _time(self, lesson_id):
        seconds = int(self.progress.seconds(lesson_id))
        if not seconds:
            return tr("ölçülmedi")
        minutes, rest = divmod(seconds, 60)
        return tr("{m} dk {s} sn").format(m=minutes, s=rest) if minutes else tr("{s} sn").format(s=rest)

    def _count_time(self):
        spent = self.clock.restart() / 1000 if self.clock.isValid() else 0
        if not self.clock.isValid():
            self.clock.start()
        active = QApplication.applicationState() == Qt.ApplicationState.ApplicationActive
        if active and self.step().get("timed") and not self.done and 0 < spent < 5:
            self.progress.spend(self.lesson.id, spent)

    def _designer_closing(self, designer):
        if self.guest is not None and designer.window() is self.guest:
            self._go_home()

    def _go_home(self):
        if self.guest is None or self.panel is None:
            return
        window, self.guest = self.guest, None
        self.light.clear()
        window.removeDockWidget(self.panel)
        self.iface.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.panel)
        self.panel.show()
        self.beside = ()

    def _follow_window(self):
        needed = self.step().get("window") == "layout"
        wanted = pages.window(self.iface) if needed else None
        closed = needed and wanted is None
        if closed != self.closed:
            self.closed = closed
            if not self.done or closed:
                text = tr("Sayfa penceresi kapalı. Göster düğmesi yeniden açar.") if closed else ""
                self.panel.set_state(self.done, text)
                if self.step()["check"]["type"] == "read":
                    self.panel.set_ready()
            self.panel.show_me.setVisible(closed or bool(self.step().get("targets")))
        if wanted is self.guest or self.panel.isFloating():
            return
        if self.guest is not None:
            self._go_home()
            if wanted is None:
                window = self.iface.mainWindow()
                window.raise_()
                window.activateWindow()
        if wanted is None:
            return
        self.light.clear()
        self.iface.removeDockWidget(self.panel)
        self.guest = wanted
        screen = wanted.screen().availableGeometry()
        if not wanted.isMaximized() and wanted.width() < min(GUEST_WIDTH, screen.width() - 80):
            wanted.resize(min(GUEST_WIDTH, screen.width() - 80), min(GUEST_HEIGHT, screen.height() - 80))
            wanted.move(screen.center() - wanted.rect().center())
        wanted.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, self.panel)
        self.panel.show()
        wanted.resizeDocks([self.panel], [PANEL_WIDTH], Qt.Orientation.Horizontal)
        wanted.raise_()
        wanted.activateWindow()
        QTimer.singleShot(200, lambda: pages.fit(self.iface))

    def _stand_beside(self):
        if self.guest is not None:
            return
        window = self.iface.mainWindow()
        docks = [targets.find_dock(self.iface, x) for x in targets.BESIDE]
        docks = [d for d in docks if d is not None and d.isVisible() and not d.isFloating()]
        shown = tuple(d.objectName() for d in docks)
        if shown == self.beside:
            return
        self.beside = shown
        if self.panel.isFloating():
            return
        across, area = Qt.Orientation.Horizontal, window.dockWidgetArea(self.panel)
        docks = [d for d in docks if window.dockWidgetArea(d) == area]
        if docks:
            window.removeDockWidget(self.panel)
            window.addDockWidget(area, self.panel, across)
            self.panel.show()
        window.resizeDocks(docks[:1] + [self.panel], [STYLE_WIDTH][:len(docks)] + [PANEL_WIDTH], across)
        QTimer.singleShot(0, self._fit_screen)

    def _fit_screen(self):
        window = self.iface.mainWindow()
        room, frame = window.screen().availableGeometry(), window.frameGeometry()
        if window.isFullScreen() or frame.bottom() <= room.bottom() + 12:
            return
        if window.isMaximized():
            window.showNormal()
            window.resize(room.width() - 40, room.height() - 60)
            window.showMaximized()
            return
        window.resize(window.width(), max(300, window.height() - (frame.bottom() - room.bottom())))

    def _clear_panel(self, window):
        if window.property(PLACED) or not isinstance(window, QDialog) or window.isMaximized():
            return
        window.setProperty(PLACED, True)
        panel = QRect(self.panel.mapToGlobal(QPoint(0, 0)), self.panel.size())
        frame, room = window.frameGeometry(), window.screen().availableGeometry()
        if not frame.intersects(panel):
            return
        left, right = panel.left() - GAP - room.left(), room.right() - panel.right() - GAP
        width = max(left, right)
        if frame.width() > width:
            window.resize(max(window.minimumSizeHint().width(), width - frame.width() + window.width()),
                          window.height())
            frame = window.frameGeometry()
        x = panel.left() - GAP - frame.width() if left >= right else panel.right() + GAP
        window.move(max(room.left(), x), max(room.top(), min(frame.top(), room.bottom() - frame.height())))

    def _away(self, window):
        if window is self.panel.window() or not window.isWindow() or window.parentWidget() is not None:
            return False
        behind = QApplication.activeWindow() is self.panel.window()
        return isinstance(window, QDialog) and (window.isMinimized() or behind)

    def _bring(self, window):
        if window.isMinimized():
            window.showNormal()
        window.raise_()
        window.activateWindow()

    def _make_room(self):
        if self.panel is None or self.guest is not None or self.panel.isFloating() or not self.panel.isVisible():
            return
        if self.panel.height() < ROOM:
            self.iface.mainWindow().resizeDocks([self.panel], [ROOM], Qt.Orientation.Vertical)

    def _complete(self, advance):
        self.done = True
        self.panel.set_behind(False)
        self.panel.set_hint("")
        self.panel.set_state(True, self._praise())
        if not advance or not self.light.praise(f"<b>{tr('Tamam, bu adım oldu.')}</b>"):
            self.light.clear()
        if advance:
            self.advance_timer.start(NEXT_MS)

    def _praise(self):
        explain = self.step()["check"].get("explain")
        if explain:
            return to_html(pick(explain, ui_language()), self._resolve)
        return tr("Tamam, bu adım oldu.")

    def _hint(self):
        parts = [to_html(pick(self.step().get("hint"), ui_language()), self._resolve)]
        target = targets.current(self.iface, self.lesson, self.language, self.step().get("targets", []))
        if target and target["type"] == "action" and targets.action_button(self.iface, target["name"]) is None:
            path = targets.menu_path(self.iface, target["name"])
            if path:
                parts.append(tr("Düğme araç çubuğunda görünmüyor. Menüdeki yeri: {p}").format(
                    p=f"<b>{html.escape(path, quote=False)}</b>"))
        elif target and target["type"] == "action" and targets.in_group(self.iface, target["name"]):
            parts.append(tr("Düğme bir grubun içinde. Önce yandaki küçük oka tıklanır, sonra açılan listeden seçilir."))
        return "<br><br>".join(p for p in parts if p)

    def tick(self):
        if self.lesson is None or self.finished or self.panel is None:
            return
        misplaced = not practice.is_open(self.lesson, self.language)
        if misplaced != self.misplaced:
            self.misplaced = misplaced
            self.panel.set_misplaced(misplaced)
            self.panel.set_state(self.done, tr("Şu anda başka bir proje açık.") if misplaced else "")
        if misplaced:
            self.light.hide()
            return
        self._count_time()
        self._follow_window()
        self._stand_beside()
        if self.done:
            return
        if self._passed():
            self._complete(True)
            return
        self.ticks += 1
        if self.ticks == HINT_TICKS:
            self.panel.set_hint(self._hint())
        target = targets.current(self.iface, self.lesson, self.language, self.step().get("targets", []))
        if target is not self.target:
            self.target = target
            if target is not None and target["type"] == "style":
                targets.reveal(self.iface, target)
        self._point()

    def _point(self):
        items = self.step().get("targets", [])
        target = targets.current(self.iface, self.lesson, self.language, items)
        if self.done:
            target = next((x for x in items if targets.seen(self.iface, self.lesson, self.language, x)), target)
            items = [target] if target is not None else []
        if target is not self.target:
            self.target = target
            if target is not None and target["type"] == "table":
                targets.show_row(self.lesson, target)
        if target is not None and target["type"] == "layout_property":
            state = (self.number, target["property"], pages.property_state(self.iface, target))
            if state != self.scrolled:
                self.scrolled = state
                pages.scroll_to(self.iface, target)
        found = targets.locate(self.iface, self.lesson, self.language, items)
        if found is None:
            self.light.hide()
            self.panel.set_behind(False)
            return
        window = found[0].window()
        self._clear_panel(window)
        if not self.brought and self._away(window):
            self._bring(window)
        self.brought = True
        self.panel.set_behind(not self.done and self._away(window))
        panel = QRect(self.panel.mapToGlobal(QPoint(0, 0)), self.panel.size())
        self.light.show(*found, self._note(found), panel, self.panel.free_area())

    def _note(self, place):
        step, lang = self.step(), ui_language()
        items = step.get("targets", [])
        short = targets.short_note(self.iface, self.lesson, self.language, items, self.target, place)
        if short is None and not isinstance(place[0].window(), QDialog):
            return ""
        title = to_html(pick(step["title"], lang), self._resolve)
        text = to_html(short or pick(step["text"], lang), self._resolve)
        return f"<b>{title}</b><br>{text}"

    def section(self):
        for step in reversed(self.lesson.steps[:self.number + 1]):
            if "section" in step:
                return pick(step["section"], ui_language())
        return pick(self.lesson.title, ui_language())

    def show_me(self):
        if self.closed:
            pages.reopen(self.iface)
            self.tick()
            return
        target = targets.current(self.iface, self.lesson, self.language, self.step().get("targets", []))
        if target is not None:
            targets.reveal(self.iface, target)
            if target["type"] == "table":
                targets.show_row(self.lesson, target)
        found = targets.locate(self.iface, self.lesson, self.language, self.step().get("targets", []))
        if found is not None and self._away(found[0].window()):
            self._bring(found[0].window())
        self.panel.set_hint(self._hint())
        self.tick()
        if self.done:
            self._point()
            QTimer.singleShot(PEEK_MS, lambda n=self.number: self._unpeek(n))
        self.light.pulse()

    def _unpeek(self, number):
        if self.done and self.lesson is not None and self.number == number:
            self.light.clear()

    def give_answer(self, index):
        self.answer = index
        if self.done:
            return
        if self._passed():
            self._complete(False)
        else:
            why = to_html(pick(self.step()["check"]["options"][index].get("why"), ui_language()), self._resolve)
            self.panel.set_state(False, why)

    def go(self, number):
        self.advance_timer.stop()
        if self.lesson is None:
            return
        move = 1 if number >= self.number else -1
        while 0 <= number < len(self.lesson.steps):
            needs = self.lesson.steps[number].get("needs")
            if not needs or checks.installed(needs):
                break
            number += move
        if number < 0:
            return
        if number >= len(self.lesson.steps):
            self.finish()
        else:
            self.enter(number, move > 0)

    def finish(self):
        self.finished = True
        self.timer.stop()
        self._go_home()
        self.light.clear()
        self.progress.finish(self.lesson.id)
        self._save()
        self.panel.show_finished(self.lesson, self._folder())

    def _folder(self):
        return html.escape(os.path.normpath(practice.folder(self.lesson, self.language)))

    def leave(self):
        self._go_home()
        self.timer.stop()
        self.advance_timer.stop()
        self.light.clear()
        self.lesson = None
        self.finished = False
        self.panel.show_home(self.lessons, self.progress)

    def change_language(self, language):
        common.set_ui_language(language)
        QTimer.singleShot(0, self._refresh_language)

    def _refresh_language(self):
        if self.panel is None:
            return
        self.panel.retranslate()
        if self.lesson is None:
            self.panel.show_home(self.lessons, self.progress)
        elif self.finished:
            self.panel.show_finished(self.lesson, self._folder())
        else:
            done = self.done
            self._draw()
            if done:
                self._complete(False)
            elif self.misplaced:
                self.misplaced = False
                self.tick()
