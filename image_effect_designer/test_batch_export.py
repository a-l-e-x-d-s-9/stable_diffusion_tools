"""Integration tests for folder export. Requires only NumPy and Pillow."""
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Barrier, Event, Lock, get_ident
import unittest
from unittest.mock import patch

import batch_export
import effects as fx


class BatchTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.source = self.root/'source images'
        self.source.mkdir()
        self.target = self.root/'new folder'/'results'
        self.effect = self.root/'test preset.json'
        self.layers = [dict(fx.layer('Adjust'), brightness=15)]
        fx.write_json(self.effect, dict(name='Test', layers=self.layers))
        self.photo = self.source/'photo.png'
        meta = fx.PngImagePlugin.PngInfo()
        meta.add_text('parameters', 'test parameters')
        fx.Image.new('RGBA', (36, 24), (60, 100, 130, 210)).save(self.photo, pnginfo=meta)

    def cli(self, *extra, target=None):
        script = Path(__file__).resolve().with_name('image_effect_designer.py')
        env = os.environ.copy()
        for name in ('DISPLAY', 'WAYLAND_DISPLAY', 'QT_QPA_PLATFORM'):
            env.pop(name, None)
        # Fail even an attempted PyQt6 import on machines with Qt installed.
        (self.root/'PyQt6.py').write_text("raise AssertionError('Unexpected Qt import')")
        env['PYTHONPATH'] = str(self.root)
        return subprocess.run([sys.executable, script, '--headless', '--source', self.source,
                               '--target', target or self.target, '--effect', self.effect, *extra],
                              cwd=self.root, env=env, capture_output=True, text=True, timeout=30)

    def test_cli_matches_renderer_and_preserves_files(self):
        original = self.photo.read_bytes()
        (self.source/'.hidden.png').write_bytes(original)
        (self.source/'unrelated.txt').write_text('skip')
        (self.source/'subfolder').mkdir()
        (self.source/'subfolder'/'nested.png').write_bytes(original)
        result = self.cli()
        self.assertEqual(result.returncode, 0, result.stderr)
        output = self.target/self.photo.name
        self.assertEqual(list(self.target.iterdir()), [output])
        expected = fx.render(fx.load(self.photo), self.layers)
        self.assertEqual(fx.load(output).tobytes(), expected.tobytes())
        self.assertEqual(fx.load(output).info['parameters'], 'test parameters')
        self.assertEqual(self.photo.read_bytes(), original)
        (self.source/'bad.jpg').write_bytes(b'broken')
        result = self.cli('--workers', '2')
        self.assertEqual(result.returncode, 1)
        self.assertIn('bad.jpg', result.stderr)
        self.assertEqual(output.read_bytes(), (self.target/'photo_2.png').read_bytes())

    def test_generated_and_photographic_layers(self):
        import photographic
        import recipes

        effect = recipes.generate(17, fx.new_effect(), style='Vintage')
        effect['layers'].extend(fx.layer(kind) for kind in photographic.KINDS)
        fx.write_json(self.effect, effect)
        result = self.cli()
        self.assertEqual(result.returncode, 0, result.stderr)
        expected = fx.render(fx.load(self.photo), effect['layers'])
        self.assertEqual(fx.load(self.target/self.photo.name).tobytes(), expected.tobytes())

    def test_input_errors(self):
        self.assertEqual(self.cli(target=self.source).returncode, 2)
        self.assertEqual(self.cli('--workers', '0').returncode, 2)
        self.effect.write_text('invalid json')
        self.assertEqual(self.cli().returncode, 2)
        self.assertFalse(self.target.exists())

    def test_workers_overlap_and_cancel(self):
        ready = Barrier(3, timeout=5)
        release = Event()
        lock = Lock()
        threads = set()

        def export(*args):
            with lock:
                threads.add(get_ident())
            ready.wait()
            release.wait(5)

        with patch.object(fx, 'export', export):
            batch = batch_export.Batch([self.photo]*12, self.target, self.layers, workers=2)
            try:
                ready.wait()
                self.assertEqual(len(threads), 2)
            finally:
                batch.stop.set()
                release.set()
                self.assertTrue(batch.finished(timeout=6))
            self.assertEqual(batch.saved, 2)
            self.assertEqual(batch.errors, [])
