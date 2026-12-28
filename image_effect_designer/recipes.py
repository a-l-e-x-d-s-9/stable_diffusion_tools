"""Seeded effect recipes, mutations, crossover and single-image style analysis."""
import colorsys
import json
import zlib
import random
from copy import deepcopy

import numpy as np
from PIL import ImageFilter

import effects as fx
import photographic as photo

# Shadow, middle and highlight colors, contrast, saturation, signature layers.
STYLES = {
    'Cinematic': ('#123349', '#b36a52', '#ffe7b6', 21, -16, ['Color Balance', 'Bloom', 'Vignette']),
    'Vintage': ('#433646', '#be7752', '#f6e6c2', -6, -34, ['RGB Curves', 'Film Grain', 'Light Leaks']),
    'Artistic': ('#292253', '#d74d79', '#ffe897', 15, 36, ['Posterize', 'Gradient Map', 'Texture Overlay']),
    'Atmospheric': ('#343955', '#b193bb', '#ffeadb', -10, -16, ['Bloom', 'Gradient', 'Blur']),
    'Futuristic': ('#121337', '#277fc3', '#ff8aca', 27, 32, ['Edge Glow', 'Chromatic Aberration', 'Pattern']),
    'Print': ('#21172e', '#d64238', '#fff2c3', 31, 12, ['Pattern', 'Posterize', 'Texture Overlay']),
    'Experimental': ('#161445', '#21c9a0', '#ff984a', 19, 42, ['Gradient Map', 'Chromatic Aberration', 'Pattern']),
}
PALETTES = {
    'Amber & teal': ('#053d47', '#bf7452', '#ffe4a3'),
    'Orchid': ('#291c48', '#c7559e', '#ffe1ed'),
    'Glacier': ('#142445', '#438fb4', '#dcfff5'),
    'Earth': ('#392619', '#a3653f', '#f2dea6'),
    'Monochrome': ('#101019', '#777781', '#ffffff'),
}
LOCK_GROUPS = {
    'Colors': ('color', 'second', 'third', 'sample', 'hue', 'warmth', 'saturation',
               *(key for keys in photo.BALANCE.values() for key in keys)),
    'Opacity': ('opacity',),
    'Blend': ('blend',),
    'Patterns': ('pattern', 'spacing', 'angle', 'width'),
}


def hex_color(values):
    return '#'+''.join(f'{int(round(v*255)):02x}' for v in np.clip(values, 0, 1))


def rotate(color, turns):
    h, s, v = colorsys.rgb_to_hsv(*fx.rgb(color))
    return hex_color(colorsys.hsv_to_rgb((h+turns) % 1, s, v))


def layer(kind, opacity=100, **params):
    return dict(fx.layer(kind), opacity=int(np.clip(round(opacity), 0, 100)), **params)


def protect(layers, skin, detail):
    if skin:
        layers.insert(0, layer('Image', 74, name='Restore warm skin colors', source='Original',
                               blend='Color', mask='Skin tones', feather=30))
    if detail:
        layers.insert(0, layer('Image', 65, name='Restore fine edges', source='Original',
                               blend='Luminosity', mask='Edges', tolerance=12, feather=20))


def color_name(rgb):
    hue, sat, value = colorsys.rgb_to_hsv(*rgb)
    if value < .11:
        return 'Ink'
    if sat < .12:
        return 'Pearl' if value > .8 else 'Silver' if value > .4 else 'Slate'
    names = ('Red', 'Amber', 'Gold', 'Lime', 'Green', 'Mint', 'Teal', 'Azure',
             'Blue', 'Violet', 'Orchid', 'Rose')
    return names[round(hue*12) % 12]


def describe(layers):
    """Prefer the visible motifs and applied tints over hidden control defaults."""
    active = sorted((p for p in layers if p['visible'] and p['opacity']),
                    key=lambda p: -p['opacity'])
    colors, motifs, tones = [], [], []
    for p in active:
        kind = p['kind']
        if kind == 'Adjust':
            if p['saturation'] <= -85:
                colors.append('Monochrome')
            elif abs(p['warmth']) > 6:
                colors.append('Warm' if p['warmth'] > 0 else 'Cool')
            if abs(p['contrast']) > 10:
                tones.append('High Contrast' if p['contrast'] > 0 else 'Soft Contrast')
            elif p['brightness'] > 5:
                tones.append('High Key')
            elif p['brightness'] < -5:
                tones.append('Low Key')
            continue
        if kind == 'Color Balance':
            tint = np.array([p[k] for k in photo.BALANCE['Midtones']])
            if tint.any():
                colors.append(color_name(np.clip(.5+tint/45, 0, 1)))
        if kind in ('Gradient Map', 'Selective Color'):
            colors.append(color_name(fx.rgb(p['second'])))
        elif kind in ('Fill', 'Gradient', 'Edge Glow', 'Light Leaks', 'Pattern', 'Vignette'):
            colors.append(color_name(fx.rgb(p['color'])))
        if kind == 'Pattern':
            motifs.insert(0, p['pattern'])
        elif kind == 'Artifacts and Distortions':
            motifs.append(p['artifact'])
        elif kind == 'Noise':
            motifs.append(p['noise']+' Noise')
        elif kind == 'Texture Overlay':
            motifs.append(p['texture'])
        elif kind == 'LUT':
            motifs.append(p['lut'] if not p['cube'] else 'Color Grade')
        elif kind not in ('Image', 'Color Balance'):
            motifs.append({'Gradient Map': 'Tonal Map', 'Chromatic Aberration': 'Color Split',
                           'RGB Curves': 'Curves', 'Fill': 'Tint', 'Blur': 'Soft Focus',
                           'Sharpen': 'Detail', 'Selective Color': 'Color Shift'}.get(kind, kind))
    if not active:
        return 'Original'
    tint = next((c for c in colors if c not in ('Silver', 'Pearl', 'Ink', 'Slate', 'Warm', 'Cool')),
                colors[0] if colors else '')
    motif = ' + '.join(list(dict.fromkeys(motifs or tones))[:2])
    return ' '.join(filter(None, (tint, motif))) or 'Natural Tones'


def generated_name(label, layers):
    # Distinguish similar-looking results in the library, even across sessions.
    data = json.dumps(layers, sort_keys=True, separators=(',', ':')).encode()
    tag = f'{zlib.crc32(data) % 10000:04d}'
    description = describe(layers)
    if label in STYLES:
        return f'{description} · {label} {tag}'
    return f'{label} · {description} {tag}'


def finish(name, layers, base):
    # Reserved slots always keep their original top-to-bottom index.
    for i, item in enumerate(base['layers']):
        if item['locked']:
            while len(layers) < i:
                layers.append(deepcopy(base['layers'][len(layers)]))
            layers.insert(i, deepcopy(item))
    layers = layers[:fx.MAX_LAYERS]
    return fx.validate(dict(name=generated_name(name, layers), layers=layers))


def generate(seed, base, style='Mixed', palette='Automatic', count=6, intensity=75,
             creativity=55, patterns=True, gradients=True, blur=True, skin=False, detail=False):
    rng = random.Random(seed)
    if style == 'Mixed':
        style = rng.choice(list(STYLES))
    dark, mid, light, contrast, saturation, signature = STYLES[style]
    c = creativity/100
    strength = intensity/100
    if palette == 'Automatic':
        hue = rng.uniform(-.32, .32)*c
        dark, mid, light = [rotate(x, hue) for x in (dark, mid, light)]
    else:
        dark, mid, light = PALETTES[palette]
    if palette == 'Monochrome':
        saturation = -100
    def jitter(n, spread):
        return round(n + rng.uniform(-spread, spread)*c)

    def make(kind):
        angle = rng.randint(-180, 180)
        def add(opacity, **params):
            return layer(kind, strength*jitter(opacity, opacity*.48), **params)

        if kind == 'Adjust':
            return add(100, brightness=jitter(1, 11), contrast=jitter(contrast, 20),
                       saturation=max(-100, jitter(saturation, 40)), warmth=jitter(0, 23))
        if kind == 'Color Balance':
            values = {}
            for tone, color in zip(photo.TONES, (dark, mid, light)):
                rgb = fx.rgb(color)
                values.update(zip(photo.BALANCE[tone], [jitter(v*52, 8) for v in rgb-rgb.mean()]))
            return add(92, **values)
        if kind == 'RGB Curves':
            return add(86, curve_master_0=jitter(8, 6), curve_master_1=jitter(-3, 8),
                       curve_master_3=jitter(5, 6), curve_master_4=-rng.randint(1, 9))
        if kind == 'Gradient Map':
            return add(72 if style in ('Experimental', 'Artistic') else 39, color=dark,
                       second=mid, third=light, midpoint=jitter(48, 23))
        if kind == 'Pattern':
            print_style = style == 'Print'
            pattern = rng.choice(['Halftone', 'Dots', 'Stripes'] if print_style else fx.PATTERNS)
            return add(66 if print_style else 36, pattern=pattern,
                       mask='All' if print_style else rng.choice(['Borders', 'Shadows', 'Midtones']),
                       color=dark if print_style else light, blend='Multiply' if print_style else 'Screen',
                       spacing=rng.randint(12, 32) if print_style else rng.randint(19, 85),
                       angle=angle, width=87 if pattern == 'Halftone' else rng.randint(8, 35))
        if kind == 'Vignette':
            return add(55, blend='Multiply', color=dark, width=rng.randint(40, 75), feather=68)
        if kind == 'Gradient':
            return add(54, color=dark, second=light, angle=angle, blend='Soft light')
        if kind == 'Fill':
            return add(46, color=mid, mask=rng.choice(['Midtones', 'Shadows']), blend='Color', feather=38)
        if kind == 'Blur':
            return add(56, mask='Borders', radius=rng.randint(5, 24), feather=72)
        if kind == 'Posterize':
            return add(72, levels=rng.randint(3, 9))
        if kind in ('Film Grain', 'Texture Overlay'):
            return add(62, amount=rng.randint(15, 43), texture=rng.choice(photo.TEXTURES),
                       seed=rng.randrange(1000000), grain_size=rng.randint(1, 4))
        if kind == 'LUT':
            return add(56, lut=rng.choice(photo.LUTS[:-1]))
        if kind == 'Light Leaks':
            return add(74, color=mid, angle=angle, width=rng.randint(35, 87), amount=65)
        if kind == 'Chromatic Aberration':
            return add(77, angle=angle, amount=rng.randint(18, 68))
        if kind in ('Edge Glow', 'Bloom'):
            return add(80, color=mid, radius=rng.randint(4, 24), amount=rng.randint(36, 80),
                       threshold=rng.randint(4, 26) if kind == 'Edge Glow' else rng.randint(48, 76))
        raise ValueError(kind)

    choices = ['Fill', 'Color Balance', 'RGB Curves', 'LUT', 'Gradient', 'Gradient Map',
               'Bloom', 'Light Leaks', 'Vignette', 'Film Grain', 'Texture Overlay', 'Pattern']
    if rng.random() < c*.55:
        choices.extend(['Chromatic Aberration', 'Posterize', 'Edge Glow'])
    forbidden = set()
    if not patterns:
        forbidden.add('Pattern')
    if not gradients:
        forbidden.update(['Gradient', 'Gradient Map'])
    if not blur:
        forbidden.update(['Blur', 'Bloom', 'Edge Glow'])
    rng.shuffle(choices)
    order = [k for k in dict.fromkeys(['Adjust', *signature, *choices]) if k not in forbidden]
    free = count - sum(p['locked'] for p in base['layers']) - int(skin) - int(detail)
    stack = [make(k) for k in order[:max(1, free)]]
    if len(stack) < free:
        stack.extend(make(rng.choice(order[1:])) for _ in range(free-len(stack)))
    # Keep strength bounded when stacking many effects.
    for p in stack[1:]:
        p['opacity'] = round(p['opacity']*min(1, 7/len(stack)))
    stack.reverse()
    protect(stack, skin, detail)
    return finish(style, stack, base)


def vary(seed, parents, creativity=55, refine=False, locks=()):
    """The first parent supplies the locked positions and optional property locks."""
    rng = random.Random(seed)
    base = parents[0]
    keys = {key for group in locks if group in LOCK_GROUPS for key in LOCK_GROUPS[group]}
    strength = creativity/100 * (.22 if refine else 1)
    available = [[p for p in parent['layers'] if not p['locked']] for parent in parents]
    if any(not group for group in available):
        raise ValueError('Each parent needs at least one unlocked layer.')
    stack = []
    order = 'Layer order' in locks
    length = len(available[0]) if order else max(len(parents), len(available[0]))
    if len(parents) > fx.MAX_LAYERS - sum(p['locked'] for p in base['layers']):
        raise ValueError('Choose fewer effects. Each parent needs a slot in the 50-layer stack.')
    if order and len(parents) > length:
        raise ValueError('Unlock Layer order to combine more effects than the first design has available layers.')
    offset = rng.randrange(len(parents))
    for i in range(length):
        first = available[0][i % len(available[0])]
        group = available[(i+offset) % len(parents)]
        donor = group[i % len(group)]
        if order and len(parents) > 1:
            donor = next((p for p in group if p['kind'] == first['kind']), first)
        item = donor.copy()
        kind = item['kind']
        fields = dict(opacity=28)
        if kind == 'Adjust':
            fields.update(brightness=12, saturation=35, contrast=23, warmth=19, hue=27)
        if kind == 'Pattern':
            fields.update(spacing=23, width=16, angle=38)
            if not refine and rng.random() < strength*.55:
                item['pattern'] = rng.choice(fx.PATTERNS)
        if kind in ('Blur', 'Sharpen', 'Bloom', 'Edge Glow'):
            fields['radius'] = 12
        if kind in ('Bloom', 'Film Grain', 'Edge Glow', 'Light Leaks', 'Texture Overlay', 'Chromatic Aberration', 'Noise'):
            fields['amount'] = 25
        if kind == 'Noise':
            fields['grain_size'] = 4
        if kind == 'Transform':
            fields.update(rotation=12, offset_x=6, offset_y=6)
        if kind == 'Artifacts and Distortions':
            if item['artifact'] == 'JPEG compression':
                fields['quality'] = 15
            elif item['artifact'] in ('Pixelation', 'Chroma bleed'):
                fields['scale'] = 12
            else:
                fields['distortion'] = 22
        if kind in ('Gradient', 'Light Leaks', 'Chromatic Aberration'):
            fields['angle'] = 40
        if kind in ('Vignette', 'Light Leaks'):
            fields['width'] = 22
        if kind == 'Gradient Map':
            fields['midpoint'] = 20
        if kind == 'Selective Color':
            fields['tolerance'] = 14
        if kind == 'Posterize':
            fields['levels'] = 5
        if kind == 'RGB Curves':
            fields.update(dict.fromkeys(photo.CURVES['Master'], 10))
        if kind == 'Color Balance':
            for group_keys in photo.BALANCE.values():
                fields.update(dict.fromkeys(group_keys, 13))
        for key, scale in fields.items():
            delta = round(rng.uniform(-scale, scale)*strength)
            item[key] = int(np.clip(item[key]+delta, *fx.RANGES[key]))
        hue = rng.uniform(-.23, .23)*strength
        for key in ('color', 'second', 'third'):
            item[key] = rotate(item[key], hue)
        if kind in ('Pattern', 'Fill', 'Gradient') and not refine and rng.random() < strength*.4:
            item['blend'] = rng.choice(['Soft light', 'Overlay', 'Color', 'Screen', 'Multiply'])
        for key in keys:
            item[key] = first[key]
        if 'Patterns' in locks and first['kind'] == 'Pattern':
            item['kind'] = 'Pattern'
        stack.append(item)
    if not locks and len(stack) > 1 and not refine and rng.random() < strength*.55:
        i = rng.randrange(len(stack)-1)
        stack[i], stack[i+1] = stack[i+1], stack[i]
    action = 'Blend' if len(parents) > 1 else 'Refine' if refine else 'Variation'
    return finish(action, stack, base)


def analyze(image):
    """Measure a single reference without needing or retaining the target photo."""
    a = fx.pixels(image)
    light = fx.luminance(a)
    visible = np.asarray(image.convert('RGBA').getchannel('A')) > 32
    if not visible.any():
        raise ValueError('The reference is fully transparent.')
    sample = a[visible]
    values = light[visible]
    order = values.argsort()
    colors = [hex_color(sample[part].mean(axis=0)) for part in
              np.array_split(order, 3) if len(part)]
    while len(colors) < 3:
        colors.append(colors[-1])
    h, w = light.shape
    y, x = np.ogrid[-1:1:complex(h), -1:1:complex(w)]
    d = np.hypot(x, y)
    center, rim = values[d[visible] < .55], values[d[visible] > 1]
    falloff = float(center.mean()-rim.mean()) if center.size and rim.size else 0
    blurred = np.asarray(fx.as_image(light).filter(ImageFilter.GaussianBlur(1)), np.float32)/255
    high_freq = abs(light-blurred)
    # Look for a narrow periodic peak above its local frequency background.
    pattern = None
    if min(h, w) >= 64:
        window = np.hanning(h)[:, None]*np.hanning(w)
        spectrum = abs(np.fft.rfft2((light-blurred)*window))
        fy, fx_axis = np.fft.fftfreq(h)[:, None], np.fft.rfftfreq(w)[None, :]
        freq = np.hypot(fx_axis, fy)
        spectrum[(freq < .03) | (freq > .4)] = 0
        i, j = np.unravel_index(spectrum.argmax(), spectrum.shape)
        if spectrum[i, j] > max(30*spectrum.mean(), h*w*.0008):
            spacing = int(round(1000/(freq[i, j]*min(h, w))))
            angle = int(round(np.degrees(np.arctan2(fy[i, 0], fx_axis[0, j]))))
            pattern = (min(200, spacing), angle)
    # Estimate a broad color gradient from opposite sides without using brightness.
    chroma = sample - values[:, None]
    gradient = None
    best = .07
    for axis, angle in [(np.broadcast_to(x, light.shape), 0), (np.broadcast_to(y, light.shape), 90)]:
        coord = axis[visible]
        left, right = chroma[coord < -.35], chroma[coord > .35]
        if min(len(left), len(right)) < len(sample)*.12:
            continue
        start, end = left.mean(axis=0), right.mean(axis=0)
        score = float(np.linalg.norm(start-end))
        if score > best:
            gradient = (hex_color(.5+1.55*start), hex_color(.5+1.55*end), angle)
            best = score
    return dict(colors=colors, gradient=gradient, tones=np.quantile(values, [.04, .25, .5, .75, .96]).tolist(),
                saturation=float(np.ptp(sample, axis=1).mean()), falloff=falloff,
                detail=float(high_freq[visible].mean()), grain=float(np.median(high_freq[visible])),
                pattern=pattern)


def from_reference(stats, base, intensity=75, skin=False, detail=False, patterns=True,
                   gradients=True, blur=True):
    """Approximate the tonal distribution with a fixed set of editable layers."""
    dark, middle, light = stats['colors']
    sat = stats['saturation']
    def scale(opacity):
        return round(intensity*opacity/100)
    offsets = [round(100*(v-i/4)) for i, v in enumerate(stats['tones'])]
    stack = [layer('RGB Curves', scale(74), name='Tonal distribution',
                   **dict(zip(photo.CURVES['Master'], offsets))),
             layer('Adjust', scale(86), name='Color intensity',
                   saturation=int(np.clip(round(310*sat-77), -100, 90)))]
    if gradients:
        stack.append(layer('Gradient Map', scale(69), name='Reference palette',
                           color=dark, second=middle, third=light))
    casts = {}
    for tone, color in zip(photo.TONES, stats['colors']):
        rgb = fx.rgb(color)
        casts.update(zip(photo.BALANCE[tone], [round(float(c)*48) for c in rgb-rgb.mean()]))
    stack.append(layer('Color Balance', scale(80), name='Tonal color casts', **casts))
    if gradients and stats['gradient']:
        first, second, angle = stats['gradient']
        stack.append(layer('Gradient', scale(74), name='Directional color', blend='Color',
                           color=first, second=second, angle=angle))
    if stats['falloff'] > .045:
        stack.append(layer('Vignette', scale(min(70, stats['falloff']*150)),
                           width=52, feather=65, blend='Multiply'))
    if stats['detail'] > .035:
        stack.append(layer('Sharpen', scale(45), radius=2))
    elif blur and stats['detail'] < .012:
        stack.append(layer('Bloom', scale(32), amount=40, radius=12))
    if stats['grain'] > .014:
        stack.append(layer('Film Grain', scale(45), amount=24))
    if patterns and stats['pattern']:
        spacing, angle = stats['pattern']
        stack.append(layer('Pattern', scale(21), name='Periodic texture', spacing=spacing,
                           angle=angle, width=32, blend='Soft light', color=light))
    stack.reverse()
    protect(stack, skin, detail)
    return finish('Reference look', stack, base)
