"""Explore and compare editable effects without changing the editor until Apply."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from pathlib import Path
import secrets

from PyQt6.QtCore import Qt, QTimer, QEvent
from PyQt6.QtGui import QImage, QPixmap, QShortcut, QKeySequence
from PyQt6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QFileDialog, QFormLayout, QGridLayout, QHBoxLayout,
    QLabel, QMenu, QMessageBox, QPushButton, QScrollArea, QSizePolicy, QSlider, QSpinBox,
    QVBoxLayout, QWidget,
)

import batch_export
import effects as fx
import recipes


def button(text, action, tip=''):
    control = QPushButton(text)
    control.setAutoDefault(False)
    control.clicked.connect(lambda: action())
    control.setToolTip(tip)
    return control


def line(*items):
    row = QHBoxLayout()
    for item in items:
        row.addWidget(item)
    return row


def combo(items):
    control = QComboBox()
    control.addItems(items)
    return control


def pixmap(im):
    return QPixmap.fromImage(QImage(im.tobytes(), *im.size, QImage.Format.Format_RGBA8888))


class Card(QWidget):
    def __init__(self, gallery, index):
        super().__init__()
        self.index = index
        self.setObjectName('card')
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(5, 5, 5, 5)
        self.image = QLabel()
        self.image.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.image.setWordWrap(True)
        self.image.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        self.image.setCursor(Qt.CursorShape.PointingHandCursor)
        self.image.setToolTip('Click to select. Ctrl-click to enlarge or return to the grid.')
        def click(event):
            if event.button() == Qt.MouseButton.LeftButton:
                if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
                    gallery.zoom(index)
                else:
                    self.check.toggle()
        self.image.mousePressEvent = click
        self.check = QCheckBox()
        self.check.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.check.toggled.connect(lambda on: gallery.toggle(index, on))
        self.star = button('☆', lambda: gallery.favorite(index), 'Keep or remove this favorite')
        self.star.setFixedWidth(30)
        self.star.setStyleSheet('color:#ffcc66;font-size:17px;padding:1px')
        for widget in (self, self.image, self.check, self.star):
            widget.installEventFilter(gallery)
        layout.addWidget(self.image, 1)
        layout.addLayout(line(self.check, self.star))
        self.preview = None
        self.caption = ''
        self.hide()

    def fit(self):
        metrics = self.check.fontMetrics()
        self.check.setText(metrics.elidedText(self.caption, Qt.TextElideMode.ElideRight,
                                              max(0, self.check.width()-21)))
        if self.preview:
            self.image.setPixmap(self.preview.scaled(self.image.size(),
                Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fit()


class Generator(QDialog):
    def __init__(self, editor, mode='random'):
        super().__init__(editor)
        self.editor = editor
        self.setWindowTitle('Generate effects')
        screen = editor.screen().availableGeometry()
        self.resize(min(1300, screen.width()-40), min(850, screen.height()-70))
        self.base = deepcopy(editor.effect)
        self.picks = []
        self.items = []
        self.start = 0
        self.collection = ''
        self.wheel_delta = 0
        self.effects = []
        self.previous = []
        self.result_effect = None
        self.reference = None
        self.reference_name = ''
        self.pool = ThreadPoolExecutor(3)
        self.jobs = {}
        self.favorites = editor.library.favorites
        self.zoom_index = None
        self.large_source = None
        self.large_job = None
        self.for_combination = mode == 'combine'
        self.setStyleSheet('''
            QWidget#card {background:#242426; border:2px solid #414147; border-radius:7px}
            QWidget#card[chosen="true"] {border:2px solid #64b3ff}
            QWidget#card QLabel, QWidget#card QCheckBox {background:#242426}
            QLabel#heading {color:#9dd2ff; font-weight:bold; padding-top:5px}
            QPushButton#primary {background:#275e9e; font-weight:bold; padding:8px}
            QPushButton#primary:hover {background:#3274bb}
        ''')
        root = QHBoxLayout(self)
        side = QScrollArea()
        side.setWidgetResizable(True)
        side.setFixedWidth(295)
        body = QWidget()
        side.setWidget(body)
        controls = QVBoxLayout(body)
        root.addWidget(side)
        main = QVBoxLayout()
        root.addLayout(main, 1)

        def heading(text):
            title = QLabel(text)
            title.setObjectName('heading')
            controls.addWidget(title)

        def check(text, state=False, tip=''):
            control = QCheckBox(text)
            control.setChecked(state)
            control.setToolTip(tip)
            controls.addWidget(control)
            return control

        heading('Random effects')
        form = QFormLayout()
        controls.addLayout(form)
        self.style = combo(['Mixed', *recipes.STYLES])
        self.palette = combo(['Automatic', *recipes.PALETTES])
        form.addRow('Style', self.style)
        form.addRow('Palette', self.palette)
        self.count = QSpinBox()
        self.count.setRange(1, 12)
        self.count.setValue(6)
        self.count.setToolTip('Target stack size. Locks and protection layers take priority.')
        self.style.setToolTip('Mixed chooses a style separately for every tile.')
        form.addRow('Layers', self.count)
        self.sliders = {}
        for key, initial in [('Intensity', 75), ('Creativity', 55)]:
            slider = QSlider(Qt.Orientation.Horizontal)
            slider.setRange(1, 100)
            slider.setValue(initial)
            value = QLabel(f'{initial}%')
            value.setFixedWidth(42)
            slider.valueChanged.connect(lambda n, out=value: out.setText(f'{n}%'))
            self.sliders[key] = slider
            form.addRow(key, line(slider, value))
        self.seed = QSpinBox()
        self.seed.setRange(0, 999999999)
        self.seed.setValue(secrets.randbelow(900000000))
        self.pin = QCheckBox('Pin')
        self.pin.setToolTip('Reuse this seed for the next generation. Editing the seed pins it.')
        self.seed.valueChanged.connect(lambda: self.pin.setChecked(True))
        form.addRow('Seed', line(self.seed, self.pin))
        self.allow = {key: check('Allow '+key, True) for key in ('patterns', 'gradients', 'blur')}
        self.skin = check('Preserve skin tones', tip='Restore original color in warm skin-like areas.')
        self.detail = check('Preserve fine detail', tip='Restore original edge luminance throughout the image.')
        self.random_button = button('Generate 12', self.generate)
        self.random_button.setObjectName('primary')
        controls.addWidget(self.random_button)
        controls.addWidget(button('Surprise me', self.surprise, 'Mix styles with high creativity'))
        heading('Reference image')
        self.ref_image = QLabel('Choose one image to estimate its look')
        self.ref_image.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.ref_image.setWordWrap(True)
        self.ref_image.setFixedHeight(78)
        controls.addWidget(self.ref_image)
        self.swatches = [QLabel() for _ in range(3)]
        controls.addLayout(line(*self.swatches))
        self.match = button('Extract style', self.extract)
        self.match.setEnabled(False)
        controls.addLayout(line(button('Choose…', self.open_reference), self.match))
        heading('Keep during variations')
        self.locks = {key: check(key) for key in [*recipes.LOCK_GROUPS, 'Layer order']}
        note = QLabel('Lock individual layers in the editor. The first selected effect supplies locked settings.')
        note.setWordWrap(True)
        controls.addWidget(note)
        controls.addStretch()

        self.images = QComboBox()
        self.images.setMinimumWidth(85)
        self.images.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.paths = [editor.paths[i] for i in editor.preview_rows]
        for path in self.paths:
            self.images.addItem(path.name)
        if not self.paths:
            self.images.addItem('No preview selected')
        self.source = None
        self.images.currentIndexChanged.connect(self.load_source)
        self.compare = QCheckBox('Original')
        self.compare.toggled.connect(self.render_all)
        self.back = button('Back', self.go_back)
        self.back.setEnabled(False)
        self.library_button = QPushButton('Library')
        self.library_button.setAutoDefault(False)
        self.library_menu = QMenu(self.library_button)
        self.library_menu.aboutToShow.connect(self.populate_library)
        self.library_button.setMenu(self.library_menu)
        main.addLayout(line(self.back, button('Preview…', self.browse_source, 'Choose a preview image'), self.images, self.compare,
                            button('Current effect', lambda: self.display([self.base])),
                            button('Load JSON…', self.load_parents), self.library_button))
        self.fav_button = button('★ Favorites', self.show_favorites)
        self.fav_button.setStyleSheet('color:#ffcf74')
        self.prev_page = button('‹ Prev', lambda: self.page(-1), 'Previous page (Page Up)')
        self.next_page = button('Next ›', lambda: self.page(1), 'Next page (Page Down)')
        self.prev_page.setFixedWidth(68)
        self.next_page.setFixedWidth(68)
        self.page_label = QLabel()
        self.page_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.page_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.picked = QPushButton('Selected (0)')
        self.picked.setAutoDefault(False)
        self.picks_menu = QMenu(self.picked)
        self.picks_menu.aboutToShow.connect(self.populate_picks)
        self.picked.setMenu(self.picks_menu)
        self.clear = button('Clear', lambda: self.set_picks([]), 'Clear selections on every page')
        main.addLayout(line(self.fav_button, self.prev_page, self.page_label, self.next_page,
                            self.picked, self.clear))
        self.page_up = QShortcut(QKeySequence('PgUp'), self)
        self.page_down = QShortcut(QKeySequence('PgDown'), self)
        self.page_up.activated.connect(lambda: self.page(-1))
        self.page_down.activated.connect(lambda: self.page(1))
        self.navigation = QWidget()
        self.position = QLabel()
        self.position.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.position.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        nav = line(button('‹ Previous', lambda: self.step_zoom(-1)), self.position,
                   button('Next ›', lambda: self.step_zoom(1)))
        nav.setStretch(1, 1)
        self.navigation.setLayout(nav)
        self.navigation.hide()
        main.addWidget(self.navigation)
        self.shortcuts = []
        for key, callback in [('Left', lambda: self.step_zoom(-1)), ('Right', lambda: self.step_zoom(1)),
                              ('Esc', self.leave_zoom)]:
            shortcut = QShortcut(QKeySequence(key), self)
            shortcut.activated.connect(callback)
            shortcut.setEnabled(False)
            self.shortcuts.append(shortcut)
        grid = QGridLayout()
        self.cards = [Card(self, i) for i in range(12)]
        for i, card in enumerate(self.cards):
            grid.addWidget(card, i//4, i%4)
        main.addLayout(grid, 1)
        self.status = QLabel()
        self.status.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        main.addWidget(self.status)
        self.enlarge = button('Enlarge', self.show_selected, 'View one preview. Back returns to the grid.')
        self.mutate = button('Mutate', lambda: self.variations('mutate'), 'Explore 12 variants of one selection')
        self.refine = button('Refine', lambda: self.variations('refine'), 'Make smaller parameter changes')
        self.combine = button('Combine', lambda: self.variations('combine'), 'Mix layers from two or more selections')
        self.reroll = button('Regenerate', self.regenerate, 'Replace one tile with a new random effect')
        self.save = button('Save JSON…', self.save_selected)
        self.use = button('Use selected', self.apply)
        self.use.setObjectName('apply')
        main.addLayout(line(self.enlarge, self.mutate, self.refine, self.combine, self.reroll,
                            self.save, button('Cancel', self.reject), self.use))
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.poll)
        self.timer.start(35)
        self.done_loading = False
        self.load_source()
        if mode in ('mutate', 'refine'):
            self.display([self.base])
            self.variations(mode)
        elif mode == 'random':
            self.generate()
        else:
            collections = self.collections()
            self.show_collection('All' if self.for_combination else mode, collections)
        self.done_loading = True

    @property
    def selected(self):
        return [self.effects.index(item) for item in self.picks if item in self.effects]

    def active(self):
        return self.selected if self.zoom_index is None else [self.zoom_index]

    def show_selected(self):
        if self.zoom_index is not None:
            self.leave_zoom()
        else:
            self.zoom(self.selected[0])

    def zoom(self, index):
        if self.zoom_index is not None:
            self.leave_zoom()
            return
        if not self.effects:
            return
        self.zoom_index = index
        self.navigation.show()
        for shortcut in self.shortcuts:
            shortcut.setEnabled(True)
        self.back.setEnabled(True)
        self.enlarge.setText('Grid')
        self.setFocus()
        self.step_zoom(0)

    def step_zoom(self, delta):
        position = (self.start + self.zoom_index + delta) % len(self.items)
        self.zoom_index = position % len(self.cards)
        start = position - self.zoom_index
        if self.start != start:
            self.show_page(start)
            return
        for i, card in enumerate(self.cards):
            card.setVisible(i == self.zoom_index)
        self.position.setText(f'{position+1} / {len(self.items)}     ←   →     Esc for grid')
        self.actions()
        self.render_large()

    def leave_zoom(self):
        if self.large_job:
            self.large_job.cancel()
            self.large_job = None
        self.zoom_index = None
        self.navigation.hide()
        for shortcut in self.shortcuts:
            shortcut.setEnabled(False)
        self.back.setEnabled(bool(self.previous))
        self.enlarge.setText('Enlarge')
        for i, card in enumerate(self.cards):
            card.setVisible(i < len(self.effects))
        self.actions()

    def render_large(self):
        if self.large_job:
            self.large_job.cancel()
            self.large_job = None
        if self.source is None:
            return
        if self.large_source is None:
            try:
                self.large_source = fx.load(self.paths[self.images.currentIndex()], 1440)
            except Exception as exc:
                self.status.setText(str(exc))
                return
        layers = [] if self.compare.isChecked() else self.effects[self.zoom_index]['layers']
        self.large_job = self.pool.submit(fx.render, self.large_source, layers,
                                          preview_path=self.paths[self.images.currentIndex()])


    def browse_source(self):
        name = self.editor.pick_image()
        if name:
            if not self.paths:
                self.images.clear()
            path = Path(name)
            if path not in self.paths:
                self.paths.append(path)
                self.images.addItem(path.name)
            self.images.setCurrentIndex(self.paths.index(path))

    def load_source(self):
        self.large_source = None
        self.source = None
        if self.paths and self.images.currentIndex() >= 0:
            try:
                self.source = fx.load(self.paths[self.images.currentIndex()], 440)
            except Exception as exc:
                self.status.setText(str(exc))
        self.render_all()

    def options(self):
        return dict(intensity=self.sliders['Intensity'].value(),
                    skin=self.skin.isChecked(), detail=self.detail.isChecked(),
                    **{key: widget.isChecked() for key, widget in self.allow.items()})

    def next_seed(self):
        if self.done_loading and not self.pin.isChecked():
            self.seed.blockSignals(True)
            self.seed.setValue(secrets.randbelow(900000000))
            self.seed.blockSignals(False)
        return self.seed.value()

    def random_effect(self, seed):
        return recipes.generate(seed, self.base, style=self.style.currentText(),
            palette=self.palette.currentText(), count=self.count.value(),
            creativity=self.sliders['Creativity'].value(), **self.options())

    def generate(self):
        seed = self.next_seed()
        self.display([self.random_effect(seed+i) for i in range(12)])

    def surprise(self):
        self.style.setCurrentIndex(0)
        self.palette.setCurrentIndex(0)
        self.sliders['Creativity'].setValue(95)
        self.pin.setChecked(False)
        self.generate()

    def regenerate(self):
        i = self.active()[0]
        effects = self.items.copy()
        effects[self.start+i] = self.random_effect(self.next_seed()+i)
        self.display(effects, start=self.start, picks=[effects[self.start+i]])

    def variations(self, mode):
        parents = self.picks if mode == 'combine' else [self.effects[self.active()[0]]]
        locks = [k for k, v in self.locks.items() if v.isChecked()]
        seed = self.next_seed()
        try:
            self.display([recipes.vary(seed+i, parents, self.sliders['Creativity'].value(),
                                       mode == 'refine', locks) for i in range(12)])
        except ValueError as exc:
            QMessageBox.information(self, 'Variations', str(exc))

    def open_reference(self):
        path = self.editor.pick_image()
        if path:
            self.set_reference(Path(path))

    def set_reference(self, path):
        try:
            image = fx.load(path, 600)
            self.reference = recipes.analyze(image)
        except Exception as exc:
            QMessageBox.warning(self, 'Cannot analyze reference', str(exc))
            return
        self.reference_name = path.stem
        self.ref_image.setPixmap(pixmap(image).scaled(240, 78,
            Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
        self.ref_image.setToolTip(str(path))
        for label, color in zip(self.swatches, self.reference['colors']):
            label.setText(color.upper())
            ink = '#151515' if sum(fx.rgb(color)) > 1.6 else 'white'
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            label.setStyleSheet(f'background:{color};color:{ink};padding:3px;border-radius:3px')
        self.match.setEnabled(True)
        self.extract()

    def extract(self):
        effect = recipes.from_reference(self.reference, self.base, **self.options())
        effect['name'] = 'Reference '+self.reference_name[:28]+' · '+recipes.describe(effect['layers'])
        self.display([effect])

    def load_parents(self):
        paths, _ = QFileDialog.getOpenFileNames(self, 'Load effects',
                                               self.editor.effect_folder(), 'Effects (*.json)')
        if not paths:
            return
        try:
            items = [batch_export.load_effect(Path(path)) for path in paths]
            for path, item in zip(paths, items):
                self.editor.remember_file(path, item)
            self.show_items(items, 'Loaded files')
        except Exception as exc:
            QMessageBox.warning(self, 'Load effects', str(exc))

    def save_selected(self):
        effect = self.effects[self.active()[0]]
        default = Path(self.editor.effect_folder())/(Path(effect['name']).name+'.json')
        path, _ = QFileDialog.getSaveFileName(self, 'Save effect', str(default), 'Effects (*.json)')
        if path:
            try:
                fx.write_json(Path(path), effect)
                self.editor.remember_file(path, effect)
            except Exception as exc:
                QMessageBox.warning(self, 'Save effect', str(exc))

    def favorite(self, i):
        item = self.effects[i]
        try:
            self.editor.library.toggle(item)
        except OSError as exc:
            QMessageBox.warning(self, 'Save favorites', str(exc))
            return
        self.update_stars()

    def update_stars(self):
        self.fav_button.setText(f'★ Favorites ({len(self.favorites)})')
        self.fav_button.setEnabled(bool(self.favorites))
        for i, item in enumerate(self.effects):
            self.cards[i].star.setText('★' if item in self.favorites else '☆')

    def collections(self):
        groups = self.editor.library.collections(self.editor.recent)
        unique = []
        for items in groups.values():
            for effect in items:
                if effect not in unique and (not self.for_combination or effect != self.base):
                    unique.append(effect)
        return {'All': unique, **groups}

    def populate_library(self):
        self.library_menu.clear()
        groups = self.collections()
        for name, items in groups.items():
            action = self.library_menu.addAction(f'{name} ({len(items)})')
            action.setEnabled(bool(items))
            action.triggered.connect(lambda checked, n=name: self.show_collection(n, groups))

    def show_collection(self, name, groups):
        self.show_items(groups[name], name)

    def show_items(self, items, name):
        picks = self.picks.copy()
        if self.for_combination and not self.items:
            items = [self.base] + [e for e in items if e != self.base]
            picks = [self.base]
        if items:
            self.display(items, collection=name, picks=picks)

    def show_favorites(self):
        self.show_items(self.favorites.copy(), 'Favorites')

    def display(self, effects, remember=True, *, collection='Effects', start=0, picks=None):
        if self.zoom_index is not None:
            self.leave_zoom()
        if remember and self.items:
            self.previous.append((self.items, self.collection, self.start, self.picks.copy()))
            self.previous = self.previous[-15:]
        self.back.setEnabled(bool(self.previous))
        self.items = effects
        self.collection = collection
        self.picks = picks if picks is not None else (effects.copy() if len(effects) == 1 else [])
        self.show_page(start)

    def show_page(self, start):
        self.start = start
        size = len(self.cards)
        self.effects = self.items[start:start+size]
        self.page_label.setText(f'{self.collection}   {start+1}–{start+len(self.effects)} of {len(self.items)}')
        self.prev_page.setEnabled(start > 0)
        self.next_page.setEnabled(start+size < len(self.items))
        for i, card in enumerate(self.cards):
            card.setVisible(i < len(self.effects) and self.zoom_index in (None, i))
            if i < len(self.effects):
                effect = self.effects[i]
                card.caption = f'{start+i+1} · {effect["name"]}'
                card.fit()
                card.check.setToolTip(effect['name']+'\n'+'\n'.join(
                    p['name'] or p['kind'] for p in effect['layers']))
        self.set_picks(self.picks)
        self.update_stars()
        self.render_all()
        if self.zoom_index is not None:
            self.position.setText(f'{start+self.zoom_index+1} / {len(self.items)}     ←   →     Esc for grid')

    def page(self, delta):
        size = len(self.cards)
        start = self.start + delta*size
        if not 0 <= start < len(self.items):
            return
        if self.zoom_index is not None:
            self.zoom_index = min(self.zoom_index, len(self.items)-start-1)
        self.show_page(start)

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.Wheel:
            self.wheelEvent(event)
            return event.isAccepted()
        return super().eventFilter(obj, event)

    def wheelEvent(self, event):
        if self.zoom_index is None and len(self.items) <= len(self.cards):
            return super().wheelEvent(event)
        self.wheel_delta += event.angleDelta().y() or event.pixelDelta().y()
        if abs(self.wheel_delta) >= 120:
            step = -1 if self.wheel_delta > 0 else 1
            self.wheel_delta = 0
            if self.zoom_index is not None:
                self.step_zoom(step)
            else:
                self.page(step)
        event.accept()

    def go_back(self):
        if self.zoom_index is not None:
            self.leave_zoom()
            return
        items, collection, start, picks = self.previous.pop()
        self.display(items, False, collection=collection, start=start, picks=picks)

    def populate_picks(self):
        self.picks_menu.clear()
        self.picks_menu.addSection('Click an effect to remove it')
        for i, effect in enumerate(self.picks):
            action = self.picks_menu.addAction(f'{i+1}. {effect["name"]}'.replace('&', '&&'))
            action.triggered.connect(lambda checked, item=effect: self.set_picks(
                [e for e in self.picks if e != item]))

    def set_picks(self, picks):
        self.picks = picks
        for card, effect in zip(self.cards, self.effects):
            on = effect in self.picks
            card.check.blockSignals(True)
            card.check.setChecked(on)
            card.check.blockSignals(False)
            card.setProperty('chosen', on)
            card.style().unpolish(card)
            card.style().polish(card)
        self.actions()

    def toggle(self, i, on):
        item = self.effects[i]
        if on:
            self.picks.append(item)
        else:
            self.picks.remove(item)
        self.set_picks(self.picks)

    def actions(self):
        count = len(self.picks)
        single = self.zoom_index is not None or (count == 1 and bool(self.selected))
        self.picked.setText(f'Selected ({count})')
        self.picked.setEnabled(count > 0)
        self.clear.setEnabled(count > 0)
        for b in (self.mutate, self.refine, self.reroll, self.save, self.use):
            b.setEnabled(single)
        self.enlarge.setEnabled(self.zoom_index is not None or (single and len(self.items) > 1))
        self.combine.setEnabled(count >= 2)
        if single:
            first = self.effects[self.active()[0]]
            summary = f"{first['name']}   ·   {len(first['layers'])} layers"
        elif count:
            summary = f"{count} selected across the gallery. First effect: {self.picks[0]['name']}"
        else:
            summary = 'Ctrl-click to enlarge. Select effects across pages or collections to combine.'
        self.use.setText('Use preview' if self.zoom_index is not None else 'Use selected')
        self.status.setText(summary)

    def render_all(self):
        for job in self.jobs:
            job.cancel()
        self.jobs.clear()
        if self.zoom_index is not None:
            self.render_large()
        for card, effect in zip(self.cards, self.effects):
            card.preview = None
            card.image.setText('Rendering…' if self.source else 'Choose a photo with Preview…')
            if self.source:
                layers = [] if self.compare.isChecked() else effect['layers']
                job = self.pool.submit(fx.render, self.source, layers,
                                       preview_path=self.paths[self.images.currentIndex()])
                self.jobs[job] = card

    def poll(self):
        if self.large_job and self.large_job.done():
            card = self.cards[self.zoom_index]
            try:
                card.preview = pixmap(self.large_job.result())
                card.fit()
            except Exception as exc:
                card.image.setText(str(exc))
            self.large_job = None
        for job, card in list(self.jobs.items()):
            if job.done():
                del self.jobs[job]
                if card.preview is not None:
                    continue
                try:
                    card.preview = pixmap(job.result())
                    card.fit()
                except Exception as exc:
                    card.image.setText(str(exc))

    def apply(self):
        effect = self.effects[self.active()[0]]
        if self.editor.confirm_switch(effect, self):
            self.result_effect = deepcopy(effect)
            self.accept()

    def done(self, result):
        self.timer.stop()
        self.pool.shutdown(wait=False, cancel_futures=True)
        super().done(result)
