import unittest
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image

import effects as fx
import spatial_effects as spatial
import batch_export


class SpatialTests(unittest.TestCase):
    def setUp(self):
        self.data = np.random.default_rng(9).integers(0, 256, (100, 100, 3), dtype=np.uint8)
        self.image = Image.fromarray(self.data)

    def test_transform(self):
        self.image.putalpha(Image.linear_gradient('L').resize(self.image.size))
        original = np.asarray(self.image)
        for settings, expected in [
            ({'flip_x': True}, original[:, ::-1]),
            ({'flip_y': True}, original[::-1]),
            ({'rotation': 90}, np.rot90(original, -1)),
            ({'offset_x': -12, 'offset_y': 7}, np.roll(original, (7, -12), axis=(0, 1))),
            ({'offset_x': 2, 'edge': 'Mirror'}, original[:, np.abs(np.arange(100)-2)]),
            ({'offset_x': 2, 'edge': 'Clamp'}, original[:, np.maximum(np.arange(100)-2, 0)])
        ]:
            with self.subTest(settings=settings):
                layer = dict(fx.layer('Transform'), **settings)
                np.testing.assert_array_equal(fx.render(self.image, [layer]), expected)

    def test_styles(self):
        outputs = set()
        for kind, field, styles in [('Noise', 'noise', spatial.NOISE),
                                    ('Artifacts and Distortions', 'artifact', spatial.ARTIFACTS)]:
            for style in styles:
                with self.subTest(style=style):
                    layer = dict(fx.layer(kind), **{field: style})
                    settings = dict(name=style, layers=[layer])
                    self.assertEqual(fx.validate(settings), settings)
                    result = fx.render(self.image, [layer])
                    self.assertNotEqual(result.tobytes(), self.image.tobytes())
                    self.assertEqual(result.tobytes(), fx.render(self.image, [layer]).tobytes())
                    self.assertNotIn(result.tobytes(), outputs)
                    outputs.add(result.tobytes())
                    tiny = self.image.resize((1, 4))
                    self.assertEqual(fx.render(tiny, [layer]).size, tiny.size)

    def test_seed_modes(self):
        image = self.image.resize((1024, 100))
        layers = [fx.layer('Film Grain')]
        layers.extend(dict(fx.layer('Texture Overlay'), texture=t) for t in fx.photo.TEXTURES)
        layers.extend(dict(fx.layer('Noise'), noise=n) for n in spatial.NOISE)
        layers.extend(dict(fx.layer('Artifacts and Distortions'), artifact=a, scale=10)
                      for a in ('Block glitch', 'Scanline jitter'))
        for layer in layers:
            with self.subTest(style=layer['kind'], texture=layer['texture'], noise=layer['noise'],
                              artifact=layer['artifact']):
                self.assertTrue(fx.uses_seed(layer))
                del layer['random_seed']
                loaded = fx.validate(dict(name='Legacy', layers=[layer]))['layers'][0]
                self.assertFalse(loaded['random_seed'])
                fixed = fx.render(image, [loaded]).tobytes()
                self.assertEqual(fixed, fx.render(image, [loaded], preview_path='a').tobytes())
                loaded['random_seed'] = True
                first = fx.render(image, [loaded], preview_path='a').tobytes()
                self.assertEqual(first, fx.render(image, [loaded], preview_path='a').tobytes())
                self.assertNotEqual(first, fx.render(image, [loaded], preview_path='b').tobytes())
                self.assertEqual(loaded['seed'], layer['seed'])

    def test_random_export(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            paths = [root/f'{i}.png' for i in range(4)]
            for path in paths:
                self.image.save(path)
            layer = dict(fx.layer('Film Grain'), random_seed=True, seed=79)
            fx.write_json(root/'random.json', dict(name='Random', layers=[layer]))
            loaded = batch_export.load_effect(root/'random.json')
            batch = batch_export.Batch(paths, root/'out', loaded['layers'], 2)
            self.assertTrue(batch.finished(10))
            self.assertEqual(batch.errors, [])
            self.assertEqual(batch.layers, [layer])
            results = {fx.load(root/'out'/p.name).tobytes() for p in paths}
            self.assertEqual(len(results), len(paths))

    def test_export(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root/'source'
            source.mkdir()
            layers = [dict(fx.layer('Artifacts and Distortions'), quality=5),
                      dict(fx.layer('Noise'), noise='Speckle', seed=91),
                      dict(fx.layer('Transform'), rotation=-25, offset_y=5, edge='Mirror')]
            fx.write_json(root/'effect.json', dict(name='Test', layers=layers))
            for n in range(2):
                self.image.save(source/f'{n}.png')
            loaded = batch_export.load_effect(root/'effect.json')
            batch = batch_export.Batch(batch_export.images(source), root/'out', loaded['layers'], 2)
            self.assertTrue(batch.finished(10))
            self.assertEqual(batch.errors, [])
            for n in range(2):
                with Image.open(root/'out'/f'{n}.png') as result:
                    self.assertEqual(result.convert('RGB').tobytes(), fx.render(self.image, layers).tobytes())
