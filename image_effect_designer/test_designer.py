import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PyQt6.QtTest import QTest
from PyQt6.QtCore import QPoint, Qt, QTimer
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import QPushButton, QComboBox, QCheckBox
from color_picker import ColorPicker
from ui_controls import HoverSwatch
from PyQt6.QtWidgets import QApplication, QFileDialog, QMessageBox
from image_effect_designer import Designer
import effects as fx


class Tests(unittest.TestCase):
    def test_picker(self):
        app = QApplication.instance() or QApplication([])
        with patch('color_picker.QSettings') as settings, tempfile.TemporaryDirectory() as folder:
            settings.return_value.value.side_effect = lambda key, default, **kw: default
            dialog = ColorPicker(QColor('#ff0000'))
            QTest.mouseClick(dialog.wheel, Qt.MouseButton.LeftButton, pos=QPoint(13, 142))
            self.assertEqual(dialog.currentColor().name(), '#00ffff')
            dialog.mode.setCurrentText('RGB')
            dialog.channels[0][2].setValue(255)
            self.assertEqual(dialog.hex.text(), '#FFFFFF')
            dialog.from_hex('123456')
            self.assertEqual(dialog.currentColor().name(), '#123456')
            dialog.reject()

            with patch('image_effect_designer.QStandardPaths.writableLocation', return_value=folder):
                window = Designer()
            window.kind.setCurrentText('Fill')
            window.add()
            window.show()
            app.processEvents()
            initial = window.layers[0]['color']
            for accept in (False, True):
                original_position = window.pos()
                movement = []
                def choose():
                    picker = app.activeModalWidget()
                    before = picker.pos()
                    picker.move(before + QPoint(20, 15))
                    movement.append((picker.windowHandle().transientParent(), picker.pos()-before))
                    picker.select(QColor('#123456'))
                    picker.select(QColor('#abcdef'))
                    picker.accept() if accept else picker.reject()
                QTimer.singleShot(0, choose)
                next(b for b in window.scroll.widget().findChildren(QPushButton)
                     if b.text().startswith('#')).click()
                self.assertEqual(movement, [(None, QPoint(20, 15))])
                self.assertEqual(window.pos(), original_position)
                self.assertEqual(window.layers[0]['color'], '#abcdef' if accept else initial)
            window.undo.trigger()
            self.assertEqual(window.layers[0]['color'], initial)
            window.close()

    def test_visible_eyedroppers(self):
        app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as folder, patch(
                'image_effect_designer.QStandardPaths.writableLocation', return_value=folder), patch(
                'color_picker.QSettings') as settings:
            settings.return_value.value.side_effect = lambda key, default, **kw: default
            for i in range(3):
                fx.Image.new('RGB', (180, 150), (20+i, 60, 70)).save(Path(folder)/f'{i}.png')
            w = Designer()
            w.show()
            w.open(Path(folder))
            w.triple.setChecked(True)
            w.before.setChecked(True)
            w.change(0, 'brightness', 100)
            w.insert(dict(fx.layer('Gradient'), mask='Near color', opacity=0))
            for _ in range(80):
                QTest.qWait(30)
                if not w.refresh.isActive() and not w.jobs:
                    break
            hovered = []

            def click_preview(label):
                pos = label.mapTo(w, label.rect().center())
                QTest.mouseMove(w.windowHandle(), pos)
                for swatch in w.findChildren(HoverSwatch):
                    if swatch.isVisible():
                        image = swatch.grab().toImage()
                        hovered.append((image.pixelColor(image.rect().center()).name(),
                                        swatch.geometry().contains(pos)))
                QTest.mouseClick(w.windowHandle(), Qt.MouseButton.LeftButton, pos=pos)

            def pick(key, label):
                QTimer.singleShot(30, lambda: click_preview(label))
                w.scroll.widget().findChild(QPushButton, 'pick_'+key).click()

            pick('sample', w.originals[1][1])
            self.assertEqual(w.layers[0]['sample'], '#153c46')
            pick('second', w.views[2][1])
            self.assertEqual(w.layers[0]['second'], '#2c788c')
            w.undo.trigger()
            self.assertEqual(w.layers[0]['second'], fx.layer()['second'])
            QTimer.singleShot(20, lambda: QTest.keyClick(w, Qt.Key.Key_Escape))
            w.scroll.widget().findChild(QPushButton, 'pick_color').click()
            self.assertEqual(w.layers[0]['color'], fx.layer()['color'])
            def sample_in_dialog():
                picker = app.activeModalWidget()
                picker.findChild(QPushButton, 'dialogDropper').click()
                QTimer.singleShot(30, lambda: click_preview(w.originals[2][1]))
                QTimer.singleShot(80, picker.accept)
            QTimer.singleShot(40, sample_in_dialog)
            next(b for b in w.scroll.widget().findChildren(QPushButton)
                 if b.accessibleName() == 'Choose Color').click()
            self.assertEqual(w.layers[0]['color'], '#163c46')
            self.assertEqual(hovered, [('#153c46', False), ('#2c788c', False), ('#163c46', False)])
            self.assertFalse(any(s.isVisible() for s in w.findChildren(HoverSwatch)))
            self.assertIsNone(app.overrideCursor())
            w.close()

    def test_patterns(self):
        source = fx.Image.linear_gradient('L').resize((180, 125)).convert('RGBA')
        results = set()
        for style in fx.PATTERNS:
            layer = dict(fx.layer('Pattern'), pattern=style, opacity=100, spacing=135)
            self.assertEqual(fx.validate(dict(name='Test', layers=[layer]))['layers'], [layer])
            output = fx.render(source, [layer]).tobytes()
            self.assertNotEqual(output, source.tobytes())
            results.add(output)
            if style in fx.LEGACY_PATTERNS:
                old = dict(layer, kind=style)
                del old['pattern']
                migrated = fx.validate(dict(name='Old', layers=[old]))
                self.assertEqual(migrated['layers'], [layer])
        self.assertEqual(len(results), len(fx.PATTERNS))

    def test_modes(self):
        im = fx.Image.linear_gradient('L').resize((15, 21)).convert('RGBA')
        for kind in fx.KINDS:
            for mode in fx.BLENDS:
                for mask in fx.MASKS:
                    p = dict(fx.layer(kind), source='Composite', blend=mode, mask=mask)
                    self.assertEqual(fx.render(im, [p]).size, im.size)

    def test_render(self):
        im = fx.Image.new('RGBA', (4, 4), (120, 120, 120, 150))
        fill = dict(fx.layer('Fill'), color='#ff0000', opacity=100, mask='Midtones')
        self.assertEqual(fx.render(im, [fill]).getpixel((1, 1)), (255, 0, 0, 150))
        clear = dict(fx.layer(), source='Original')
        self.assertEqual(fx.render(im, [clear, fill]).tobytes(), im.tobytes())
        self.assertEqual(fx.render(im, [fx.layer(), fill]).getpixel((1, 1)), (255, 0, 0, 150))
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/'overlay.png'
            fx.Image.new('RGBA', (8, 2), (255, 0, 0, 128)).save(path)
            overlay = dict(fx.layer('Image'), path=str(path))
            self.assertEqual(fx.render(im, [overlay]).getpixel((1, 1)), (188, 60, 60, 150))

    def test_preview_selection_and_effect_folder(self):
        app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as folder, patch(
                'image_effect_designer.QStandardPaths.writableLocation', return_value=folder):
            root = Path(folder)
            for i in range(5):
                fx.Image.new('RGB', (160, 64) if i == 4 else (64, 96), (20+i, 60, 70)).save(root/f'{i}.png')
            w = Designer()
            w.show()
            w.open(root)
            w.change(0, 'brightness', 100)
            w.triple.setChecked(True)
            w.before.setChecked(True)
            app.processEvents()

            def wait_for_preview():
                for _ in range(100):
                    QTest.qWait(25)
                    if not w.refresh.isActive() and not w.jobs:
                        return
                self.fail('Preview timed out')

            def click(i, modifier=Qt.KeyboardModifier.ControlModifier):
                rect = w.browser.visualItemRect(w.browser.item(i))
                QTest.mouseClick(w.browser.viewport(), Qt.MouseButton.LeftButton,
                                 modifier, rect.center())

            click(4)
            self.assertEqual(w.preview_rows, [1, 2, 4])
            click(0)
            click(3)
            wait_for_preview()
            self.assertEqual(w.preview_rows, [4, 0, 3])
            self.assertEqual({w.browser.row(i) for i in w.browser.selectedItems()}, {4, 0, 3})
            for i, index in enumerate(w.preview_rows):
                self.assertEqual(w.originals[i][2].text(), 'Original')
                self.assertEqual(w.views[i][2].text(), 'With effect')
                self.assertEqual(w.views[i][2].toolTip(), str(w.paths[index]))
                before = w.originals[i][1].original_pixmap.toImage()
                after = w.views[i][1].original_pixmap.toImage()
                self.assertEqual(before.pixelColor(0, 0).red(), 20+index)
                self.assertEqual(after.pixelColor(0, 0).red(), 2*(20+index))
            for index, expected in [(0, [4, 3]), (3, [4]), (4, []), (2, [2]), (0, [2, 0])]:
                click(index)
                wait_for_preview()
                self.assertEqual(w.preview_rows, expected)
                self.assertEqual({w.browser.row(i) for i in w.browser.selectedItems()}, set(expected))
                self.assertEqual(sum(frame.isVisible() for frame, *_ in w.originals), len(expected))
                if expected:
                    self.assertIn(w.browser.currentRow(), expected)
            click(1, Qt.KeyboardModifier.NoModifier)
            self.assertEqual(w.preview_rows, [1, 2, 3])
            w.triple.setChecked(False)
            wait_for_preview()
            self.assertLess(w.originals[0][0].x(), w.views[0][0].x())
            w.browser.setCurrentRow(4)
            wait_for_preview()
            self.assertLess(w.originals[0][0].y(), w.views[0][0].y())
            self.assertEqual(w.originals[0][0].x(), w.views[0][0].x())
            w.browser.setCurrentRow(1)
            wait_for_preview()
            self.assertLess(w.originals[0][0].x(), w.views[0][0].x())
            initial = w.name.text()
            w.generate_name()
            self.assertNotEqual(w.name.text(), initial)
            self.assertTrue(w.target.text().endswith('_'+w.name.text()))
            self.assertEqual(w.layers[0]['brightness'], 100)
            w.undo.trigger()
            self.assertEqual(w.name.text(), initial)
            presets = root/'presets'
            presets.mkdir()
            path = presets/'input.json'
            fx.write_json(path, w.effect)
            with patch.object(QFileDialog, 'getOpenFileName', return_value=(str(path), '')):
                w.import_file()
            with patch.object(QFileDialog, 'getSaveFileName',
                              return_value=(str(root/'new.json'), '')) as save:
                w.save()
                self.assertEqual(Path(save.call_args.args[2]).parent, presets)
            w.close()
            reopened = Designer()
            self.assertEqual(reopened.effect_folder(), folder)
            reopened.close()

    def test_library_navigation(self):
        app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as folder, patch(
                'image_effect_designer.QStandardPaths.writableLocation', return_value=folder):
            w = Designer()
            w.show()
            app.processEvents()
            picker = w.library_picker
            w.next_effect.click()
            self.assertIn(w.effect['name'], picker.currentText())
            w.favorite()
            picker.choose(1)
            self.assertTrue(picker.currentText().startswith('★'))
            QTest.keyClick(picker, Qt.Key.Key_Down)
            self.assertEqual(picker.currentIndex(), 3)
            picker.populate()
            self.assertEqual(picker.currentIndex(), 3)
            w.previous_effect.click()
            self.assertEqual(picker.currentIndex(), 1)
            QTest.keyClick(picker, Qt.Key.Key_Up)
            self.assertEqual(picker.currentIndex(), max(picker.entries))
            w.next_effect.click()
            self.assertEqual(picker.currentIndex(), 1)
            w.rename('Unsaved draft')
            with patch.object(QMessageBox, 'question', return_value=QMessageBox.StandardButton.Cancel):
                picker.setCurrentIndex(4)
                picker.activated.emit(4)
            self.assertEqual(picker.currentIndex(), 1)
            self.assertEqual(w.effect['name'], 'Unsaved draft')
            w.close()

    def test_recent_navigation(self):
        app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as folder, patch(
                'image_effect_designer.QStandardPaths.writableLocation', return_value=folder):
            w = Designer()
            w.show()
            app.processEvents()
            picker = w.library_picker
            w.recent = [dict(fx.new_effect(), name=f'Recent {n}') for n in range(2)]
            picker.populate()
            picker.choose(max(i for i, group in picker.groups.items() if group == 'Presets'))
            with patch.object(QMessageBox, 'question', return_value=QMessageBox.StandardButton.Cancel) as prompt:
                w.next_effect.click()
                self.assertEqual(w.effect['name'], 'Recent 0')
                w.next_effect.click()
                self.assertEqual(w.effect['name'], 'Recent 1')
                w.previous_effect.click()
                prompt.assert_not_called()
                w.change(0, 'contrast', 21)
                w.next_effect.click()
                prompt.assert_called_once()
                self.assertEqual(w.effect['name'], 'Recent 0')
            w.close()

    def test_new_controls_and_output(self):
        app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as folder, patch(
                'image_effect_designer.QStandardPaths.writableLocation', return_value=folder):
            root = Path(folder)
            source = root/'input'
            source.mkdir()
            fx.Image.new('RGB', (80, 60), 'orange').save(source/'photo.png')
            w = Designer()
            w.show()
            w.open(source)
            app.processEvents()
            w.kind.setCurrentText('Transform')
            w.add()
            w.scroll.widget().findChild(QCheckBox, 'flip_x').click()
            self.assertTrue(w.layers[0]['flip_x'])
            for kind, key, value in [('Noise', 'noise', 'Speckle'),
                                     ('Artifacts and Distortions', 'artifact', 'Wave')]:
                w.kind.setCurrentText(kind)
                w.add()
                w.scroll.widget().findChild(QComboBox, key).setCurrentText(value)
                self.assertEqual(w.layers[0][key], value)
            def random_option():
                return w.scroll.widget().findChild(QCheckBox, 'random_seed')

            self.assertIsNone(random_option())
            w.change(0, 'artifact', 'Scanline jitter')
            random_option().click()
            self.assertTrue(w.layers[0]['random_seed'])
            w.undo.trigger()
            self.assertFalse(random_option().isChecked())
            w.redo.trigger()
            self.assertTrue(random_option().isChecked())
            w.target.selectAll()
            QTest.keyClicks(w.target, str(root/'missing'/'result'))
            with patch.object(QMessageBox, 'warning') as warning:
                w.run_batch()
                self.assertIn(str(root/'missing'), warning.call_args.args[2])
                self.assertFalse((root/'missing').exists())
            w.target.selectAll()
            QTest.keyClicks(w.target, 'My output')
            w.generate_name()
            self.assertEqual(w.target.text(), 'My output')
            w.run_batch()
            self.assertTrue(w.batch is None or w.batch.finished(10))
            if w.batch:
                w.advance()
            self.assertTrue((root/'My output'/'photo.png').exists())
            w.destination(True)
            self.assertTrue(w.target.text().endswith(w.effect['name']))
            w.close()

    def test_dropdown_focus(self):
        app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as folder, patch(
                'image_effect_designer.QStandardPaths.writableLocation', return_value=folder):
            w = Designer()
            w.show()
            w.activateWindow()
            QTest.qWait(40)
            for key, options in [('kind', fx.KINDS), ('source', fx.INPUTS),
                                 ('mask', fx.MASKS), ('blend', fx.BLENDS)]:
                combo = w.scroll.widget().findChild(QComboBox, key)
                combo.setFocus()
                combo.showPopup()
                app.processEvents()
                view = combo.view()
                pos = view.visualRect(view.model().index(1, 0)).center()
                QTest.mouseClick(view.viewport(), Qt.MouseButton.LeftButton, pos=pos)
                app.processEvents()
                self.assertEqual(w.layers[0][key], options[1])
                for arrow, expected in [(Qt.Key.Key_Down, 2), (Qt.Key.Key_Up, 1),
                                        (Qt.Key.Key_Up, 0)]:
                    self.assertIs(app.focusWidget(), w.scroll.widget().findChild(QComboBox, key))
                    QTest.keyClick(app.focusWidget(), arrow)
                    app.processEvents()
                    self.assertEqual(w.layers[0][key], options[expected])
            w.close()

    def test_editor(self):
        app = QApplication.instance() or QApplication([])
        app.setStyle('Fusion')
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = root/'input'
            source.mkdir()
            meta = fx.PngImagePlugin.PngInfo()
            meta.add_text('parameters', 'testing')
            for i in range(4):
                fx.Image.linear_gradient('L').resize((500, 800)).save(source/f'{i}.png', pnginfo=meta)
            with patch('image_effect_designer.QStandardPaths.writableLocation', return_value=folder):
                w = Designer()
            w.show()
            w.open(source)
            w.kind.setCurrentText('Pattern')
            w.add()
            styles = w.scroll.widget().findChild(QComboBox, 'pattern')
            self.assertEqual(styles.count(), len(fx.PATTERNS))
            w.activateWindow()
            app.processEvents()
            styles.setFocus()
            QTest.keyClick(styles, Qt.Key.Key_Down)
            app.processEvents()
            self.assertEqual(w.layers[0]['pattern'], 'Dots')
            self.assertIs(app.focusWidget(), w.scroll.widget().findChild(QComboBox, 'pattern'))
            w.change(0, 'mask', 'Midtones')
            w.copy()
            w.paste()
            self.assertEqual(len(w.layers), 3)
            w.delete()
            model = w.list.model()
            self.assertTrue(model.moveRow(model.index(-1, -1), 0, model.index(-1, -1), 2))
            QTest.qWait(30)
            self.assertEqual(w.layers[0]['kind'], 'Adjust')
            w.undo.trigger()
            self.assertEqual(w.layers[0]['pattern'], 'Dots')
            w.redo.trigger()
            self.assertEqual(w.layers[0]['kind'], 'Adjust')
            w.step(-1)
            w.triple.setChecked(True)
            for _ in range(100):
                QTest.qWait(40)
                if not w.jobs and not w.refresh.isActive() and not w.icons and w.next_icon == 4:
                    break
            self.assertEqual(len(w.preview_rows), 3)
            for index, (frame, label, caption) in zip(w.preview_rows, w.views):
                self.assertTrue(frame.isVisible())
                self.assertIn(w.paths[index].name, caption.text())
                self.assertFalse(label.pixmap().isNull())
            if os.getenv('DESIGNER_CAPTURE'):
                w.grab().save(os.environ['DESIGNER_CAPTURE'])
            path = str(root/'test.json')
            with patch.object(QFileDialog, 'getSaveFileName', return_value=(path, '')):
                w.save()
            w.delete()
            with patch.object(QFileDialog, 'getOpenFileName', return_value=(path, '')), patch.object(
                    QMessageBox, 'question', return_value=QMessageBox.StandardButton.Discard):
                w.import_file()
            self.assertEqual(len(w.layers), 2)
            w.manual = source
            w.output()
            with patch.object(QMessageBox, 'warning') as warning:
                w.run_batch()
                warning.assert_called_once()
            w.destination(True)
            for _ in range(2):
                w.run_batch()
                for tick in range(200):
                    QTest.qWait(30)
                    if w.batch is None:
                        break
                self.assertIsNone(w.batch)
            out = list(Path(w.target.text()).glob('*.png'))
            self.assertEqual(len(out), 8)
            with fx.Image.open(out[0]) as im:
                self.assertEqual(im.info['parameters'], 'testing')
                self.assertEqual(im.size, (500, 800))
            for i in range(25):
                w.rename(str(i))
                w.remember()
            self.assertEqual(len(json.loads(w.config.read_text())), 20)
            for i in range(55):
                w.paste()
            self.assertEqual(len(w.layers), 50)
            self.assertFalse(w.add_button.isEnabled())
            self.assertFalse(w.paste_button.isEnabled())
            self.assertEqual(fx.validate(w.effect), w.effect)
            with self.assertRaises(ValueError):
                fx.validate(dict(w.effect, layers=w.layers+[fx.layer()]))
            for _ in range(20):
                w.delete()
            self.assertEqual(len(w.history), 30)
            w.close()


if __name__ == '__main__':
    unittest.main()
