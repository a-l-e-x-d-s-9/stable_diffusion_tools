"""Five-point RGB curve control for the layer inspector."""
from PyQt6.QtCore import QPointF, Qt
from PyQt6.QtGui import QColor, QPainter, QPen
from PyQt6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from photographic import CHANNELS, CURVES, POINTS


class CurvePlot(QWidget):
    def __init__(self, params, edit, merge):
        super().__init__()
        self.params = params
        self.edit = edit
        self.merge = merge
        self.channel = 'Master'
        self.active = None
        self.setMinimumSize(180, 148)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.setToolTip('Drag a point up or down. Right-click a point to reset it.')

    def point(self, i):
        key = CURVES[self.channel][i]
        value = min(100, max(0, i*25 + self.params[key]))
        return QPointF(9+i*(self.width()-18)/4, 9+(1-value/100)*(self.height()-18))

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), QColor('#1d1e22'))
        painter.setPen(QPen(QColor('#40434a'), 1))
        for i in range(5):
            x = self.point(i).x()
            y = 9+i*(self.height()-18)/4
            painter.drawLine(QPointF(x, 9), QPointF(x, self.height()-9))
            painter.drawLine(QPointF(9, y), QPointF(self.width()-9, y))
        painter.setPen(QPen(QColor('#868992'), 1, Qt.PenStyle.DashLine))
        painter.drawLine(9, self.height()-9, self.width()-9, 9)
        ink = ['#e6edf8', '#ff8383', '#71de99', '#79baff'][CHANNELS.index(self.channel)]
        painter.setPen(QPen(QColor(ink), 2))
        painter.setBrush(QColor('#22252a'))
        for i in range(4):
            painter.drawLine(self.point(i), self.point(i+1))
        for i in range(5):
            painter.drawEllipse(self.point(i), 5, 5)

    def mousePressEvent(self, event):
        self.merge.stop()
        i = min(4, max(0, round((event.position().x()-9)*4/(self.width()-18))))
        if event.button() == Qt.MouseButton.RightButton:
            self.edit(CURVES[self.channel][i], 0)
        else:
            self.active = i
            self.mouseMoveEvent(event)

    def mouseMoveEvent(self, event):
        if self.active is not None:
            value = round(100*(1-(event.position().y()-9)/(self.height()-18)))
            self.edit(CURVES[self.channel][self.active], min(100, max(0, value))-25*self.active)

    def mouseReleaseEvent(self, event):
        self.active = None
        self.merge.stop()


class CurveEditor(QWidget):
    def __init__(self, params, edit, merge):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        channels = QComboBox()
        channels.addItems(CHANNELS)
        info = QLabel()
        reset = QPushButton('Reset point')
        points = QComboBox()
        points.addItems(POINTS)
        points.setCurrentIndex(2)
        header = QHBoxLayout()
        header.addWidget(channels)
        header.addWidget(info)
        layout.addLayout(header)

        def refresh():
            plot.channel = channels.currentText()
            key = CURVES[plot.channel][points.currentIndex()]
            start = 25*points.currentIndex()
            info.setText(f'{start}% → {min(100, max(0, start+params[key]))}%')
            plot.update()

        def change(key, value):
            edit(key, value)
            points.setCurrentIndex(CURVES[plot.channel].index(key))
            refresh()

        plot = CurvePlot(params, change, merge)
        layout.addWidget(plot)
        footer = QHBoxLayout()
        footer.addWidget(points)
        footer.addWidget(reset)
        layout.addLayout(footer)
        reset.clicked.connect(lambda: change(CURVES[plot.channel][points.currentIndex()], 0))
        channels.currentIndexChanged.connect(refresh)
        points.currentIndexChanged.connect(refresh)
        refresh()
