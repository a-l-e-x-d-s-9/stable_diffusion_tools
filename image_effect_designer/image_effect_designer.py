#!/usr/bin/env python3
"""Design image effects in the GUI or export a folder with a saved JSON effect."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import json
from pathlib import Path
import re
import sys

import batch_export


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('path', type=Path, nargs='?', help='GUI image folder or starting image')
    parser.add_argument('--headless', action='store_true', help='Export without Qt or a display')
    parser.add_argument('--source', type=Path, help='Folder containing the input images')
    parser.add_argument('--target', type=Path, help='Separate output folder for PNGs')
    parser.add_argument('--effect', type=Path, help='Saved effect JSON file')
    parser.add_argument('--workers', type=int, help='Export threads (default: up to 6)')
    args = parser.parse_args()
    if args.headless:
        if args.path or not (args.source and args.target and args.effect):
            parser.error('Use --headless --source INPUT --target OUTPUT --effect PRESET.json')
        if args.workers is not None and args.workers < 1:
            parser.error('--workers must be a positive integer')
    elif any(value is not None for value in (args.source, args.target, args.effect, args.workers)):
        parser.error('Folder export options require --headless')
    return args


# Dispatch before any Qt imports so export works on machines without PyQt6.
if __name__ == '__main__':
    args = parse_args()
    if args.headless:
        sys.exit(batch_export.run_headless(args.source, args.target, args.effect, args.workers))


from PyQt6.QtCore import Qt, QSize, QEvent, QTimer, QUrl, QStandardPaths, QSettings, QItemSelectionModel
from PyQt6.QtGui import QImage, QPixmap, QIcon, QColor, QDesktopServices
from PyQt6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QFormLayout, QGridLayout,
    QListWidget, QListWidgetItem, QLabel, QPushButton, QToolBar, QLineEdit,
    QComboBox, QCheckBox, QSpinBox, QSlider, QScrollArea, QSplitter,
    QFileDialog, QMessageBox, QProgressBar, QSizePolicy
)

from color_picker import ColorPicker, remember_color
from ui_controls import PreviewSampler, dropper_button, icon
import effects as fx
import photographic as photo
import spatial_effects as spatial
import recipes
from generator_dialog import Generator
from effect_library import EffectLibrary
from curve_editor import CurveEditor

H = Qt.Orientation.Horizontal
CHECKED = Qt.CheckState.Checked


def button(text, action, symbol=None, hint=None):
    b = QPushButton(text)
    if symbol:
        b.setIcon(icon(symbol))
    if hint:
        b.setToolTip(hint)
        b.setAccessibleName(text or hint)
    b.clicked.connect(lambda: action())
    return b


def row(*widgets):
    box = QWidget()
    layout = QHBoxLayout(box)
    layout.setContentsMargins(0, 0, 0, 0)
    for widget in widgets:
        layout.addWidget(widget)
    return box


def pixmap(image):
    buf = image.tobytes('raw', 'RGBA')
    return QPixmap.fromImage(QImage(buf, *image.size, QImage.Format.Format_RGBA8888))


def thumbnail(path):
    # The item delegate must receive identical icon bounds for every aspect ratio.
    frame = fx.Image.new('RGBA', (108, 100))
    image = fx.load(path, 108)
    image.thumbnail(frame.size, fx.Image.Resampling.LANCZOS)
    frame.paste(image, ((frame.width-image.width)//2, (frame.height-image.height)//2))
    return frame


def preview(path, limit, layers):
    im = fx.load(path, limit)
    return im, fx.render(im, layers, preview_path=path) if layers else im


class LibraryPicker(QComboBox):
    """Refresh on opening so newly starred effects and preset files appear immediately."""

    def __init__(self, editor):
        super().__init__()
        self.editor = editor
        self.entries = {}
        self.active = -1
        self.groups = {}
        self.setAccessibleName('Favorites and effects')
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.setMaxVisibleItems(20)
        self.setStyleSheet('QComboBox {combobox-popup: 0;} QAbstractItemView::item {padding: 5px;}')
        self.activated.connect(self.choose)

    def populate(self):
        previous = self.entries.get(self.active)
        group_name = self.groups.get(self.active)
        self.clear()
        self.groups = {}
        self.entries = {}
        for group, effects in self.editor.library.collections(self.editor.recent).items():
            self.addItem(f'{group}   ·   {len(effects)}')
            header = self.model().item(self.count()-1)
            header.setFlags(Qt.ItemFlag.NoItemFlags)
            header.setBackground(QColor('#20364c'))
            header.setForeground(QColor('#ffcd69' if group == 'Favorites' else '#a2d2ff'))
            for effect in effects:
                prefix = '★  ' if group == 'Favorites' else '    '
                self.groups[self.count()] = group
                self.entries[self.count()] = effect
                self.addItem(prefix + (effect['name'] or 'Untitled'))
                self.setItemData(self.count()-1, f"{effect['name']} · {len(effect['layers'])} layers",
                                 Qt.ItemDataRole.ToolTipRole)
        self.sync(group_name)
        if self.active == -1 and previous:
            # Keep the source selected while editing a working copy.
            self.sync(group_name, previous)
        self.view().setMinimumWidth(min(580, max(340, self.view().sizeHintForColumn(0)+36)))
        self.view().setTextElideMode(Qt.TextElideMode.ElideRight)

    def showPopup(self):
        self.populate()
        super().showPopup()

    def select(self, index):
        self.active = index
        self.setCurrentIndex(index)
        self.setToolTip(self.currentText().strip() or self.placeholderText())

    def sync(self, group=None, effect=None):
        self.setPlaceholderText(self.editor.effect['name'] or 'Untitled')
        effect = effect or self.editor.effect
        matches = [i for i, entry in self.entries.items() if entry == effect]
        index = next((i for i in matches if self.groups[i] == group), None)
        self.select(index if index is not None else matches[0] if matches else -1)

    def choose(self, index):
        if index not in self.entries:
            self.select(self.active)
            return
        effect = self.entries[index]
        if self.editor.replace(deepcopy(effect)):
            # Saving during the switch can rebuild the list.
            if index in self.entries and self.entries[index] == effect:
                self.select(index)
            else:
                self.sync()
        else:
            self.select(self.active)

    def step(self, delta):
        indices = list(self.entries)
        if indices:
            pos = indices.index(self.active) if self.active in indices else (-1 if delta > 0 else 0)
            self.choose(indices[(pos + delta) % len(indices)])
        self.setFocus()

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Up, Qt.Key.Key_Down) and not event.modifiers():
            self.step(1 if event.key() == Qt.Key.Key_Down else -1)
            return
        super().keyPressEvent(event)

    def wheelEvent(self, event):
        event.ignore()


class Designer(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle('Image Effect Designer')
        self.resize(1450, 900)
        self.setAcceptDrops(True)
        self.effect = fx.new_effect()
        self.clean_effect = deepcopy(self.effect)
        self.history, self.future = [], []
        self.clipboard = self.source = self.manual = self.batch = None
        self.paths = []
        self.config = Path(QStandardPaths.writableLocation(
            QStandardPaths.StandardLocation.AppConfigLocation)) / 'recent.json'
        self.settings = QSettings(str(self.config.with_name('preferences.ini')), QSettings.Format.IniFormat)
        self.library = EffectLibrary(self.config)
        if self.library.errors:
            self.statusBar().showMessage('  '.join(self.library.errors))
        self.pattern_icons = {}
        self.preview_rows = []
        self.recent = []
        if self.config.exists():
            try:
                data = json.loads(self.config.read_text('utf8'))
                self.recent = [fx.validate(e) for e in data[:20]]
            except Exception as exc:
                self.statusBar().showMessage(f'Cannot read recent effects: {exc}')
        self.pool = ThreadPoolExecutor(2)
        self.thumbs = ThreadPoolExecutor(2)
        self.jobs, self.icons = [], {}
        self.refresh = QTimer(self, singleShot=True)
        self.refresh.timeout.connect(self.start_preview)
        self.autosave = QTimer(self, singleShot=True)
        self.autosave.timeout.connect(self.remember)
        self.merge = QTimer(self, singleShot=True)
        self.merge_key = None
        self.build()
        self.rebuild(0)
        self.poller = QTimer(self)
        self.poller.timeout.connect(self.poll)
        self.poller.start(40)

    def build(self):
        toolbar = QToolBar()
        toolbar.setMovable(False)
        self.toolbar = toolbar

        toolbar.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        toolbar.setIconSize(QSize(16, 16))

        def action(label, key, callback, symbol=None):
            a = toolbar.addAction(label)
            a.setShortcut(key)
            a.setToolTip(f'{label} ({key})')
            if symbol:
                a.setIcon(icon(symbol, '#9bd4ff'))
            a.triggered.connect(lambda: callback())
            return a

        action('Open folder', 'Ctrl+O', self.choose_folder, 'folder')
        toolbar.addSeparator()
        generator = button('Generate…', self.generate_effects, hint='Explore effects, variations and a reference image (Ctrl+G)')
        generator.setObjectName('addLayer')
        generator.setShortcut('Ctrl+G')
        toolbar.addWidget(generator)
        action('New', 'Ctrl+N', lambda: self.replace(fx.new_effect()))
        action('Load', 'Ctrl+I', self.import_file, 'import')
        action('Save', 'Ctrl+S', self.save, 'save')
        toolbar.addSeparator()
        self.undo = action('Undo', 'Ctrl+Z', lambda: self.travel(self.history, self.future), 'undo')
        self.redo = action('Redo', 'Ctrl+Y', lambda: self.travel(self.future, self.history), 'redo')
        self.redo.setShortcuts(['Ctrl+Y', 'Ctrl+Shift+Z'])
        toolbar.addSeparator()
        action('‹ Previous', 'PgUp', lambda: self.step(-1))
        action('Next ›', 'PgDown', lambda: self.step(1))
        self.triple = QCheckBox('3 images  ')
        self.before = QCheckBox('Compare originals  ')
        for check in (self.triple, self.before):
            toolbar.addWidget(check)
        self.before.toggled.connect(self.schedule)
        self.triple.toggled.connect(self.reset_previews)
        self.triple.setToolTip('Ctrl-click to add or remove a preview. A fourth image replaces the oldest.')
        self.before.setToolTip('Compare each original with its edited preview.')

        main = QWidget()
        self.setCentralWidget(main)
        layout = QVBoxLayout(main)
        self.name = QLineEdit()
        self.name.textEdited.connect(self.rename)
        self.name.setMinimumWidth(60)
        self.target = QLineEdit()
        self.target.textEdited.connect(self.edit_output)
        self.target.editingFinished.connect(self.check_output)
        self.target.setPlaceholderText('Automatic output folder')
        self.apply = button('Export all', self.run_batch, 'export', 'Apply the effect to every image in the folder and save PNG copies')
        self.apply.setObjectName('apply')
        self.apply.setEnabled(False)
        self.effect_label = QLabel('Effect')
        self.output_path = row(QLabel('Output'), self.target)
        self.output_actions = row(
            button('Choose folder…', self.destination),
            button('Auto path', lambda: self.destination(True), hint='Use the source folder name plus the effect name'),
            self.apply)
        self.top = QGridLayout()
        self.top.setColumnStretch(1, 1)
        self.top.addWidget(toolbar, 0, 0)
        self.top.addWidget(self.output_path, 0, 1)
        self.top.addWidget(self.output_actions, 0, 2)
        self.compact = False
        layout.addLayout(self.top)
        split = QSplitter(H)
        layout.addWidget(split, 1)
        self.browser = QListWidget()
        self.browser.setViewMode(QListWidget.ViewMode.IconMode)
        self.browser.setMovement(QListWidget.Movement.Static)
        self.browser.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.browser.setIconSize(QSize(108, 100))
        self.browser.setGridSize(QSize(122, 128))
        self.browser.setUniformItemSizes(True)
        self.browser.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        self.browser.currentRowChanged.connect(self.reset_previews)
        self.browser.viewport().installEventFilter(self)
        self.browser.itemDoubleClicked.connect(lambda i: QDesktopServices.openUrl(
            QUrl.fromLocalFile(str(self.paths[self.browser.row(i)]))))
        split.addWidget(self.browser)
        self.stage = QWidget()
        self.stage.setObjectName('stage')
        self.grid = QGridLayout(self.stage)
        self.views = [self.make_view() for _ in range(3)]
        self.originals = [self.make_view() for _ in range(3)]
        self.grid.addWidget(self.views[0][0], 0, 0)
        self.views[0][0].show()
        self.views[0][1].setText('Open or drop an image folder')
        self.layout_mode = None
        split.addWidget(self.stage)
        right = QSplitter(Qt.Orientation.Vertical)
        split.addWidget(right)
        stack = QWidget()
        panel = QVBoxLayout(stack)
        panel.setContentsMargins(0, 0, 0, 0)
        self.star = button('☆', self.favorite, hint='Add this design to favorites or remove it')
        self.star.setStyleSheet('color:#ffcc66;font-size:17px;padding:2px 7px')
        self.star.setFixedWidth(34)
        self.refine = button('Refine', lambda: self.generate_effects('refine'),
                             hint='Generate 12 small variations of the current effect')
        self.combine = button('Combine…', lambda: self.generate_effects('combine'),
                              hint='Mix this design with favorites, saved effects or presets')
        self.library_picker = LibraryPicker(self)
        browse = button('Browse…', lambda: self.generate_effects('All'), hint='Browse the effect library visually')
        browse.setFixedWidth(browse.sizeHint().width())
        self.library_picker.populate()
        self.previous_effect = button('', lambda: self.library_picker.step(-1), 'up', 'Previous effect (↑)')
        self.next_effect = button('', lambda: self.library_picker.step(1), 'down', 'Next effect (↓)')
        for control in (self.previous_effect, self.next_effect):
            control.setFixedWidth(28)
            control.setStyleSheet('padding: 5px 2px')
        panel.addWidget(row(self.star, self.library_picker, self.previous_effect, self.next_effect, browse))
        panel.addWidget(row(button('Variations', lambda: self.generate_effects('mutate'),
                         hint='Explore 12 variations of this design'), self.refine, self.combine))
        panel.addWidget(row(self.effect_label, self.name, button(
            'Generate name', self.generate_name, hint='Name this design from its colors and active layers')))
        self.count = QLabel()
        self.kind = QComboBox()
        self.kind.addItems(fx.KINDS)
        self.add_button = button('Add layer', self.add, 'add', 'Insert a layer above the selected one')
        self.add_button.setObjectName('addLayer')
        panel.addWidget(row(self.count, self.kind, self.add_button))
        self.list = QListWidget()
        self.list.setDragDropMode(QListWidget.DragDropMode.InternalMove)
        self.list.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.list.setMinimumHeight(80)
        self.list.currentRowChanged.connect(self.inspect)
        self.list.itemChanged.connect(self.visibility)
        self.list.model().rowsMoved.connect(self.moved)
        panel.addWidget(self.list)
        self.up_button = button('', lambda: self.move(-1), 'up', 'Move layer up')
        self.down_button = button('', lambda: self.move(1), 'down', 'Move layer down')
        self.copy_button = button('Copy', self.copy, hint='Copy layer (Ctrl+C)')
        self.paste_button = button('Paste', self.paste, hint='Paste layer (Ctrl+V)')
        self.delete_button = button('Delete', self.delete, 'delete', 'Delete selected layer (Delete)')
        self.delete_button.setObjectName('deleteLayer')
        panel.addWidget(row(self.up_button, self.down_button, self.copy_button,
                            self.paste_button, self.delete_button))
        for key, callback in [('Ctrl+C', self.copy), ('Ctrl+V', self.paste), ('Delete', self.delete)]:
            a = self.list.addAction(key)
            a.setShortcut(key)
            a.setShortcutContext(Qt.ShortcutContext.WidgetShortcut)
            a.triggered.connect(callback)
        right.addWidget(stack)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        right.addWidget(self.scroll)
        right.setMinimumWidth(335)
        right.setSizes([290, 530])
        split.setSizes([260, 790, 370])
        self.progress = QProgressBar()
        self.stop = button('Stop export', self.cancel)
        self.running = row(self.progress, self.stop)
        self.statusBar().addPermanentWidget(self.running)
        self.running.hide()
        self.setStyleSheet("""
            QMainWindow, QToolBar, QStatusBar, QWidget {background:#303033; color:#ececee}
            QToolBar {spacing:3px; padding:2px}
            QListWidget, QLineEdit, QComboBox, QSpinBox {background:#232326; padding:4px;
                selection-background-color:#225d9e; border:1px solid #49494e; border-radius:3px}
            QListWidget::item {padding:4px}
            QListWidget::item:selected, QMenu::item:selected {background:#205993}
            QWidget#stage, QWidget#stage QWidget {background:#18181b}
            QPushButton, QToolButton {background:#424247; padding:5px 8px; border-radius:4px}
            QToolButton {padding:5px 4px}
            QPushButton:hover, QToolButton:hover {background:#51515a}
            QPushButton#apply {background:#267553; font-weight:bold}
            QPushButton#apply:hover {background:#328761}
            QPushButton#addLayer {background:#245c99}
            QPushButton#addLayer:hover {background:#3174ba}
            QPushButton#deleteLayer:enabled {background:#71373e}
            QPushButton#deleteLayer:hover {background:#98424b}
            QPushButton:pressed, QToolButton:pressed {background:#235890}
            QPushButton:disabled, QToolButton:disabled, QPushButton#addLayer:disabled,
            QPushButton#apply:disabled {color:#929299; background:#39393e}
            QPushButton:focus, QToolButton:focus {border:1px solid #91c4ff}
            QSplitter::handle {background:#242426}
            QSlider::sub-page:horizontal {background:#3275b9}
            QSlider::groove:horizontal {height:5px; background:#171719}
            QSlider::handle:horizontal {width:13px; margin:-5px 0; background:#eee; border-radius:6px}
        """)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        compact = self.width() < self.toolbar.sizeHint().width() + self.output_actions.sizeHint().width() + 225
        if compact != self.compact:
            self.compact = compact
            self.top.removeWidget(self.toolbar)
            self.top.removeWidget(self.output_path)
            self.top.removeWidget(self.output_actions)
            if compact:
                self.top.addWidget(self.toolbar, 0, 0, 1, 3)
                self.top.addWidget(self.output_path, 1, 0, 1, 2)
                self.top.addWidget(self.output_actions, 1, 2)
            else:
                self.top.addWidget(self.toolbar, 0, 0)
                self.top.addWidget(self.output_path, 0, 1)
                self.top.addWidget(self.output_actions, 0, 2)

    def make_view(self):
        frame = QWidget(self.stage)
        column = QVBoxLayout(frame)
        column.setContentsMargins(0, 0, 0, 0)
        picture, caption = QLabel(), QLabel()
        for label in (picture, caption):
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            label.setTextFormat(Qt.TextFormat.PlainText)
        picture.setWordWrap(True)
        picture.installEventFilter(self)
        picture.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        caption.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        column.addWidget(picture, 1)
        column.addWidget(caption)
        frame.hide()
        return frame, picture, caption

    def arrange_previews(self, n, compare):
        if self.layout_mode == (n, compare):
            return
        self.layout_mode = (n, compare)
        for view in self.views + self.originals:
            frame, picture, caption = view
            self.grid.removeWidget(frame)
            frame.hide()
            picture.original_pixmap = None
            picture.clear()
            caption.setToolTip('')
            caption.clear()
            color = '#96d4ff' if view in self.views else '#ececee'
            caption.setStyleSheet(f'color: {color}; font-weight: bold; padding: 2px' if compare else '')
        for i in range(max(1, n)):
            if compare:
                self.grid.addWidget(self.originals[i][0], 0, i)
                self.originals[i][0].show()
            self.grid.addWidget(self.views[i][0], int(compare and n > 1),
                                i + int(compare and n == 1))
            self.views[i][0].show()

    def reset_previews(self):
        start = self.browser.currentRow()
        count = min(len(self.paths), 3 if self.triple.isChecked() else 1)
        self.preview_rows = [(start+i) % len(self.paths) for i in range(count)] if start >= 0 else []
        self.schedule()

    def toggle_preview(self, index):
        if index in self.preview_rows:
            self.preview_rows.remove(index)
            if self.browser.currentRow() in self.preview_rows:
                self.schedule()
                return
        else:
            self.preview_rows = (self.preview_rows + [index])[-3:]
        # Keep the sampler on a displayed image without resetting to consecutive rows.
        if self.preview_rows:
            self.browser.blockSignals(True)
            self.browser.setCurrentRow(self.preview_rows[-1], QItemSelectionModel.SelectionFlag.NoUpdate)
            self.browser.blockSignals(False)
        self.schedule()

    def choose_folder(self):
        path = QFileDialog.getExistingDirectory(self, 'Open images', str(self.source or Path.home()))
        if path:
            self.open(Path(path))

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event):
        path = event.mimeData().urls()[0].toLocalFile()
        if path:
            self.open(Path(path))
            event.acceptProposedAction()

    def open(self, path):
        path = path.resolve()
        folder = path.parent if path.is_file() else path
        try:
            paths = batch_export.images(folder)
        except OSError as exc:
            QMessageBox.warning(self, 'Open folder', str(exc))
            return
        for job in self.icons:
            job.cancel()
        self.icons.clear()
        self.source, self.paths, self.manual = folder, paths, None
        self.apply.setEnabled(bool(paths) and not self.batch)
        self.setWindowTitle(f'Image Effect Designer  —  {folder}')
        self.output()
        self.preview_rows = []
        self.browser.clear()
        placeholder = QPixmap(108, 100)
        placeholder.fill(QColor('#303033'))
        icon = QIcon(placeholder)
        for p in paths:
            item = QListWidgetItem(icon, p.name)
            item.setToolTip(p.name)
            self.browser.addItem(item)
        self.next_icon = 0
        self.browser.setCurrentRow(paths.index(path) if path in paths else 0)
        self.schedule()
        self.statusBar().showMessage(f'{len(paths)} images in {folder}')

    def destination(self, auto=False):
        if auto:
            self.manual = None
        else:
            path = QFileDialog.getExistingDirectory(self, 'Output folder', self.target.text())
            if not path:
                return
            self.manual = Path(path)
        self.output()

    def edit_output(self, text):
        self.manual = text
        self.target.setToolTip(text)

    def output_folder(self):
        text = self.target.text().strip()
        if not text:
            raise ValueError('Enter an output folder or choose Auto path.')
        folder = Path(text).expanduser()
        if not folder.is_absolute() and self.source:
            folder = self.source.parent / folder
        if not folder.parent.is_dir():
            raise ValueError(f'Parent folder does not exist or is not a directory: {folder.parent}')
        if folder.exists() and not folder.is_dir():
            raise ValueError(f'Output path is a file: {folder}')
        return folder

    def check_output(self):
        try:
            path = self.output_folder()
        except (ValueError, OSError, RuntimeError) as exc:
            self.statusBar().showMessage(str(exc))
        else:
            self.statusBar().showMessage(f'Output folder: {path}', 5000)

    def output(self):
        name = re.sub(r'[\\/:*?"<>|\x00-\x1f]', '_', self.effect['name'].strip()) or 'Effect'
        path = self.manual if self.manual is not None else (self.source and self.source.parent / f'{self.source.name}_{name}')
        self.target.setText(str(path or ''))
        self.target.end(False)
        self.target.setToolTip(self.target.text())

    def step(self, delta):
        if self.paths:
            self.browser.setCurrentRow((self.browser.currentRow()+delta) % len(self.paths))

    def eventFilter(self, obj, event):
        if (event.type() == QEvent.Type.MouseButtonPress and obj is self.browser.viewport()
                and event.button() == Qt.MouseButton.LeftButton and self.triple.isChecked()):
            index = self.browser.indexAt(event.pos()).row()
            if index >= 0:
                if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
                    self.toggle_preview(index)
                    return True
                if index == self.browser.currentRow():
                    self.reset_previews()
        if event.type() == QEvent.Type.Resize and getattr(obj, 'original_pixmap', None):
            self.fit(obj)
        return super().eventFilter(obj, event)

    def fit(self, label):
        label.setPixmap(label.original_pixmap.scaled(label.size(),
            Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))

    def schedule(self):
        for job, *_ in self.jobs:
            job.cancel()
        self.jobs.clear()
        self.refresh.start(60)

    def start_preview(self):
        if self.jobs:
            self.refresh.start(40)
            return
        n = len(self.preview_rows)
        compare = self.before.isChecked() and n > 0
        self.arrange_previews(n, compare)
        self.browser.clearSelection()
        if not n:
            message = 'No images found' if self.source else 'Open or drop an image folder'
            if self.paths:
                message = 'Ctrl-click a thumbnail to add a preview'
            self.views[0][1].setText(message)
            return
        for i, index in enumerate(self.preview_rows):
            self.browser.selectionModel().select(self.browser.model().index(index, 0),
                                                 QItemSelectionModel.SelectionFlag.Select)
            path = self.paths[index]
            views = [self.views[i], self.originals[i]] if compare else [self.views[i]]
            for (_, label, caption), title in zip(views, ('With effect', 'Original')):
                if caption.toolTip() != str(path):
                    label.original_pixmap = None
                    label.setText('Loading…')
                caption.setToolTip(str(path))
                caption.setText(title if compare else f'{index+1} / {len(self.paths)}    {path.name}')
            job = self.pool.submit(preview, path, 1200 if n == 1 else 900, deepcopy(self.layers))
            self.jobs.append((job, self.views[i][1], self.originals[i][1] if compare else None))

    def poll(self):
        for job in list(self.icons):
            if job.done():
                i = self.icons.pop(job)
                try:
                    self.browser.item(i).setIcon(QIcon(pixmap(job.result())))
                except Exception as exc:
                    self.browser.item(i).setToolTip(str(exc))
        while len(self.icons) < 10 and getattr(self, 'next_icon', 0) < len(self.paths):
            i = self.next_icon
            self.icons[self.thumbs.submit(thumbnail, self.paths[i])] = i
            self.next_icon += 1
        for entry in self.jobs.copy():
            job, label, original = entry
            if job.done():
                self.jobs.remove(entry)
                try:
                    source, result = job.result()
                    if original is not None:
                        if self.layout_mode == (1, True):
                            position = (1, 0) if source.width > source.height else (0, 1)
                            if self.grid.itemAtPosition(*position) is None:
                                frame = self.views[0][0]
                                self.grid.removeWidget(frame)
                                self.grid.addWidget(frame, *position)
                                self.grid.activate()
                        original.original_pixmap = pixmap(source)
                        self.fit(original)
                    label.original_pixmap = pixmap(result)
                    self.fit(label)
                except Exception as exc:
                    for view in (original, label):
                        if view is not None:
                            view.original_pixmap = None
                            view.setText(str(exc))
        if self.batch:
            self.advance()

    def checkpoint(self, key=None):
        if key is None or key != self.merge_key or not self.merge.isActive():
            self.history.append((deepcopy(self.effect), self.list.currentRow()))
            self.history = self.history[-30:]
        self.merge_key = key
        self.merge.start(550)
        self.future.clear()
        self.undo.setEnabled(True)
        self.redo.setEnabled(False)
        self.autosave.start(1200)

    def travel(self, source, dest):
        if source:
            dest.append((self.effect, self.list.currentRow()))
            self.effect, index = source.pop()
            self.library_picker.sync()
            self.merge.stop()
            self.rebuild(index)
            self.autosave.start(1200)

    def generate_effects(self, mode='random'):
        if mode in ('mutate', 'refine', 'combine') and not any(not p['locked'] for p in self.layers):
            self.statusBar().showMessage('Add or unlock a layer to explore variations.', 5000)
            return
        gallery = Generator(self, mode)
        if gallery.exec():
            stored = any(gallery.result_effect in items for items in
                         self.library.collections(self.recent).values())
            self.replace(gallery.result_effect, saved=stored, confirmed=True)
        self.update_star()
        self.library_picker.populate()
        gallery.deleteLater()

    def generate_name(self):
        if self.autosave.isActive():
            self.remember()
        base = recipes.describe(self.layers)
        used = {e['name'] for group in self.library.collections(self.recent).values() for e in group}
        used.add(self.effect['name'])
        name, suffix = base, 2
        while name in used:
            name = f'{base}_{suffix}'
            suffix += 1
        self.merge.stop()
        self.rename(name)
        self.merge.stop()
        self.name.setText(name)

    def rename(self, value):
        self.checkpoint('name')
        self.effect['name'] = value
        if self.library_picker.active == -1:
            self.library_picker.sync()
        self.update_star()
        self.output()

    @property
    def layers(self):
        return self.effect['layers']

    def title(self, index):
        p = self.layers[index]
        style = {'Pattern': 'pattern', 'Noise': 'noise', 'Artifacts and Distortions': 'artifact'}
        title = p[style.get(p['kind'], 'kind')]
        if p['locked']:
            title = '[Locked] ' + (p['name'] or title)
        else:
            title = p['name'] or title
        return f"{title}   ·   {p['blend']}   ·   {p['opacity']}%"

    def rebuild(self, index):
        self.undo.setEnabled(bool(self.history))
        self.redo.setEnabled(bool(self.future))
        self.name.setText(self.effect['name'])
        self.output()
        self.update_star()
        self.count.setText(f'Layers  {len(self.layers)}/{fx.MAX_LAYERS}')
        self.list.blockSignals(True)
        self.list.clear()
        for i, p in enumerate(self.layers):
            item = QListWidgetItem(self.title(i))
            item.setCheckState(CHECKED if p['visible'] else Qt.CheckState.Unchecked)
            item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsDropEnabled)
            self.list.addItem(item)
        self.list.setCurrentRow(min(max(index, 0), len(self.layers)-1))
        self.list.blockSignals(False)
        self.inspect()
        self.schedule()

    def visibility(self, item):
        index = self.list.row(item)
        if index >= 0:
            self.change(index, 'visible', item.checkState() == CHECKED)

    def change(self, index, key, value):
        if index < 0 or index >= len(self.layers) or self.layers[index][key] == value:
            return
        self.checkpoint((index, key) if key in fx.RANGES or key == 'name' else None)
        self.layers[index][key] = value
        self.update_star()
        self.list.item(index).setText(self.title(index))
        if key in ('source', 'mask', 'path', 'kind', 'pattern', 'lut', 'cube', 'artifact'):
            self.inspect()
        if key == 'name':
            return
        if key in fx.RANGES:
            if not self.refresh.isActive():
                self.refresh.start(65)
        else:
            self.schedule()

    def add(self):
        p = fx.layer(self.kind.currentText())
        if p['kind'] == 'Image':
            p['path'] = self.pick_image()
            if not p['path']:
                return
        self.insert(p)

    def insert(self, p):
        if len(self.layers) >= fx.MAX_LAYERS:
            self.statusBar().showMessage(f'Layer limit reached ({fx.MAX_LAYERS})')
            return
        self.checkpoint()
        i = max(0, self.list.currentRow())
        self.layers.insert(i, p.copy())
        self.rebuild(i)

    def copy(self):
        if self.list.currentRow() >= 0:
            self.clipboard = self.layers[self.list.currentRow()].copy()
            self.update_layer_buttons()
            self.statusBar().showMessage('Layer copied', 2000)

    def paste(self):
        if self.clipboard:
            self.insert(self.clipboard)

    def delete(self):
        i = self.list.currentRow()
        if i >= 0:
            self.checkpoint()
            self.layers.pop(i)
            self.rebuild(i)

    def move(self, delta):
        i = self.list.currentRow()
        if i >= 0 and 0 <= i+delta < len(self.layers):
            self.checkpoint()
            self.layers.insert(i+delta, self.layers.pop(i))
            self.rebuild(i+delta)

    def moved(self, parent, first, last, target, dest):
        self.checkpoint()
        self.layers.insert(dest-int(dest > first), self.layers.pop(first))
        self.update_star()
        QTimer.singleShot(0, self.inspect)
        self.schedule()

    def pick_image(self):
        return QFileDialog.getOpenFileName(self, 'Custom image', str(self.source or Path.home()),
            'Images ('+' '.join('*'+s for s in sorted(fx.EXTENSIONS))+');;All files (*)')[0]

    def pattern_icon(self, style):
        if style not in self.pattern_icons:
            base = fx.Image.new('RGBA', (144, 72), '#252529')
            width = 22 if style in ('Honeycomb', 'Triangle grid', 'Grid', 'Crosses') else 38
            layer = dict(fx.layer('Pattern'), pattern=style, angle=0, spacing=200,
                         width=width, opacity=100, color='#f5c282')
            if style == 'Halftone':
                base = fx.Image.linear_gradient('L').rotate(90).resize(base.size).convert('RGBA')
                layer.update(width=90, color='#252529')
            self.pattern_icons[style] = QIcon(pixmap(fx.render(base, [layer])))
        return self.pattern_icons[style]

    def update_layer_buttons(self):
        i = self.list.currentRow()
        room = len(self.layers) < fx.MAX_LAYERS
        self.add_button.setEnabled(room)
        self.up_button.setEnabled(i > 0)
        self.down_button.setEnabled(0 <= i < len(self.layers)-1)
        self.copy_button.setEnabled(i >= 0)
        self.paste_button.setEnabled(room and self.clipboard is not None)
        self.delete_button.setEnabled(i >= 0)

    def inspect(self):
        self.update_layer_buttons()
        old = self.scroll.takeWidget()
        if old:
            old.deleteLater()
        box = QWidget()
        form = QFormLayout(box)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        self.scroll.setWidget(box)
        index = self.list.currentRow()
        if index < 0:
            form.addRow(QLabel('Add a layer to start editing.'))
            return
        p = self.layers[index]

        def edit(key, value):
            self.change(index, key, value)

        def choice(label, key, values):
            combo = QComboBox()
            combo.setObjectName(key)
            if key == 'pattern':
                combo.setIconSize(QSize(48, 24))
                for style in values:
                    combo.addItem(self.pattern_icon(style), style)
            else:
                combo.addItems(values)
            combo.setCurrentText(p[key])

            def selected(value):
                edit(key, value)
                # Some choices rebuild the inspector.
                current = self.scroll.widget().findChild(QComboBox, key)
                if current is not None:
                    current.setFocus(Qt.FocusReason.OtherFocusReason)
                    self.scroll.ensureWidgetVisible(current)

            combo.currentTextChanged.connect(selected)
            form.addRow(label, combo)

        def slider(key, label=None):
            bar, number = QSlider(H), QSpinBox()
            for widget in (bar, number):
                widget.setRange(*fx.RANGES[key])
                widget.setValue(p[key])
            number.setKeyboardTracking(False)
            bar.valueChanged.connect(number.setValue)
            bar.sliderPressed.connect(self.merge.stop)
            bar.sliderReleased.connect(self.merge.stop)
            number.valueChanged.connect(bar.setValue)
            number.valueChanged.connect(lambda value: edit(key, value))
            controls = row(bar, number)
            form.addRow(label or key.title(), controls)
            return controls

        def sample_preview():
            labels = [picture for _, picture, _ in self.views + self.originals
                      if picture.isVisible() and not picture.pixmap().isNull()]
            if not labels:
                self.statusBar().showMessage('Open a folder and wait for a preview before picking a color.', 3500)
                return None
            return PreviewSampler(self, labels).run()

        def color(key, label):
            swatch = QPushButton()

            def update():
                ink = 'black' if QColor(p[key]).lightness() > 140 else 'white'
                swatch.setStyleSheet(f'background:{p[key]};color:{ink}')
                swatch.setText(p[key].upper()+'   …')

            def choose():
                initial = p[key]
                dialog = ColorPicker(QColor(initial), can_sample=bool(self.preview_rows),
                                     stylesheet=self.styleSheet())
                dialog.setScreen(self.screen())
                dialog.setWindowTitle(label)
                dialog.adjustSize()
                area = self.screen().availableGeometry()
                dialog.move(min(area.right(), self.frameGeometry().right())-dialog.width()-12,
                            max(area.top()+30, self.frameGeometry().center().y()-dialog.height()//2))

                def show_color(value):
                    p[key] = value.name()
                    update()
                    if not self.refresh.isActive():
                        self.refresh.start(55)

                dialog.currentColorChanged.connect(show_color)
                if self.autosave.isActive():
                    self.remember()
                # Temporarily release modality so the same previews can receive clicks.
                accepted = dialog.exec()
                while accepted == ColorPicker.PICK_PREVIEW:
                    value = sample_preview()
                    if value is not None:
                        dialog.select(value)
                    accepted = dialog.exec()
                p[key] = initial
                if accepted:
                    edit(key, dialog.currentColor().name())
                update()
                self.schedule()
                dialog.deleteLater()

            def pick():
                value = sample_preview()
                if value is not None:
                    remember_color(value.name())
                    edit(key, value.name())
                    update()

            update()
            swatch.setAccessibleName(f'Choose {label}')
            swatch.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            swatch.clicked.connect(choose)
            dropper = dropper_button(label)
            dropper.setObjectName('pick_' + key)
            dropper.clicked.connect(pick)
            form.addRow(label, row(swatch, dropper))

        name = QLineEdit(p['name'])
        name.setPlaceholderText(p['kind'])
        name.textEdited.connect(lambda value: edit('name', value))
        lock = QCheckBox('Lock')
        lock.setToolTip('Preserve this layer during generation and variations. Manual editing stays available.')
        lock.setChecked(p['locked'])
        lock.toggled.connect(lambda checked: edit('locked', checked))
        form.addRow('Layer', row(name, lock))
        choice('Effect', 'kind', fx.KINDS)
        if p['kind'] == 'Pattern':
            choice('Style', 'pattern', fx.PATTERNS)
        elif p['kind'] == 'Noise':
            choice('Style', 'noise', spatial.NOISE)
        elif p['kind'] == 'Artifacts and Distortions':
            choice('Style', 'artifact', spatial.ARTIFACTS)
        choice('Input', 'source', fx.INPUTS)
        if p['source'] == 'Custom image':
            def browse():
                path = self.pick_image()
                if path:
                    edit('path', path)
            select = button((Path(p['path']).name or 'Choose image')[:24]+'…', browse)
            select.setToolTip(p['path'])
            form.addRow('File', select)
        choice('Blend', 'blend', fx.BLENDS)
        slider('opacity', 'Opacity %')
        choice('Mask', 'mask', fx.MASKS)
        if p['mask'] != 'All':
            if p['mask'] == 'Near color':
                color('sample', 'Match')
            if p['mask'] in ('Near color', 'Saturated', 'Muted', 'Edges'):
                slider('tolerance', 'Threshold %')
            if p['mask'] == 'Luminance range':
                slider('low', 'Low %')
                slider('high', 'High %')
            slider('feather', 'Feather %')
        invert = QCheckBox('Invert mask')
        invert.setChecked(p['invert'])
        invert.toggled.connect(lambda value: edit('invert', value))
        form.addRow('', invert)
        kind = p['kind']
        if kind == 'Adjust':
            for key in ('brightness', 'contrast', 'saturation', 'hue', 'warmth'):
                slider(key)
        elif kind in ('Blur', 'Sharpen'):
            slider('radius')
        elif kind == 'RGB Curves':
            form.addRow(CurveEditor(p, edit, self.merge))
        elif kind == 'Color Balance':
            for group, fields in photo.BALANCE.items():
                form.addRow(QLabel(f'<b>{group}</b>'))
                for field, title in zip(fields, photo.CHANNELS[1:]):
                    slider(field, title)
        elif kind == 'Gradient Map':
            color('color', 'Shadows')
            color('second', 'Midtones')
            color('third', 'Highlights')
            slider('midpoint', 'Midpoint %')
        elif kind == 'Selective Color':
            color('color', 'Replace')
            color('second', 'With')
            if p['mask'] not in ('Near color', 'Saturated', 'Muted', 'Edges'):
                slider('tolerance', 'Range %')
            if p['mask'] == 'All':
                slider('feather', 'Feather %')
        elif kind == 'LUT':
            choice('Table', 'lut', photo.LUTS)
            if p['lut'] == 'Custom .cube':
                def choose_cube():
                    path, _ = QFileDialog.getOpenFileName(self, '3D LUT', '', 'Cube (*.cube *.CUBE)')
                    if path:
                        try:
                            photo.cube_filter(path)
                            edit('cube', path)
                        except Exception as exc:
                            QMessageBox.warning(self, 'Load LUT', str(exc))
                form.addRow('File', button((Path(p['cube']).name or 'Choose LUT')[:24]+'…', choose_cube))
        elif kind == 'Transform':
            flips = []
            for key, label in [('flip_x', 'Horizontal'), ('flip_y', 'Vertical')]:
                check = QCheckBox(label)
                check.setObjectName(key)
                check.setChecked(p[key])
                check.toggled.connect(lambda checked, field=key: edit(field, checked))
                flips.append(check)
            form.addRow('Flip', row(*flips))
            slider('rotation', 'Rotate °')
            slider('offset_x', 'Offset X %')
            slider('offset_y', 'Offset Y %')
            choice('Edges', 'edge', spatial.EDGES)
        elif kind == 'Artifacts and Distortions':
            mode = p['artifact']
            if mode == 'JPEG compression':
                slider('quality', 'JPEG quality')
            if mode not in ('JPEG compression', 'Swirl', 'Lens distortion'):
                slider('scale', 'Size')
            if mode in spatial.DISTORTIONS:
                slider('distortion', 'Strength %')
                choice('Edges', 'edge', spatial.EDGES)
        elif kind in ('Noise', 'Film Grain', 'Texture Overlay'):
            if kind == 'Texture Overlay':
                choice('Texture', 'texture', photo.TEXTURES)
            slider('amount')
            slider('grain_size', 'Size')
        elif kind == 'Posterize':
            slider('levels')
        elif kind in ('Bloom', 'Edge Glow', 'Light Leaks', 'Chromatic Aberration'):
            if kind in ('Light Leaks', 'Edge Glow'):
                color('color', 'Color')
            slider('amount')
            if kind in ('Bloom', 'Edge Glow'):
                slider('threshold')
                slider('radius')
            else:
                slider('angle', 'Angle °')
            if kind == 'Light Leaks':
                slider('width', 'Spread %')
        elif kind != 'Image':
            color('color', 'Color')
            if kind == 'Gradient':
                color('second', 'End color')
            if kind == 'Pattern':
                slider('spacing')
                if p['pattern'] != 'Checkerboard':
                    slider('width', 'Width %')
                if p['pattern'] != 'Rings':
                    slider('angle', 'Angle °')
            elif kind == 'Vignette':
                slider('width', 'Start %')
                if p['mask'] == 'All':
                    slider('feather', 'Feather %')
            elif kind == 'Gradient':
                slider('angle', 'Angle °')

        if fx.uses_seed(p):
            fixed = slider('seed')
            randomize = QCheckBox('Random seed per image')
            randomize.setObjectName('random_seed')
            randomize.setToolTip('Each exported image gets a fresh seed. Previews stay steady while editing.')
            randomize.setChecked(p['random_seed'])
            fixed.setDisabled(p['random_seed'])
            randomize.toggled.connect(fixed.setDisabled)
            randomize.toggled.connect(lambda checked: edit('random_seed', checked))
            form.addRow('', randomize)

    def remember(self):
        self.autosave.stop()
        e = self.effect
        if not e['name'].strip():
            return
        self.recent = [deepcopy(e)] + [r for r in self.recent if r['name'] != e['name']][:19]
        try:
            self.config.parent.mkdir(parents=True, exist_ok=True)
            fx.write_json(self.config, self.recent)
        except OSError as exc:
            self.statusBar().showMessage(f'Cannot save recent effects: {exc}')

    def update_star(self):
        self.star.setText('★' if self.effect in self.library.favorites else '☆')
        self.effect_label.setText('Effect *' if self.unsaved() else 'Effect')

    def favorite(self):
        try:
            self.library.toggle(self.effect)
            self.library_picker.populate()
            self.update_star()
        except OSError as exc:
            QMessageBox.warning(self, 'Save favorites', str(exc))

    def unsaved(self):
        return (self.effect != self.clean_effect and self.effect not in self.library.favorites
                and self.effect not in self.library.files.values())

    def confirm_switch(self, effect, parent=None):
        if self.effect == effect or not self.unsaved():
            return True
        buttons = QMessageBox.StandardButton
        answer = QMessageBox.question(
            parent or self, 'Unsaved effect',
            f"Save changes to “{self.effect['name'] or 'Untitled'}” before switching effects?",
            buttons.Save | buttons.Discard | buttons.Cancel, buttons.Save)
        if answer == buttons.Save:
            return self.save(parent)
        return answer == buttons.Discard

    def remember_file(self, path, effect):
        self.remember_folder(path)
        try:
            self.library.remember(path, effect)
            self.library_picker.populate()
        except OSError as exc:
            self.statusBar().showMessage(f'Cannot update the effect library: {exc}')

    def replace(self, effect, *, saved=True, confirmed=False):
        if not confirmed and not self.confirm_switch(effect):
            return False
        if self.effect == effect:
            return True
        if self.autosave.isActive():
            self.remember()
        self.checkpoint()
        self.effect = effect
        self.library_picker.sync()
        self.clean_effect = deepcopy(effect) if saved else None
        self.rebuild(0)
        return True

    def effect_folder(self):
        folder = self.settings.value('effectFolder', '')
        return folder if folder and Path(folder).is_dir() else ''

    def remember_folder(self, path):
        self.settings.setValue('effectFolder', str(Path(path).absolute().parent))
        self.settings.sync()

    def save(self, parent=None):
        path, _ = QFileDialog.getSaveFileName(parent or self, 'Save effect',
            str(Path(self.effect_folder()) / (Path(self.effect['name']).name+'.json')), 'Effects (*.json)')
        if path:
            try:
                fx.write_json(Path(path), self.effect)
                self.remember_file(path, self.effect)
                self.remember()
                self.clean_effect = deepcopy(self.effect)
                self.update_star()
                return True
            except OSError as exc:
                QMessageBox.warning(parent or self, 'Save failed', str(exc))
        return False

    def import_file(self):
        path, _ = QFileDialog.getOpenFileName(self, 'Import effect', self.effect_folder(), 'Effects (*.json)')
        if path:
            try:
                if self.replace(batch_export.load_effect(Path(path))):
                    self.remember_file(path, self.effect)
                    self.update_star()
            except Exception as exc:
                QMessageBox.warning(self, 'Import failed', str(exc))

    def run_batch(self):
        if not self.paths:
            self.statusBar().showMessage('Open a folder with images first.')
            return
        try:
            self.batch = batch_export.Batch(self.paths, self.output_folder(), self.layers)
        except Exception as exc:
            QMessageBox.warning(self, 'Cannot start batch', str(exc))
            return
        self.remember()
        self.apply.setEnabled(False)
        self.progress.setRange(0, self.batch.total)
        self.progress.setValue(0)
        self.running.show()
        self.statusBar().showMessage(f'Exporting with {self.batch.workers} worker(s)…')
        self.advance()

    def cancel(self):
        self.batch.stop.set()
        self.statusBar().showMessage('Finishing active files…')

    def advance(self):
        batch = self.batch
        self.progress.setValue(batch.completed)
        if not batch.finished():
            return
        self.batch = None
        self.running.hide()
        self.apply.setEnabled(bool(self.paths))
        prefix = 'Cancelled. ' if batch.stop.is_set() else ''
        msg = f'{prefix}Saved {batch.saved} images to {batch.folder}'
        self.statusBar().showMessage(msg)
        if batch.errors:
            QMessageBox.warning(self, f'{len(batch.errors)} files failed',
                                msg+'\n'+'\n'.join(batch.errors[:12]))

    def closeEvent(self, event):
        if self.batch:
            self.statusBar().showMessage('Wait for the export to finish or click Stop export before closing.')
            event.ignore()
            return
        if self.autosave.isActive():
            self.remember()
        self.poller.stop()
        self.refresh.stop()
        for pool in (self.pool, self.thumbs):
            pool.shutdown(wait=False, cancel_futures=True)
        event.accept()


def main(args):
    app = QApplication(sys.argv)
    app.setApplicationName('ImageEffectDesigner')
    app.setStyle('Fusion')
    window = Designer()
    if args.path:
        window.open(args.path)
    window.show()
    sys.exit(app.exec())


if __name__ == '__main__':
    main(args)
