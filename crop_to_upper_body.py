#!/usr/bin/env python3
"""Crop individual people from head to hips using YOLOv8n-pose and OpenCV."""
import argparse
import hashlib
import sys
import tempfile
import threading
import urllib.request
from multiprocessing.pool import ThreadPool
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageOps
from tqdm import tqdm

from common import image_extensions

MODEL = Path(__file__).resolve().parent / '.models' / 'yolov8n-pose.onnx'
URL = ('https://huggingface.co/Xenova/yolov8n-pose/resolve/'
       'da4224085e2f6ce4c9ff9b670e28765194619db2/onnx/model.onnx')
SHA256 = '04f6d2416266f2aba6c5ba8b26de33ed9eba3279f972ac02e33f9f1366547586'
SIZE = 640


def ensure_model():
    if MODEL.exists():
        data = MODEL.read_bytes()
    else:
        print('Downloading YOLOv8n-pose (13.5 MB)…')
        with urllib.request.urlopen(URL, timeout=60) as response:
            data = response.read()
    if hashlib.sha256(data).hexdigest() != SHA256:
        raise ValueError(f'Invalid pose model. Check {MODEL} or download it again from {URL}')
    if not MODEL.exists():
        MODEL.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=MODEL.parent, delete=False) as tmp:
            tmp.write(data)
        Path(tmp.name).replace(MODEL)


def detect_people(net, image, confidence):
    # Letterbox without stretching. Map boxes and all COCO keypoints back to source pixels.
    width, height = image.size
    scale = SIZE / max(width, height)
    w, h = max(1, round(width * scale)), max(1, round(height * scale))
    left, top = (SIZE - w) // 2, (SIZE - h) // 2
    canvas = np.full((SIZE, SIZE, 3), 114, dtype=np.uint8)
    canvas[top:top+h, left:left+w] = image.resize((w, h), Image.Resampling.BILINEAR).convert('RGB')
    net.setInput(cv2.dnn.blobFromImage(canvas, 1 / 255))
    rows = net.forward()[0].T
    rows = rows[rows[:, 4] >= confidence]
    if not len(rows):
        return
    boxes = rows[:, :4].copy()
    boxes[:, :2] -= boxes[:, 2:] / 2
    keep = cv2.dnn.NMSBoxes(boxes.tolist(), rows[:, 4].tolist(), 0.0, 0.45)
    for i in np.asarray(keep).flatten():
        box = boxes[i]
        box[:2] -= (left, top)
        points = rows[i, 5:].reshape(17, 3)
        points[:, :2] = (points[:, :2] - (left, top)) / scale
        yield box / scale, points


def upper_body_box(size, box, points, margin):
    """Return a Pillow crop rectangle, or None for unreliable torso detections."""
    width, height = size
    x, y, w, h = box
    shoulders = points[5:7]
    if min(shoulders[:, 2]) < 0.35:
        return None
    sx, sy = shoulders[:, :2].mean(axis=0)
    span = np.linalg.norm(shoulders[0, :2] - shoulders[1, :2])
    hips = points[11:13]
    hips = hips[hips[:, 2] >= 0.35, :2]
    head = points[:5]
    head = head[head[:, 2] >= 0.35, :2]
    # For portraits with cropped hips, estimate torso length from shoulders and head.
    length = max(1.4 * span, 1.35 * (sy - y))
    if len(hips):
        length = hips[:, 1].mean() - sy
    if length <= 0 or sy + 0.2 * length > min(height, y + h):
        return None

    # Keep the head and torso even for leaning subjects. Include nearby arms
    # without letting an outstretched wrist turn the crop into a panorama.
    radius = max(0.75 * span, 0.48 * length)
    left, right = sx - radius, sx + radius
    top, bottom = y, min(sy + length, y + h)
    for px, py in np.vstack((head, hips, shoulders[:, :2])):
        left, right = min(left, px - length * 0.2), max(right, px + length * 0.2)
        top, bottom = min(top, py), max(bottom, py)
    for px, py, score in points[7:11]:
        if score >= 0.4 and top <= py <= bottom and abs(px - sx) <= length:
            left, right = min(left, px - length * 0.1), max(right, px + length * 0.1)
    pad = margin * (bottom - top)
    rect = (max(0, round(left - pad)), max(0, round(top - pad)),
            min(width, round(right + pad)), min(height, round(bottom + pad)))
    if rect[2] > rect[0] and rect[3] > rect[1]:
        return rect


def crop_image(net, path, source, target, args):
    saved = 0
    with Image.open(path) as original:
        image = ImageOps.exif_transpose(original)
        for box, points in detect_people(net, image, args.min_conf):
            rect = upper_body_box(image.size, box, points, args.margin)
            if not rect or min(rect[2] - rect[0], rect[3] - rect[1]) < args.min_size:
                continue
            output = target / path.relative_to(source).parent / f'{path.name}_upper_body_{saved}.jpg'
            output.parent.mkdir(parents=True, exist_ok=True)
            crop = image.crop(rect)
            if 'A' in crop.getbands() or 'transparency' in crop.info:
                rgba = crop.convert('RGBA')
                crop = Image.new('RGB', rgba.size, 'white')
                crop.paste(rgba, mask=rgba.getchannel('A'))
            elif crop.mode != 'RGB':
                crop = crop.convert('RGB')
            crop.save(output, format='JPEG', quality=95, subsampling=0)
            saved += 1
            if saved == args.max_people:
                break
    return saved


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source_folder', required=True, type=Path)
    parser.add_argument('--target_folder', required=True, type=Path)
    parser.add_argument('--min_conf', type=float, default=0.5, help='Minimum person confidence')
    parser.add_argument('--min_size', type=int, default=128, help='Minimum crop short edge in pixels')
    parser.add_argument('--margin', type=float, default=0.06, help='Extra space per side as a fraction of height')
    parser.add_argument('--max_people', type=int, default=5, help='Maximum crops per image, highest confidence first')
    parser.add_argument('--workers', type=int, default=8, help='Images processed in parallel (default: 8)')
    args = parser.parse_args()
    if args.workers < 1:
        parser.error('--workers must be positive.')
    source, target = args.source_folder.resolve(), args.target_folder.resolve()
    if not source.is_dir() or source == target or (target.exists() and not target.is_dir()):
        parser.error('Choose an existing source directory and a separate output directory.')
    if not 0 < args.min_conf <= 1 or not 0 <= args.margin <= 1:
        parser.error('Confidence must be in (0, 1] and margin in [0, 1].')
    if args.min_size < 1 or args.max_people < 1:
        parser.error('Minimum size and maximum people must be positive.')
    files = [p for p in source.rglob('*') if p.suffix.lower() in image_extensions
             and p.is_file() and not (target.is_relative_to(source) and p.is_relative_to(target))
             and not any(part.startswith('.') for part in p.relative_to(source).parts)]
    if not files:
        print('No images found.')
        return 0
    workers = min(len(files), args.workers)
    # Avoid nested OpenCV thread pools when processing multiple images.
    cv2.setNumThreads(4 if workers == 1 else 1)
    try:
        ensure_model()
    except (OSError, ValueError) as error:
        parser.error(f'Cannot load pose detector: {error}')

    local = threading.local()

    def process(path):
        # setInput and forward mutate the network. Each thread reuses its own.
        if not hasattr(local, 'net'):
            try:
                local.net = cv2.dnn.readNetFromONNX(str(MODEL))
            except cv2.error as error:
                raise RuntimeError(f'Cannot initialize pose detector: {error}') from error
        try:
            return crop_image(local.net, path, source, target, args)
        except (OSError, ValueError, cv2.error) as error:
            tqdm.write(f'Error processing {path}: {error}', file=sys.stderr)
            return None

    saved = skipped = errors = 0
    print(f'Images: {len(files)} | Workers: {workers}')
    with ThreadPool(workers) as pool:
        results = pool.imap_unordered(process, files)
        for count in tqdm(results, total=len(files), desc='Cropping upper bodies'):
            if count is None:
                errors += 1
            else:
                saved += count
                skipped += count == 0
    print(f'Images processed: {len(files)}. Crops saved: {saved}. Skipped: {skipped}. Errors: {errors}')
    return int(errors > 0)


if __name__ == '__main__':
    sys.exit(main())
