"""Color controls for the effect inspector."""
import math
import re

import numpy as np
from PyQt6.QtCore import Qt, QPointF, QRectF, QSettings, pyqtSignal
from PyQt6.QtGui import QColor, QConicalGradient, QLinearGradient, QImage, QPainter, QPen
from PyQt6.QtWidgets import (
    QComboBox, QDialog, QHBoxLayout, QLabel, QLineEdit, QPushButton,
    QSlider, QSpinBox, QVBoxLayout, QWidget
)


def marker(painter, point):
    painter.setBrush(Qt.BrushStyle.NoBrush)
    for radius, color in [(7, '#121216'), (5, '#ffffff')]:
        painter.setPen(QPen(QColor(color), 2))
        painter.drawEllipse(point, radius, radius)


class Wheel(QWidget):
    changed = pyqtSignal(float, float, float)

    def __init__(self):
        super().__init__()
        self.setFixedSize(284, 284)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.hsv = (0., 0., 1.)
        self.drag = None
        self.cached_hue = None
        self.center = QPointF(142, 142)
        self.ring = QConicalGradient(self.center, 0)
        for i in range(7):
            self.ring.setColorAt(i/6, QColor.fromHsvF((i % 6)/6, 1, 1))
        # Weights of the hue, white and black vertices in a unit triangle.
        y, x = np.mgrid[-224:224, -224:224].astype(np.float32)/224
        self.weights = self.barycentric(x, y)
        self.texture = np.zeros((448, 448, 4), dtype=np.uint8)
        self.texture[:, :, 3] = np.minimum.reduce(self.weights).clip(0, 1/300)*300*255

    @staticmethod
    def barycentric(x, y):
        hue = (1-2*y)/3
        white = (1-hue)/2 + x/math.sqrt(3)
        return hue, white, 1-hue-white

    def paintEvent(self, event):
        h, s, v = self.hsv
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.setPen(QPen(self.ring, 20))
        painter.drawEllipse(self.center, 129, 129)
        painter.translate(self.center)
        painter.rotate(-360*h)
        marker(painter, QPointF(129, 0))
        painter.rotate(90)
        if self.cached_hue != h:
            hue, white, _ = self.weights
            for i, channel in enumerate(QColor.fromHsvF(h, 1, 1).getRgb()[:3]):
                self.texture[:, :, i] = (white*255 + hue*channel).clip(0, 255)
            self.cached_hue = h
        image = QImage(self.texture.data, 448, 448, QImage.Format.Format_RGBA8888)
        painter.drawImage(QRectF(-112, -112, 224, 224), image)
        marker(painter, QPointF(112*math.sqrt(3)/2*(v*(1-s)-(1-v)), 56*(1-3*s*v)))

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            point = event.position()-self.center
            self.drag = 'hue' if math.hypot(point.x(), point.y()) >= 116 else 'triangle'
            self.mouseMoveEvent(event)

    def mouseMoveEvent(self, event):
        if not self.drag:
            return
        point = event.position()-self.center
        h, s, v = self.hsv
        if self.drag == 'hue':
            h = (-math.atan2(point.y(), point.x())/math.tau) % 1
        else:
            angle = h*math.tau-math.pi/2
            c, sn = math.cos(angle), math.sin(angle)
            x = (point.x()*c-point.y()*sn)/112
            y = (point.x()*sn+point.y()*c)/112
            # Project drags outside the triangle onto its closest edge.
            weights = self.barycentric(x, y)
            cutoff = max(0, -min(weights)/2, max(weights)-1)
            hue, white, _ = [max(0, w-cutoff) for w in weights]
            v = min(1., hue+white)
            if v > 1e-6:
                s = min(1., hue/v)
        self.changed.emit(h, s, v)

    def mouseReleaseEvent(self, event):
        self.drag = None


class Ramp(QSlider):
    def __init__(self):
        super().__init__(Qt.Orientation.Horizontal)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(24)
        self.colors = []

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(8, 5, self.width()-16, 14)
        gradient = QLinearGradient(rect.topLeft(), rect.topRight())
        for i, color in enumerate(self.colors):
            gradient.setColorAt(i/(len(self.colors)-1), color)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(gradient)
        painter.drawRoundedRect(rect, 4, 4)
        marker(painter, QPointF(8+rect.width()*self.value()/self.maximum(), 12))

    def mousePressEvent(self, event):
        if event.buttons() & Qt.MouseButton.LeftButton:
            self.setValue(round((event.position().x()-8)*self.maximum()/max(1, self.width()-16)))

    mouseMoveEvent = mousePressEvent


class SampleImage(QDialog):
    def __init__(self, parent, image):
        super().__init__(parent)
        self.setWindowTitle('Pick a pixel from the original  ·  Esc to cancel')
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.image = image
        area = parent.screen().availableGeometry()
        scale = min(area.width()*.8/image.width, area.height()*.8/image.height)
        self.setFixedSize(max(1, int(image.width*scale)), max(1, int(image.height*scale)))
        preview = image.resize((self.width(), self.height()))
        self.preview = QImage(preview.tobytes(), self.width(), self.height(),
                              QImage.Format.Format_RGBA8888).copy()
        self.color = None

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.drawImage(0, 0, self.preview)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            x = int((event.pos().x()+.5)*self.image.width/self.width())
            y = int((event.pos().y()+.5)*self.image.height/self.height())
            self.color = QColor(*self.image.getpixel((x, y))[:3])
            self.accept()


class ColorPicker(QDialog):
    currentColorChanged = pyqtSignal(QColor)

    def __init__(self, initial, sample=None, *, stylesheet=''):
        # GNOME attaches parented modal dialogs to the editor when dragged.
        # exec() still keeps this independent window application-modal.
        super().__init__()
        self.setWindowFlags(Qt.WindowType.Window)
        self.setWindowTitle('Choose color')
        self.setFixedWidth(354)
        self.settings = QSettings('ImageEffectDesigner', 'ColorPicker')
        self.setStyleSheet(stylesheet + '''
            QDialog {background:#303033; color:white}
            QLabel {color:#d8d8de}
            QPushButton {padding:6px; border-radius:4px}
            QPushButton:hover {border:1px solid #eee}
            QPushButton#accept {background:#2869b3; color:white; font-weight:bold}
            QLineEdit {font-family:monospace; font-size:14px}
        ''')
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 14)
        layout.setSpacing(8)

        def row():
            line = QHBoxLayout()
            line.setSpacing(6)
            layout.addLayout(line)
            return line

        def button(line, text, action):
            btn = QPushButton(text)
            btn.setAutoDefault(False)
            btn.clicked.connect(lambda: action())
            line.addWidget(btn)
            return btn

        line = row()
        old = button(line, 'Original', lambda: self.select(initial))
        old.setToolTip('Restore the starting color')
        self.tint(old, initial)
        self.new = QLabel('Preview')
        self.new.setAlignment(Qt.AlignmentFlag.AlignCenter)
        line.addWidget(self.new)
        line.setStretch(0, 1)
        line.setStretch(1, 1)
        self.hsl_saturation = 0.
        self.wheel = Wheel()
        self.wheel.changed.connect(self.set_hsv)
        layout.addWidget(self.wheel, alignment=Qt.AlignmentFlag.AlignCenter)
        line = row()
        self.mode = QComboBox()
        self.mode.addItems(['HSL', 'HSV', 'RGB'])
        self.mode.setCurrentText(self.settings.value('mode', 'HSL'))
        self.mode.currentTextChanged.connect(self.sync)
        line.addWidget(self.mode)
        self.hex = QLineEdit()
        self.hex.setMaxLength(7)
        self.hex.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.hex.textEdited.connect(self.from_hex)
        self.hex.editingFinished.connect(self.sync)
        line.addWidget(self.hex)
        if sample:
            def eyedropper():
                image = sample()
                if image:
                    dialog = SampleImage(self, image)
                    if dialog.exec():
                        self.select(dialog.color)
                    dialog.deleteLater()
            button(line, 'Sample image', eyedropper)
        self.channels = []
        for i in range(3):
            line = row()
            label, ramp, number = QLabel(), Ramp(), QSpinBox()
            label.setFixedWidth(12)
            number.setFixedWidth(72)
            number.setKeyboardTracking(False)
            for widget in (label, ramp, number):
                line.addWidget(widget)
            ramp.valueChanged.connect(lambda n, index=i: self.adjust(index, n))
            number.valueChanged.connect(lambda n, index=i: self.adjust(index, n))
            self.channels.append((label, ramp, number))
        layout.addWidget(QLabel('Recent colors'))
        line = row()
        self.recent = self.settings.value('recent', [], type=list)
        defaults = ['#ffffff', '#c7c7c7', '#626269', '#000000', '#ff514e', '#ffae40',
                    '#ffe465', '#62da91', '#31c6dc', '#4477fa', '#ab73ff', '#ed65a8']
        for code in list(dict.fromkeys(self.recent+defaults))[:12]:
            chip = button(line, '', lambda value=code: self.select(QColor(value)))
            chip.setFixedSize(21, 23)
            chip.setToolTip(code.upper())
            self.tint(chip, QColor(code))
        layout.addSpacing(3)
        line = row()
        button(line, 'Cancel', self.reject)
        ok = button(line, 'Apply color', self.accept)
        ok.setObjectName('accept')
        ok.setDefault(True)
        self.select(initial)

    @staticmethod
    def tint(widget, color):
        r, g, b, _ = color.getRgb()
        ink = '#18181b' if .299*r+.587*g+.114*b > 145 else 'white'
        widget.setStyleSheet(f'background:{color.name()}; color:{ink}; border-radius:4px')

    def currentColor(self):
        return QColor.fromHsvF(*self.wheel.hsv)

    def select(self, color):
        h, s, v, _ = color.getHsvF()
        self.set_hsv(self.wheel.hsv[0] if h < 0 else h, s, v)

    def set_hsv(self, h, s, v):
        self.wheel.hsv = (h, s, v)
        if self.currentColor().lightnessF() not in (0., 1.):
            self.hsl_saturation = self.currentColor().hslSaturationF()
        self.sync()
        self.currentColorChanged.emit(self.currentColor())

    def from_hex(self, text):
        if re.fullmatch('#?[a-fA-F0-9]{6}', text):
            self.select(QColor('#'+text.lstrip('#')))

    def values(self):
        mode = self.mode.currentText()
        if mode == 'RGB':
            return list(self.currentColor().getRgb()[:3]), [255]*3
        h, s, v = self.wheel.hsv
        if mode == 'HSL':
            s, v = self.hsl_saturation, self.currentColor().lightnessF()
        return [round(h*360) % 360, round(s*100), round(v*100)], [359, 100, 100]

    def make_color(self, values):
        mode = self.mode.currentText()
        if mode == 'RGB':
            return QColor(*values)
        h, s, v = values
        factory = QColor.fromHslF if mode == 'HSL' else QColor.fromHsvF
        return factory(h/360, s/100, v/100)

    def adjust(self, i, value):
        values, _ = self.values()
        values[i] = value
        if self.mode.currentText() == 'RGB':
            self.select(self.make_color(values))
        elif self.mode.currentText() == 'HSV':
            self.set_hsv(values[0]/360, values[1]/100, values[2]/100)
        else:
            self.hsl_saturation = values[1]/100
            _, s, v, _ = self.make_color(values).getHsvF()
            self.set_hsv(values[0]/360, s, v)

    def sync(self):
        color = self.currentColor()
        self.wheel.update()
        self.tint(self.new, color)
        if self.hex.text() != color.name().upper():
            self.hex.setText(color.name().upper())
        values, limits = self.values()
        mode = self.mode.currentText()
        for i, (label, ramp, number) in enumerate(self.channels):
            label.setText(mode[i])
            number.setSuffix('' if mode == 'RGB' else ('°' if i == 0 else '%'))
            for widget in (ramp, number):
                widget.blockSignals(True)
                widget.setRange(0, limits[i])
                widget.setValue(values[i])
                widget.blockSignals(False)
            ramp.colors = []
            for j in range(13):
                stops = values.copy()
                stops[i] = round(limits[i]*j/12)
                ramp.colors.append(QColor.fromHsvF(j/12, 1, 1) if mode[i] == 'H'
                                   else self.make_color(stops))
            ramp.update()

    def accept(self):
        code = self.currentColor().name()
        self.settings.setValue('recent', [code]+[c for c in self.recent if c != code][:11])
        self.settings.setValue('mode', self.mode.currentText())
        super().accept()
