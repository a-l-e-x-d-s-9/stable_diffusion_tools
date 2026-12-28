"""Shared local collections. Keep favorites independent of files and recent history."""
from copy import deepcopy
import json
from pathlib import Path

import batch_export
import effects as fx


class EffectLibrary:
    def __init__(self, config):
        self.favorites_path = config.with_name('favorites.json')
        self.files_path = config.with_name('effect_files.json')
        self.presets_path = Path(__file__).resolve().with_name('presets')
        self.favorites = []
        self.files = {}
        self.errors = []
        for path in (self.favorites_path, self.files_path):
            if not path.exists():
                continue
            try:
                data = json.loads(path.read_text('utf8'))
                if path == self.favorites_path:
                    self.favorites = [fx.validate(e) for e in data]
                else:
                    self.files = {name: fx.validate(e) for name, e in data.items()}
            except Exception as exc:
                self.errors.append(f'{path.name}: {exc}')

    def write(self, path, data):
        path.parent.mkdir(parents=True, exist_ok=True)
        fx.write_json(path, data)

    def toggle(self, effect):
        updated = self.favorites.copy()
        if effect in updated:
            updated.remove(effect)
        else:
            updated.insert(0, deepcopy(effect))
        self.write(self.favorites_path, updated)
        self.favorites[:] = updated

    def remember(self, path, effect):
        key = str(Path(path).resolve())
        updated = self.files.copy()
        updated.pop(key, None)
        updated[key] = deepcopy(effect)
        self.write(self.files_path, updated)
        self.files = updated

    def collections(self, recent):
        presets = []
        for path in sorted(self.presets_path.glob('*.json')):
            try:
                presets.append(batch_export.load_effect(path))
            except (ValueError, OSError, TypeError):
                continue
        return {'Favorites': self.favorites.copy(), 'Presets': presets,
                'Saved and loaded': list(reversed(self.files.values())), 'Recent': recent.copy()}
