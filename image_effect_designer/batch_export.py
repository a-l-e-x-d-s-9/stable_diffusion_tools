"""Shared folder export for Image Effect Designer. No Qt dependency."""
from concurrent.futures import ThreadPoolExecutor, wait
from copy import deepcopy
import json
import os
from pathlib import Path
import sys
from threading import Event, Lock
from time import perf_counter

import effects as fx
import photographic as photo


def images(folder):
    return sorted((p for p in folder.iterdir() if not p.name.startswith('.')
                   and p.suffix.lower() in fx.EXTENSIONS and p.is_file()),
                  key=lambda p: p.name.casefold())


def load_effect(path):
    return fx.validate(json.loads(path.read_text('utf-8-sig')))


def default_workers():
    # Full-resolution NumPy layers use substantial RAM and memory bandwidth.
    cpus = len(os.sched_getaffinity(0)) if hasattr(os, 'sched_getaffinity') else os.cpu_count()
    return min(6, cpus or 1)


class Batch:
    """One task per worker. Only active images are decoded, even for huge folders."""

    def __init__(self, paths, folder, layers, workers=None):
        if not paths:
            raise ValueError('No supported images found in the source folder.')
        self.folder = folder.resolve()
        if self.folder.exists() and self.folder.samefile(paths[0].parent):
            raise ValueError('Choose an output folder different from the source.')
        self.layers = deepcopy(layers)
        for layer in self.layers:
            if not layer['visible'] or not layer['opacity']:
                continue
            if layer['kind'] == 'LUT' and layer['lut'] == 'Custom .cube':
                photo.cube_filter(layer['cube'])
            if layer['source'] == 'Custom image':
                if not layer['path']:
                    raise ValueError('Missing custom image in effect.')
                fx.load(layer['path'], 32)
        self.folder.mkdir(parents=True, exist_ok=True)
        self.workers = min(len(paths), default_workers() if workers is None else workers)
        self.total = len(paths)
        self._paths = iter(paths)
        self._lock = Lock()
        self.stop = Event()
        self.saved = 0
        self.errors = []
        pool = ThreadPoolExecutor(self.workers, thread_name_prefix='image-export')
        try:
            self.tasks = [pool.submit(self._worker) for _ in range(self.workers)]
        finally:
            # All workers are submitted. Release threads when they finish.
            pool.shutdown(wait=False)

    def _worker(self):
        while True:
            with self._lock:
                if self.stop.is_set():
                    return
                path = next(self._paths, None)
            if path is None:
                return
            try:
                fx.export(path, self.folder, self.layers)
            except Exception as exc:
                with self._lock:
                    self.errors.append(f'{path.name}: {exc}')
            else:
                with self._lock:
                    self.saved += 1

    @property
    def completed(self):
        with self._lock:
            return self.saved + len(self.errors)

    def finished(self, timeout=0):
        return not wait(self.tasks, timeout=timeout).not_done


def run_headless(source, target, effect, workers):
    start = perf_counter()
    try:
        preset = load_effect(effect)
        paths = images(source.resolve())
        batch = Batch(paths, target, preset['layers'], workers)
    except Exception as exc:
        print(f'Cannot start export: {exc}', file=sys.stderr)
        return 2
    print(f"{preset['name']}: {batch.total} images, {batch.workers} worker(s)", flush=True)
    try:
        while not batch.finished(timeout=1):
            print(f'{batch.completed}/{batch.total} processed', file=sys.stderr, flush=True)
    except KeyboardInterrupt:
        batch.stop.set()
        print('Stopping after active images finish.', file=sys.stderr)
        batch.finished(timeout=None)
        return 130
    for error in batch.errors:
        print(error, file=sys.stderr)
    elapsed = perf_counter() - start
    print(f'Saved {batch.saved}/{batch.total} to {batch.folder} in {elapsed:.2f}s')
    return 0 if batch.saved == batch.total else 1
