"""Ortak arayüz bileşenleri."""
from collections import deque

from PyQt6.QtCore import QPointF, Qt
from PyQt6.QtGui import QColor, QFontDatabase, QLinearGradient, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import (QFrame, QGraphicsDropShadowEffect, QLabel, QPlainTextEdit, QPushButton,
                             QTableWidgetItem, QWidget)

from utils.i18n import tr


def repolish(w):
    w.style().unpolish(w)
    w.style().polish(w)
    w.update()


def set_prop(w, name, value):
    if w.property(name) != value:
        w.setProperty(name, value)
        repolish(w)


def level_for(percent):
    return "crit" if percent >= 90 else "warn" if percent >= 70 else "ok"


def make_button(text, variant=None, tooltip=None):
    b = QPushButton(text)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    if variant:
        b.setProperty("variant", variant)
    if tooltip:
        b.setToolTip(tooltip)
    return b


def label(text, obj=None, wrap=False):
    lab = QLabel(text)
    if obj:
        lab.setObjectName(obj)
    lab.setWordWrap(wrap)
    return lab


class Card(QFrame):
    def __init__(self, parent=None, shadow=False, obj="card"):
        super().__init__(parent)
        self.setObjectName(obj)
        if shadow:
            eff = QGraphicsDropShadowEffect(self)
            eff.setBlurRadius(18)
            eff.setOffset(0, 3)
            eff.setColor(QColor(0, 0, 0, 45))
            self.setGraphicsEffect(eff)


class LogView(QPlainTextEdit):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setReadOnly(True)
        self.setMaximumBlockCount(5000)
        self.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
        self.setPlaceholderText(tr("İşlem çıktıları burada görünecek..."))

    def append_line(self, text):
        self.appendPlainText(text)
        sb = self.verticalScrollBar()
        sb.setValue(sb.maximum())


class SortItem(QTableWidgetItem):
    """Sayısal anahtara göre sıralanabilen tablo hücresi."""

    def __init__(self, text, key=None):
        super().__init__(str(text))
        self._key = key if key is not None else str(text).lower()

    def __lt__(self, other):
        ok = getattr(other, "_key", other.text())
        try:
            return self._key < ok
        except TypeError:
            return str(self._key) < str(ok)


class HistoryGraph(QWidget):
    def __init__(self, series=1, maxlen=60, fixed_max=100.0, parent=None):
        super().__init__(parent)
        self.data = [deque([0.0] * maxlen, maxlen=maxlen) for _ in range(series)]
        self.colors = [QColor("#89b4fa")] * series
        self.grid = QColor("#363749")
        self.marker_color = QColor("#8b7cf6")
        self.markers = []
        self.fixed_max = fixed_max
        self.setMinimumHeight(60)

    def add(self, *values):
        for d, v in zip(self.data, values):
            d.append(float(v or 0))
        self.update()

    def add_marker(self):
        """Grafikte dikey bir işaret çizgisi bırakır (ör. hızlandırma anı)."""
        if self.data:
            self.markers.append(len(self.data[0]) - 1)
            self.markers = self.markers[-6:]
            self.update()

    def set_colors(self, colors, grid, marker=None):
        self.colors = [QColor(c) for c in colors]
        self.grid = QColor(grid)
        if marker:
            self.marker_color = QColor(marker)
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        p.setPen(QPen(self.grid, 1, Qt.PenStyle.DashLine))
        for i in range(1, 4):
            p.drawLine(0, int(h * i / 4), w, int(h * i / 4))
        n = len(self.data[0]) if self.data else 0
        if n > 1 and self.markers:
            p.setPen(QPen(self.marker_color, 1, Qt.PenStyle.DotLine))
            for m in self.markers:
                x = int(w * m / (n - 1))
                p.drawLine(x, 0, x, h)
        top = self.fixed_max or max(1.0, max(max(d) for d in self.data) * 1.15)
        for d, color in zip(self.data, self.colors):
            n = len(d)
            pts = [QPointF(w * i / (n - 1), h - min(v / top, 1.0) * (h - 2) - 1) for i, v in enumerate(d)]
            path = QPainterPath(pts[0])
            for pt in pts[1:]:
                path.lineTo(pt)
            fill = QPainterPath(path)
            fill.lineTo(w, h)
            fill.lineTo(0, h)
            fill.closeSubpath()
            grad = QLinearGradient(0, 0, 0, h)
            c1, c2 = QColor(color), QColor(color)
            c1.setAlpha(90)
            c2.setAlpha(5)
            grad.setColorAt(0, c1)
            grad.setColorAt(1, c2)
            p.fillPath(fill, grad)
            p.setPen(QPen(color, 2))
            p.drawPath(path)
        p.end()
