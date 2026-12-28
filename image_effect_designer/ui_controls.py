"""Small toolbar icons and in-place sampling of displayed preview pixels."""
from PyQt6.QtCore import Qt, QEvent, QEventLoop, QObject, QRect, QRectF, QSize
from PyQt6.QtGui import QColor, QIcon, QPainter, QPixmap
from PyQt6.QtSvg import QSvgRenderer
from PyQt6.QtWidgets import QApplication, QPushButton, QStyle, QWidget

PATHS = {
    'pick': 'M14 6l4-4a3 3 0 0 1 4 4l-4 4M11 5l8 8M13 7L3 17l-1 5 5-1 10-10M6 14l4 4',
    'folder': 'M2 18V5h8l2 3h9v3M2 19l3-8h17l-3 8z',
    'save': 'M3 3h14l4 4v14H3zM7 3v6h9V3M7 21v-8h10v8',
    'import': 'M12 2v13M6 9l6 6 6-6M3 15v6h18v-6',
    'undo': 'M9 4L3 10l6 6M4 10h10q7 0 7 9',
    'redo': 'M15 4l6 6-6 6M20 10H10q-7 0-7 9',
    'up': 'M5 11l7-7 7 7M12 4v16',
    'down': 'M5 13l7 7 7-7M12 20V4',
    'add': 'M4 12h16M12 4v16',
    'delete': 'M3 6h18M9 6V3h6v3M6 6l1 15h10l1-15M10 10v7M14 10v7',
    'export': 'M12 16V2M6 8l6-6 6 6M3 15v6h18v-6',
}


def icon(name, color='#eaf2ff'):
    svg = (f'<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg">'
           f'<path d="{PATHS[name]}" fill="none" stroke="{color}" stroke-width="2" '
           'stroke-linecap="round" stroke-linejoin="round"/></svg>')
    pix = QPixmap(48, 48)
    pix.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pix)
    QSvgRenderer(svg.encode()).render(painter, QRectF(0, 0, 48, 48))
    painter.end()
    return QIcon(pix)


def dropper_button(label):
    btn = QPushButton()
    btn.setAutoDefault(False)
    btn.setIcon(icon('pick', '#92dcff'))
    btn.setIconSize(QSize(18, 18))
    btn.setFixedWidth(36)
    btn.setAccessibleName(f'Pick {label} from preview')
    btn.setToolTip('Pick a color from any visible preview. Esc or right-click cancels.')
    return btn


class HoverSwatch(QWidget):
    """A mouse-transparent sibling of the previews, excluded from pixel grabs."""

    def __init__(self, editor):
        super().__init__(editor)
        self.setFixedSize(40, 40)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setStyleSheet('background:transparent')
        self.color = QColor()

    def show_color(self, point, color):
        self.color = color
        gap = 14
        x = point.x() + gap
        y = point.y() - self.height() - gap
        if x + self.width() > self.parentWidget().width():
            x = point.x() - self.width() - gap
        if y < 0:
            y = point.y() + gap
        self.move(x, y)
        self.show()
        self.raise_()
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        for inset, color in [(0, QColor('#18181b')), (2, QColor('white')), (4, self.color)]:
            painter.setBrush(color)
            painter.drawEllipse(QRectF(self.rect()).adjusted(inset, inset, -inset, -inset))


class PreviewSampler(QObject):
    """Intercept one click while leaving the editor and its previews visible."""

    def __init__(self, editor, labels):
        super().__init__()
        self.editor = editor
        self.labels = labels
        self.loop = QEventLoop()
        self.color = None
        self.swatch = HoverSwatch(editor)

    def run(self):
        app = QApplication.instance()
        bar = self.editor.statusBar()
        message = bar.currentMessage()
        self.hint = 'Click a preview to pick a color. Esc or right-click cancels.'
        bar.showMessage(self.hint)
        for label in self.labels:
            label.setMouseTracking(True)
        app.setOverrideCursor(Qt.CursorShape.CrossCursor)
        app.installEventFilter(self)
        try:
            self.loop.exec()
        finally:
            app.removeEventFilter(self)
            self.swatch.hide()
            self.swatch.deleteLater()
            app.restoreOverrideCursor()
            for label in self.labels:
                label.setMouseTracking(False)
            bar.showMessage(message)
        return self.color

    def pixel(self, label, point):
        if label not in self.labels or not label.isVisible():
            return None
        pix = label.pixmap()
        if not pix or pix.isNull():
            return None
        rect = QStyle.alignedRect(label.layoutDirection(), label.alignment(),
                                  pix.deviceIndependentSize().toSize(), label.contentsRect())
        if rect.contains(point):
            # Grab one painted pixel so transparency and display scaling are included.
            return label.grab(QRect(point, QSize(1, 1))).toImage().pixelColor(0, 0)
        return None

    def eventFilter(self, obj, event):
        kind = event.type()
        if kind in (QEvent.Type.MouseMove, QEvent.Type.Leave) and obj in self.labels:
            color = self.pixel(obj, event.pos()) if kind == QEvent.Type.MouseMove else None
            if color is not None:
                self.swatch.show_color(obj.mapTo(self.editor, event.pos()), color)
            else:
                self.swatch.hide()
            prefix = color.name().upper() + '    ' if color else ''
            self.editor.statusBar().showMessage(prefix + self.hint)
        if kind == QEvent.Type.MouseButtonPress and isinstance(obj, QWidget):
            if event.button() == Qt.MouseButton.LeftButton:
                self.color = self.pixel(obj, event.pos())
            if self.color is not None or obj not in self.labels or event.button() == Qt.MouseButton.RightButton:
                self.loop.quit()
            return True
        if kind == QEvent.Type.KeyPress:
            if event.key() == Qt.Key.Key_Escape:
                self.loop.quit()
            return True
        if kind == QEvent.Type.Close and obj is self.editor:
            self.loop.quit()
            event.ignore()
            return True
        return kind in (QEvent.Type.Shortcut, QEvent.Type.Wheel, QEvent.Type.Drop,
                        QEvent.Type.MouseButtonDblClick)
