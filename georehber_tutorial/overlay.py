from qgis.PyQt.QtCore import QPoint, QRect, QRectF, QSize, Qt, QVariantAnimation
from qgis.PyQt.QtGui import QColor, QPainter, QPen
from qgis.PyQt.QtWidgets import QDialog, QLabel, QWidget

COLOR = "#F59E0B"
MARGIN = 6
NOTE_WIDTH, NARROW, GAP = 340, 220, 8


class Frame(QWidget):
    def __init__(self, parent):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.level = 1.0
        self.animation = QVariantAnimation(self)
        self.animation.setStartValue(1.0)
        self.animation.setKeyValueAt(0.5, 0.35)
        self.animation.setEndValue(1.0)
        self.animation.setDuration(1100)
        self.animation.setLoopCount(3)
        self.animation.valueChanged.connect(self._level_changed)
        self.hide()

    def _level_changed(self, value):
        self.level = float(value)
        self.update()

    def pulse(self):
        self.animation.stop()
        self.animation.start()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        color = QColor(COLOR)
        color.setAlphaF(self.level)
        painter.setPen(QPen(color, 3))
        painter.drawRoundedRect(QRectF(self.rect()).adjusted(2, 2, -2, -2), 6, 6)
        painter.end()


def _float(widget):
    flags = Qt.WindowType
    widget.setWindowFlags(flags.Tool | flags.FramelessWindowHint | flags.WindowTransparentForInput
                          | flags.WindowDoesNotAcceptFocus)
    widget.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)


class Note(QLabel):
    def __init__(self, parent, outside):
        super().__init__(parent)
        self.outside = outside
        if outside:
            _float(self)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setTextFormat(Qt.TextFormat.RichText)
        self.setWordWrap(True)
        self.setStyleSheet(
            f"background:#14284F;color:#FFFFFF;border:2px solid {COLOR};border-radius:6px;padding:10px;")

    def say(self, text):
        if self.text() != text:
            self.setText(text)

    def place(self, area, text, avoid=None, spare=None):
        self.say(text)
        spot = self._beside(area, avoid, spare) if self.outside else self._within(area)
        if self.pos() != spot:
            self.move(spot)
        if not self.isVisible():
            self.show()
        self.raise_()

    def _measure(self, width):
        size = QSize(width, self.heightForWidth(width))
        if self.size() != size:
            self.resize(size)
        return size

    def _beside(self, area, avoid, spare):
        window = self.parentWidget()
        frame, room = window.frameGeometry(), window.screen().availableGeometry().adjusted(4, 4, -4, -4)
        middle = window.mapToGlobal(area.topLeft())
        fallback = None
        for width in (NOTE_WIDTH, NARROW):
            size = self._measure(width)
            left = max(room.left(), min(frame.left(), room.right() - size.width()))
            top = max(room.top(), min(middle.y(), room.bottom() - size.height()))
            spots = [
                QPoint(frame.left() - GAP - size.width(), top), QPoint(frame.right() + GAP, top),
                QPoint(left, frame.top() - GAP - size.height()), QPoint(left, frame.bottom() + GAP)]
            fitting = [p for p in spots if room.contains(QRect(p, size))]
            free = [p for p in fitting if avoid is None or not avoid.intersects(QRect(p, size))]
            if free:
                return free[0]
            fallback = fallback or (fitting[0] if fitting else None)
        if spare is not None and spare.width() >= NARROW:
            size = self._measure(min(NOTE_WIDTH, spare.width()))
            if size.height() <= spare.height():
                return spare.topLeft()
        if fallback is not None:
            self._measure(NARROW)
            return fallback
        return window.mapToGlobal(self._within(area))

    def _within(self, area):
        window = self.parentWidget()
        size = self._measure(min(NOTE_WIDTH, window.width() - 24))
        width, height = size.width(), size.height()
        room = window.rect().adjusted(8, 8, -8, -8)
        left = max(room.left(), min(area.left(), room.right() - width))
        top = max(room.top(), min(area.top(), room.bottom() - height))
        spots = [
            QPoint(left, area.bottom() + 10), QPoint(left, area.top() - 10 - height),
            QPoint(area.right() + 10, top), QPoint(area.left() - 10 - width, top),
        ]
        spot = next((p for p in spots if room.contains(QRect(p, size))), None)
        return spot or QPoint(room.right() - width, room.bottom() - height)


class Highlighter:
    def __init__(self):
        self.frame = None
        self.note = None
        self.floating = False

    def show(self, widget, rect, text="", avoid=None, spare=None):
        window = widget.window()
        area = QRect(widget.mapTo(window, QPoint(0, 0)) + rect.topLeft(), rect.size())
        floating = area.top() < 0
        if self.frame is None or self.frame.parentWidget() is not window or floating != self.floating:
            self.clear()
            self.floating = floating
            self.frame = Frame(window)
            if floating:
                _float(self.frame)
                self.frame.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
            self.frame.destroyed.connect(self._lost)
        area = area.adjusted(-MARGIN, -MARGIN, MARGIN, MARGIN)
        place = QRect(window.mapToGlobal(area.topLeft()), area.size()) if floating else area.intersected(window.rect())
        moved = self.frame.geometry() != place
        if moved:
            self.frame.setGeometry(place)
        if not self.frame.isVisible():
            self.frame.show()
            moved = True
        self.frame.raise_()
        if text:
            if self.note is None:
                self.note = Note(window, isinstance(window, QDialog))
            self.note.place(area, text, avoid, spare)
        elif self.note is not None:
            self.note.hide()
        if moved:
            self.frame.pulse()

    def praise(self, text):
        if self.note is None or not self.note.isVisible() or not self.note.outside:
            self.clear()
            return False
        self.frame.hide()
        self.note.say(text)
        self.note.adjustSize()
        self.note.resize(self.note.width(), self.note.heightForWidth(self.note.width()))
        return True

    def pulse(self):
        if self.frame is not None and self.frame.isVisible():
            self.frame.pulse()

    def hide(self):
        if self.frame is not None:
            self.frame.hide()
        if self.note is not None:
            self.note.hide()

    def clear(self):
        if self.note is not None:
            note, self.note = self.note, None
            note.hide()
            note.deleteLater()
        if self.frame is not None:
            frame, self.frame = self.frame, None
            frame.destroyed.disconnect(self._lost)
            frame.animation.stop()
            frame.hide()
            frame.deleteLater()

    def _lost(self, *_):
        self.frame = None
        self.note = None
