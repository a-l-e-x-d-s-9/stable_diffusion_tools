"""Effect generation, single-reference analysis and editor integration."""
import json
import os
from pathlib import Path
from copy import deepcopy
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

import effects as fx
import photographic as photo
import recipes


class Recipes(unittest.TestCase):
    def test_descriptive_names(self):
        layers = [dict(fx.layer('Pattern'), pattern='Rings', color='#00ffff'),
                  dict(fx.layer('Bloom'), visible=False)]
        self.assertEqual(recipes.describe(layers), 'Teal Rings')
        layers[0]['color'] = '#ff0000'
        self.assertIn('Red Rings', recipes.generated_name('Print', layers))

    def test_random_recipes(self):
        original = fx.new_effect()
        for i, style in enumerate(recipes.STYLES):
            first = recipes.generate(301+i, original, style, count=8, patterns=False,
                                     gradients=False, blur=False, skin=True, detail=True)
            self.assertEqual(len(first['layers']), 8)
            self.assertFalse({'Gradient', 'Gradient Map', 'Pattern', 'Blur', 'Bloom', 'Edge Glow'}
                             & {p['kind'] for p in first['layers']})
            self.assertEqual(first['layers'][0]['mask'], 'Edges')
            self.assertEqual(first['layers'][1]['mask'], 'Skin tones')
            self.assertEqual(first, fx.validate(json.loads(json.dumps(first))))
            self.assertEqual(first, recipes.generate(301+i, original, style, count=8, patterns=False,
                                                    gradients=False, blur=False, skin=True, detail=True))
        self.assertEqual(original['layers'], [fx.layer()])

    def test_locks_and_combine(self):
        base = recipes.generate(12, fx.new_effect())
        base['layers'][2]['locked'] = True
        another = recipes.generate(56, base, style='Print')
        combined = recipes.vary(100, [base, another])
        varied = recipes.vary(25, [base], locks=['Opacity', 'Layer order', 'Colors'])
        self.assertNotEqual(varied, base)
        for layer, parent in zip(varied['layers'], base['layers']):
            for key in ['kind', 'opacity', 'color', 'warmth']:
                self.assertEqual(layer[key], parent[key])
        for recipe in [another, combined, varied]:
            self.assertEqual(recipe['layers'][2], base['layers'][2])
        one = dict(name='a', layers=[fx.layer('Bloom')])
        two = dict(name='b', layers=[fx.layer('Film Grain')])
        cross = recipes.vary(8, [one, two])
        self.assertEqual({p['kind'] for p in cross['layers']}, {'Bloom', 'Film Grain'})

    def test_reference(self):
        image = np.zeros((128, 128, 4), np.uint8)
        image[:, :64] = [20, 50, 220, 255]
        image[:, 64:] = [255, 85, 135, 255]
        stats = recipes.analyze(fx.Image.fromarray(image))
        self.assertEqual(stats['gradient'][2], 0)
        result = recipes.from_reference(stats, fx.new_effect())
        self.assertIn('Gradient Map', [item['kind'] for item in result['layers']])
        self.assertTrue(all(not item['path'] for item in result['layers']))
        im = fx.Image.new('RGB', (128, 128), '#888888')
        output = fx.render(im, result['layers'])
        self.assertNotEqual(output.getpixel((0, 50)), output.getpixel((127, 50)))
        with self.assertRaises(ValueError):
            recipes.analyze(fx.Image.new('RGBA', (32, 32)))

    def test_photographic_layers(self):
        image = fx.Image.linear_gradient('L').resize((70, 65)).convert('RGBA')
        for kind in photo.KINDS:
            settings = fx.layer(kind)
            self.assertEqual(fx.render(image, [settings]).tobytes(),
                             fx.render(image, [settings]).tobytes())
        curves = fx.layer('RGB Curves')
        self.assertEqual(fx.render(image, [curves]).tobytes(), image.tobytes())
        curves['curve_red_2'] = 40
        r, g, b, _ = fx.render(image, [curves]).getpixel((4, 32))
        self.assertGreater(r, g)
        self.assertEqual(g, b)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/'invert.cube'
            data = ['LUT_3D_SIZE 2']+[f'{1-r} {1-g} {1-b}' for b in range(2)
                                       for g in range(2) for r in range(2)]
            path.write_text('\n'.join(data))
            lut = dict(fx.layer('LUT'), lut='Custom .cube', cube=str(path))
            out = fx.render(fx.Image.new('RGB', (3, 3), '#1270bb'), [lut])
            self.assertEqual(out.getpixel((0, 0)), (237, 143, 68))


class GalleryTests(unittest.TestCase):
    def test_zoom_library_and_shortcuts(self):
        os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
        from PyQt6.QtCore import Qt
        from PyQt6.QtTest import QTest
        from PyQt6.QtWidgets import QApplication, QFileDialog
        from image_effect_designer import Designer, Generator, thumbnail
        _app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as folder, patch(
                'image_effect_designer.QStandardPaths.writableLocation', return_value=folder):
            root = Path(folder)
            wide, tall = root/'a.png', root/'b.png'
            fx.Image.new('RGB', (1600, 180), 'red').save(wide)
            fx.Image.new('RGB', (480, 720), 'blue').save(tall)
            for path, size in [(wide, (108, 12)), (tall, (67, 100))]:
                thumb = thumbnail(path)
                self.assertEqual(thumb.size, (108, 100))
                left, top, right, bottom = thumb.getbbox()
                self.assertEqual((right-left, bottom-top), size)
            w = Designer()
            w.show()
            w.open(wide)
            w.triple.setChecked(True)
            for _ in range(100):
                QTest.qWait(25)
                if not w.refresh.isActive() and not w.jobs:
                    break
            for (_, label, _), ratio in zip(w.views, (1600/180, 480/720)):
                pm = label.pixmap()
                self.assertAlmostEqual(pm.width()/pm.height(), ratio, delta=ratio*.04)
            d = Generator(w, 'Presets')
            d.show()
            d.activateWindow()
            QTest.qWait(80)
            self.assertGreaterEqual(len(d.effects), 10)
            d.cards[1].check.click()
            QTest.mouseClick(d.cards[0].image, Qt.MouseButton.LeftButton,
                             Qt.KeyboardModifier.ControlModifier)
            self.assertEqual(d.zoom_index, 0)
            QTest.keyClick(d, Qt.Key.Key_Left)
            self.assertEqual(d.active(), [len(d.effects)-1])
            QTest.keyClick(d, Qt.Key.Key_Right)
            self.assertEqual(d.active(), [0])
            d.images.setCurrentIndex(1)
            self.assertEqual(d.large_source.size, (480, 720))
            d.favorite(0)
            starred = deepcopy(d.effects[0])
            QTest.keyClick(d, Qt.Key.Key_Escape)
            self.assertTrue(d.isVisible())
            self.assertEqual(d.selected, [1])
            self.assertIsNone(d.zoom_index)
            saved = deepcopy(d.effects[1])
            with patch.object(QFileDialog, 'getSaveFileName', return_value=(str(root/'saved.json'), '')):
                d.save_selected()
            d.reject()
            w.library_picker.populate()
            self.assertFalse(w.library_picker.model().item(0).isEnabled())
            w.library_picker.choose(1)
            self.assertEqual(w.effect, starred)
            w.change(0, 'name', 'My changes')
            self.assertNotEqual(w.effect, w.library.favorites[0])
            variation = Generator(w, 'refine')
            self.assertTrue(variation.effects[0]['name'].startswith('Refine'))
            variation.reject()
            combine = Generator(w, 'combine')
            self.assertEqual(combine.effects[0], w.effect)
            self.assertEqual(combine.selected, [0])
            combine.cards[1].check.click()
            combine.combine.click()
            self.assertTrue(combine.effects[0]['name'].startswith('Blend'))
            combine.reject()
            w.close()
            reopened = Designer()
            groups = reopened.library.collections([])
            self.assertIn(starred, groups['Favorites'])
            self.assertIn(saved, groups['Saved and loaded'])
            reopened.close()

    def test_cross_page_combination(self):
        os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
        from PyQt6.QtCore import Qt
        from PyQt6.QtTest import QTest
        from PyQt6.QtWidgets import QApplication
        from image_effect_designer import Designer, Generator
        app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as folder, patch(
                'image_effect_designer.QStandardPaths.writableLocation', return_value=folder):
            w = Designer()
            w.show()
            w.library.favorites[:] = [dict(name=f'Favorite {i}', layers=[dict(fx.layer(), hue=i)])
                                      for i in range(27)]
            d = Generator(w, 'Favorites')
            d.show()
            d.activateWindow()
            app.processEvents()
            d.cards[2].check.click()
            QTest.keyClick(d, Qt.Key.Key_PageDown)
            self.assertEqual(d.start, 12)
            d.cards[4].check.click()
            d.zoom(11)
            d.step_zoom(1)
            self.assertEqual((d.start, d.zoom_index), (24, 0))
            d.step_zoom(-1)
            self.assertEqual((d.start, d.zoom_index), (12, 11))
            d.leave_zoom()
            from PyQt6.QtGui import QWheelEvent
            from PyQt6.QtCore import QPoint, QPointF
            label = d.cards[1].image
            pos = label.rect().center()
            scroll = QWheelEvent(QPointF(pos), QPointF(label.mapToGlobal(pos)), QPoint(), QPoint(0, -120),
                                 Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier,
                                 Qt.ScrollPhase.NoScrollPhase, False)
            app.sendEvent(label, scroll)
            self.assertEqual(d.start, 24)
            d.cards[1].check.click()
            self.assertEqual([e['name'] for e in d.picks],
                             ['Favorite 2', 'Favorite 16', 'Favorite 25'])
            d.show_collection('Presets', d.collections())
            d.cards[0].check.click()
            self.assertEqual(len(d.picks), 4)
            d.populate_picks()
            d.picks_menu.actions()[2].trigger()
            self.assertEqual(len(d.picks), 3)
            self.assertEqual(d.picks[1]['name'], 'Favorite 25')
            with patch('recipes.vary', wraps=recipes.vary) as vary:
                d.combine.click()
                self.assertEqual(len(vary.call_args.args[1]), 3)
            d.go_back()
            self.assertEqual(len(d.picks), 3)
            d.show_favorites()
            self.assertEqual(d.selected, [2])
            d.clear.click()
            self.assertFalse(d.picks)
            d.reject()
            w.close()

    def test_unsaved_switch(self):
        os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
        from PyQt6.QtWidgets import QApplication, QMessageBox, QFileDialog
        from image_effect_designer import Designer, Generator
        _app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as folder, patch(
                'image_effect_designer.QStandardPaths.writableLocation', return_value=folder):
            w = Designer()
            w.change(0, 'contrast', 33)
            w.remember()
            self.assertTrue(w.unsaved())
            w.undo.trigger()
            self.assertFalse(w.unsaved())
            w.redo.trigger()
            other = recipes.generate(4, fx.new_effect())
            with patch.object(QMessageBox, 'question', return_value=QMessageBox.StandardButton.Cancel):
                self.assertFalse(w.replace(other))
                d = Generator(w)
                d.cards[0].check.click()
                d.apply()
                self.assertIsNone(d.result_effect)
                d.reject()
            with patch.object(QMessageBox, 'question', return_value=QMessageBox.StandardButton.Save), patch.object(
                    QFileDialog, 'getSaveFileName', return_value=('', '')):
                self.assertFalse(w.replace(other))
            self.assertEqual(w.layers[0]['contrast'], 33)
            path = Path(folder)/'effect.json'
            with patch.object(QMessageBox, 'question', return_value=QMessageBox.StandardButton.Save), patch.object(
                    QFileDialog, 'getSaveFileName', return_value=(str(path), '')):
                self.assertTrue(w.replace(other, saved=False))
            self.assertEqual(json.loads(path.read_text())['layers'][0]['contrast'], 33)
            self.assertTrue(w.unsaved())
            w.favorite()
            self.assertFalse(w.unsaved())
            w.close()

    def test_gallery(self):
        os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
        from PyQt6.QtCore import Qt, QPoint
        from PyQt6.QtTest import QTest
        from PyQt6.QtWidgets import QApplication
        from image_effect_designer import Designer, Generator
        from curve_editor import CurvePlot
        app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as folder, patch(
                'image_effect_designer.QStandardPaths.writableLocation', return_value=folder):
            path = Path(folder)/'test.png'
            fx.Image.linear_gradient('L').resize((120, 150)).save(path)
            w = Designer()
            w.show()
            w.open(path)
            initial = w.effect
            dialog = Generator(w)
            dialog.show()
            for _ in range(150):
                QTest.qWait(30)
                if not dialog.jobs:
                    break
            self.assertTrue(all(c.preview for c in dialog.cards))
            for i in [3, 5]:
                QTest.mouseClick(dialog.cards[i].image, Qt.MouseButton.LeftButton)
            self.assertEqual(dialog.selected, [3, 5])
            dialog.combine.click()
            self.assertEqual(len(dialog.effects), 12)
            dialog.go_back()
            self.assertEqual(dialog.selected, [3, 5])
            dialog.cards[3].star.click()
            self.assertEqual(len(dialog.favorites), 1)
            dialog.clear.click()
            dialog.show_favorites()
            dialog.cards[0].check.click()
            dialog.refine.click()
            self.assertTrue(dialog.effects[0]['name'].startswith('Refine'))
            dialog.set_reference(path)
            dialog.use.click()
            self.assertEqual(w.effect, initial)
            w.replace(dialog.result_effect)
            self.assertTrue(w.effect['name'].startswith('Reference'))
            w.undo.trigger()
            self.assertEqual(w.effect, initial)
            other = Generator(w)
            self.assertEqual(other.favorites, dialog.favorites)
            other.reject()
            for kind in photo.KINDS:
                w.insert(fx.layer(kind))
                app.processEvents()
                if kind == 'RGB Curves':
                    plot = w.scroll.widget().findChild(CurvePlot)
                    QTest.mouseClick(plot, Qt.MouseButton.LeftButton, pos=QPoint(plot.width()//2, 10))
                    self.assertGreater(w.layers[0]['curve_master_2'], 20)
            w.close()
