import html

from qgis.PyQt.QtCore import pyqtSignal, QPoint, QRect, Qt, QUrl
from qgis.PyQt.QtGui import QDesktopServices
from qgis.PyQt.QtWidgets import (
    QButtonGroup,
    QDockWidget,
    QFrame,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from .common import tr, ui_language
from .core.lesson import pick

GOOD = "#279087"
TEXT_COLORS = {"good": ("#1B6F67", "#5CC9BD"), "warn": ("#A34A07", "#F8B84E")}


def _label(size=0, bold=False):
    label = QLabel()
    label.setWordWrap(True)
    label.setTextFormat(Qt.TextFormat.RichText)
    label.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
    font = label.font()
    font.setPointSizeF(font.pointSizeF() + size)
    font.setBold(bold)
    label.setFont(font)
    return label


def _color(name, widget):
    dark = widget.palette().window().color().lightness() < 128
    return TEXT_COLORS[name][dark]


def _clear(layout):
    while layout.count():
        item = layout.takeAt(0)
        if item.widget() is not None:
            item.widget().hide()
            item.widget().deleteLater()
        elif item.layout() is not None:
            _clear(item.layout())


class Choice(QWidget):
    def __init__(self, text):
        super().__init__()
        self.button = QRadioButton()
        self.button.setAccessibleName(text)
        self.button.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.label = _label()
        self.label.setTextFormat(Qt.TextFormat.PlainText)
        self.label.setText(text)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(self.button, 0, Qt.AlignmentFlag.AlignTop)
        row.addWidget(self.label, 1)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.button.click()


class TutorialPanel(QDockWidget):
    start_requested = pyqtSignal(str)
    resume_requested = pyqtSignal(str)
    back_requested = pyqtSignal()
    next_requested = pyqtSignal()
    show_requested = pyqtSignal()
    leave_requested = pyqtSignal()
    reopen_requested = pyqtSignal()
    answered = pyqtSignal(int)
    language_requested = pyqtSignal(str)

    def __init__(self, parent):
        super().__init__(parent)
        self.setObjectName("GeoRehberTutorialDock")
        self.setAllowedAreas(Qt.DockWidgetArea.LeftDockWidgetArea | Qt.DockWidgetArea.RightDockWidgetArea)
        body = QWidget()
        body.setMinimumSize(290, 180)
        outer = QVBoxLayout(body)
        outer.setContentsMargins(0, 0, 0, 0)
        self.pages = QStackedWidget()
        self.pages.addWidget(self._build_home())
        self.pages.addWidget(self._build_step())
        outer.addWidget(self.pages)
        self.language = QToolButton()
        self.language.setAutoRaise(True)
        self.language.clicked.connect(
            lambda *_: self.language_requested.emit("en" if ui_language() == "tr" else "tr"))
        foot = QHBoxLayout()
        foot.setContentsMargins(8, 0, 8, 6)
        self.leave = QPushButton()
        self.leave.setFlat(True)
        self.leave.clicked.connect(lambda *_: self.leave_requested.emit())
        foot.addWidget(self.leave)
        foot.addStretch(1)
        foot.addWidget(self.language)
        outer.addLayout(foot)
        self.setWidget(body)
        self.options = None
        self.retranslate()

    def _scroll(self, widget):
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setFrameShape(QFrame.Shape.NoFrame)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        area.setWidget(widget)
        return area

    def _build_home(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(10)
        self.intro = _label()
        layout.addWidget(self.intro)
        self.cards = QVBoxLayout()
        self.cards.setSpacing(10)
        layout.addLayout(self.cards)
        layout.addStretch(1)
        return self._scroll(page)

    def _build_step(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        content = self.content = QWidget()
        box = QVBoxLayout(content)
        box.setContentsMargins(14, 12, 14, 12)
        box.setSpacing(10)
        self.lesson_title = _label()
        self.lesson_title.setEnabled(False)
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(6)
        self.bar.setStyleSheet(
            "QProgressBar{border:0;border-radius:3px;background:rgba(127,127,127,70);}"
            f"QProgressBar::chunk{{border-radius:3px;background:{GOOD};}}")
        self.step_title = _label(3, True)
        self.text = _label(0.5)
        self.choices = QVBoxLayout()
        self.choices.setSpacing(6)
        self.status = _label(0, True)
        self.hint = _label()
        self.behind = _label(0, True)
        self.behind.hide()
        self.reopen = QPushButton()
        self.reopen.clicked.connect(lambda *_: self.reopen_requested.emit())
        self.video = QPushButton()
        self.video.clicked.connect(self._open_video)
        self.video_url = ""
        for w in (self.lesson_title, self.bar, self.step_title, self.text):
            box.addWidget(w)
        box.addLayout(self.choices)
        for w in (self.status, self.behind, self.hint, self.reopen, self.video):
            box.addWidget(w)
        box.addStretch(1)
        layout.addWidget(self._scroll(content), 1)
        buttons = QVBoxLayout()
        buttons.setContentsMargins(14, 6, 14, 8)
        buttons.setSpacing(6)
        row = QHBoxLayout()
        self.back = QPushButton()
        self.show_me = QPushButton()
        self.next = QPushButton()
        self.back.clicked.connect(lambda *_: self.back_requested.emit())
        self.show_me.clicked.connect(lambda *_: self.show_requested.emit())
        self.next.clicked.connect(lambda *_: self.next_requested.emit())
        for b in (self.back, self.show_me, self.next):
            b.setMinimumWidth(0)
            row.addWidget(b, 1)
        buttons.addLayout(row)
        layout.addLayout(buttons)
        return page

    def free_area(self):
        shown = [w for w in self.content.findChildren(QWidget) if w.isVisible()]
        used = max((w.mapToGlobal(QPoint(0, w.height())).y() for w in shown), default=0)
        left = self.mapToGlobal(QPoint(8, 0)).x()
        bottom = self.next.mapToGlobal(QPoint(0, 0)).y() - 8
        return QRect(QPoint(left, used + 8), QPoint(left + self.width() - 16, bottom))

    def _open_video(self, *_):
        if self.video_url:
            QDesktopServices.openUrl(QUrl(self.video_url))

    def retranslate(self):
        self.setWindowTitle("GeoRehber Tutorial")
        self.intro.setText(tr("Dersler QGIS'in içinde yapılır. Panel ne yapılacağını yazar, turuncu çerçeve yerini "
                              "gösterir. Her ders kendi projesinde açılır."))
        self.back.setText(tr("Geri"))
        self.show_me.setText(tr("Göster"))
        self.leave.setText(tr("Ders listesine dön"))
        self.reopen.setText(tr("Ders projesini aç"))
        self.video.setText(tr("Videoyu izle"))
        self.language.setText("English" if ui_language() == "tr" else "Türkçe")

    def show_home(self, lessons, progress):
        _clear(self.cards)
        lang = ui_language()
        for number, lesson in enumerate(lessons, 1):
            card = QFrame()
            card.setObjectName("card")
            card.setStyleSheet("QFrame#card{border:1px solid rgba(127,127,127,110);border-radius:6px;}")
            box = QVBoxLayout(card)
            box.setContentsMargins(12, 10, 12, 10)
            box.setSpacing(6)
            title = _label(1.5, True)
            title.setText(f"{number}. {pick(lesson.title, lang)}")
            summary = _label()
            summary.setText(pick(lesson.summary, lang))
            facts = [tr("{n} adım").format(n=len(lesson.steps)), tr("yaklaşık {n} dakika").format(n=lesson.minutes)]
            if progress.finished(lesson.id):
                facts.append(f'<span style="color:{_color("good", self)}">' + tr("tamamlandı") + "</span>")
            info = _label()
            info.setText(" · ".join(facts))
            for w in (title, summary, info):
                box.addWidget(w)
            row = QHBoxLayout()
            if progress.started(lesson.id):
                go = QPushButton(tr("Devam et"))
                go.clicked.connect(lambda *_, i=lesson.id: self.resume_requested.emit(i))
                row.addWidget(go)
            again = progress.started(lesson.id) or progress.finished(lesson.id)
            start = QPushButton(tr("Baştan başla") if again else tr("Başla"))
            start.clicked.connect(lambda *_, i=lesson.id: self.start_requested.emit(i))
            row.addWidget(start)
            row.addStretch(1)
            box.addLayout(row)
            self.cards.addWidget(card)
        self.leave.hide()
        self.pages.setCurrentIndex(0)

    def show_step(self, lesson, number, section, title, text, options=None):
        count = len(lesson.steps)
        self.lesson_title.setText(
            html.escape(section, quote=False) + " · " + tr("adım {a}/{b}").format(a=number + 1, b=count))
        self.bar.setRange(0, count)
        self.bar.setValue(number)
        self.step_title.setText(title)
        self.text.setText(text)
        self._set_options(options)
        self.video_url = ""
        self.video.hide()
        self.reopen.hide()
        self.back.show()
        self.next.show()
        self.show_me.show()
        self.back.setEnabled(number > 0)
        self.set_state(False)
        self.set_behind(False)
        self.set_hint("")
        self.leave.show()
        self.pages.setCurrentIndex(1)

    def _set_options(self, options):
        _clear(self.choices)
        self.options = None
        if not options:
            return
        self.options = QButtonGroup(self)
        for i, text in enumerate(options):
            row = Choice(text)
            self.options.addButton(row.button, i)
            self.choices.addWidget(row)
        self.options.idClicked.connect(self.answered.emit)

    def set_state(self, done, message=""):
        self.status.setVisible(bool(message))
        color = _color("good" if done else "warn", self)
        self.status.setText(f'<span style="color:{color}">{message}</span>')
        self.next.setText(tr("Sonraki") if done else tr("Atla"))
        self.next.setDefault(done)

    def set_ready(self):
        self.next.setText(tr("Sonraki"))
        self.next.setDefault(True)

    def set_hint(self, text):
        self.hint.setText(text)
        self.hint.setVisible(bool(text))

    def set_behind(self, behind):
        text = tr("Bu adımın penceresi arkada kaldı. Göster düğmesi öne getirir.")
        self.behind.setText(f'<span style="color:{_color("warn", self)}">{text}</span>')
        self.behind.setVisible(behind)

    def set_misplaced(self, misplaced):
        self.reopen.setVisible(misplaced)

    def show_finished(self, lesson, folder):
        self.show_step(lesson, len(lesson.steps) - 1, "", tr("Ders bitti"), "")
        self.lesson_title.setText(pick(lesson.title, ui_language()))
        self.bar.setValue(len(lesson.steps))
        note = tr("Ders projesi ve verisi bu klasörde duruyor, denemeye devam edilebilir:")
        self.text.setText(f"{note}<br>{folder}")
        self.video_url = lesson.video
        self.video.setVisible(bool(lesson.video))
        for b in (self.back, self.show_me, self.next):
            b.hide()
