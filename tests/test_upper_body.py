import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import crop_to_upper_body as body


class UpperBodyTests(unittest.TestCase):
    def setUp(self):
        self.points = np.zeros((17, 3))
        self.points[5:7] = [(100, 100, 1), (200, 100, 1)]
        self.points[11:13] = [(120, 260, 1), (180, 260, 1)]
        self.box = (30, 20, 240, 500)

    def test_hips_cut_off_legs_and_margin_stays_in_bounds(self):
        self.assertEqual(body.upper_body_box((300, 550), self.box, self.points, 0),
                         (68, 20, 232, 260))
        self.assertEqual(body.upper_body_box((300, 550), self.box, self.points, 0.1),
                         (44, 0, 256, 284))

    def test_hidden_hips_and_unreliable_shoulders(self):
        self.points[11:13, 2] = 0
        self.assertEqual(body.upper_body_box((300, 200), self.box, self.points, 0),
                         (72, 20, 228, 200))
        self.points[5, 2] = 0
        self.assertIsNone(body.upper_body_box((300, 200), self.box, self.points, 0))

    def test_count_only_eligible_crops_and_preserve_subfolders(self):
        args = SimpleNamespace(min_conf=0.5, min_size=128, max_people=1, margin=0)
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder)
            target = source / 'output'
            path = source / 'nested' / 'portrait.jpg'
            path.parent.mkdir()
            Image.new('RGB', (300, 550)).save(path)
            detections = [(self.box, self.points * 0.1), (self.box, self.points), (self.box, self.points)]
            with patch.object(body, 'detect_people', return_value=detections):
                self.assertEqual(body.crop_image(None, path, source, target, args), 1)
            output = target / 'nested/portrait.jpg_upper_body_0.jpg'
            self.assertEqual(list(target.rglob('*.*')), [output])
            with Image.open(output) as result:
                self.assertEqual(result.format, 'JPEG')
                self.assertEqual(result.size, (164, 240))

    def test_transparent_input_is_flattened_on_white(self):
        args = SimpleNamespace(min_conf=0.5, min_size=128, max_people=1, margin=0)
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder)
            target = source / 'output'
            path = source / 'portrait.png'
            Image.new('RGBA', (300, 550), (0, 0, 0, 0)).save(path)
            with patch.object(body, 'detect_people', return_value=[(self.box, self.points)]):
                body.crop_image(None, path, source, target, args)
            with Image.open(target / 'portrait.png_upper_body_0.jpg') as result:
                self.assertEqual(result.format, 'JPEG')
                self.assertEqual(result.getpixel((0, 0)), (255, 255, 255))

    def test_parallel_workers_reuse_private_networks_and_continue_after_error(self):
        import threading
        from io import StringIO

        barrier = threading.Barrier(2, timeout=10)
        networks = {}
        seen = set()

        def process(net, path, source, target, args):
            thread = threading.get_ident()
            self.assertIs(networks.setdefault(thread, net), net)
            seen.add(path.name)
            barrier.wait()
            if path.name == '0.jpg':
                raise OSError('unreadable')
            return int(path.name != '1.jpg')

        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder)
            for i in range(4):
                (source / f'{i}.jpg').touch()
            argv = ['crop', '--source_folder', folder, '--target_folder', str(source / 'out'),
                    '--workers', '2']
            with (patch.object(sys, 'argv', argv), patch.object(body, 'ensure_model') as ensure,
                  patch.object(body.cv2, 'setNumThreads'),
                  patch.object(body.cv2.dnn, 'readNetFromONNX', side_effect=lambda _: object()),
                  patch.object(body, 'crop_image', process),
                  patch.object(sys, 'stdout', new_callable=StringIO) as output,
                  patch.object(sys, 'stderr', new_callable=StringIO) as errors):
                self.assertEqual(body.main(), 1)
            ensure.assert_called_once()
            self.assertEqual(len(set(networks.values())), 2)
            self.assertEqual(len(seen), 4)
            self.assertIn('Crops saved: 2. Skipped: 1. Errors: 1', output.getvalue())
            self.assertIn('unreadable', errors.getvalue())
