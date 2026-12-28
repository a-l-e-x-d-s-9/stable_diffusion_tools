"""Effect format and renderer. Layer zero is the top of the stack."""
import json
import re
from datetime import datetime
from pathlib import Path

import photographic as photo
import spatial_effects as spatial
import numpy as np
from PIL import Image, ImageColor, ImageEnhance, ImageFilter, ImageOps, PngImagePlugin

MAX_LAYERS = 50
EXTENSIONS = {'.jpg', '.jpeg', '.png', '.webp', '.bmp', '.tif', '.tiff', '.avif', '.gif'}
INPUTS = ['Composite', 'Original', 'Custom image']
MASKS = ['All', 'Shadows', 'Midtones', 'Highlights', 'Luminance range',
         'Saturated', 'Muted', 'Near color', 'Edges', 'Center', 'Borders', 'Skin tones']
BLENDS = ['Normal', 'Darken', 'Multiply', 'Color burn', 'Lighten', 'Screen',
          'Color dodge', 'Overlay', 'Soft light', 'Hard light', 'Difference',
          'Exclusion', 'Hue', 'Saturation', 'Color', 'Luminosity']
LEGACY_PATTERNS = ['Stripes', 'Dots', 'Grid', 'Checkerboard', 'Rings']
PATTERNS = LEGACY_PATTERNS + [
    'Staggered dots', 'Squares', 'Diamonds', 'Crosses', 'Waves', 'Chevrons',
    'Bricks', 'Honeycomb', 'Triangle grid', 'Spiral', 'Halftone', 'Dashes',
]
KINDS = ['Adjust', 'Fill', 'Gradient', 'Vignette', 'Blur', 'Sharpen', 'Image', 'Pattern'] + photo.KINDS + [
    'Transform', 'Noise', 'Artifacts and Distortions']
RANGES = dict(opacity=(0, 100), brightness=(-100, 100), contrast=(-100, 100),
              saturation=(-100, 200), hue=(-180, 180), warmth=(-100, 100),
              radius=(1, 100), spacing=(2, 200), width=(1, 99), angle=(-180, 180),
              low=(0, 100), high=(0, 100), tolerance=(1, 100), feather=(0, 100), **photo.RANGES, **spatial.RANGES)


def layer(kind='Adjust'):
    colors = {'Gradient Map': ('#142141', '#ac6268'), 'Selective Color': ('#dd4540', '#3c9cbb')}
    first, second = colors.get(kind, ('#000000' if kind == 'Vignette' else '#ff9242', '#5154cc'))
    return dict(**photo.DEFAULTS, **spatial.DEFAULTS, locked=False, kind=kind, pattern='Stripes', name='', visible=True, source='Custom image' if kind == 'Image' else 'Composite',
                path='', mask='All', invert=False, blend='Normal',
                opacity=40 if kind in ['Pattern', 'Fill', 'Vignette', 'Gradient'] else 100,
                color=first, second=second,
                sample='#ff9242', brightness=0, contrast=0, saturation=0, hue=0, warmth=0,
                radius=8, spacing=40, width=30, angle=45, low=25, high=75, tolerance=25, feather=15)


def new_effect():
    return dict(name=datetime.now().strftime('Effect_%Y%m%d_%H%M%S'), layers=[layer()])


def validate(data):
    if not isinstance(data, dict) or not isinstance(data.get('name'), str):
        raise ValueError('Missing effect name')
    layers = data.get('layers')
    if not isinstance(layers, list) or len(layers) > MAX_LAYERS:
        raise ValueError(f'Expected a list of up to {MAX_LAYERS} layers')
    result = []
    for raw in layers:
        if not isinstance(raw, dict):
            raise ValueError('Invalid layer')
        if raw.get('kind') in LEGACY_PATTERNS:
            raw = dict(raw, kind='Pattern', pattern=raw['kind'])
        item = layer()
        for key, default in item.items():
            value = raw.get(key, default)
            if type(value) is not type(default):
                raise ValueError(f'Invalid {key}')
            if key in RANGES and not RANGES[key][0] <= value <= RANGES[key][1]:
                raise ValueError(f'Out of range: {key}')
            if key in ('color', 'second', 'third', 'sample') and not re.fullmatch('#[0-9a-fA-F]{6}', value):
                raise ValueError('Expected #rrggbb')
            item[key] = value
        for key, choices in dict(kind=KINDS, pattern=PATTERNS, source=INPUTS, blend=BLENDS, mask=MASKS, lut=photo.LUTS, texture=photo.TEXTURES,
                                 **spatial.CHOICES).items():
            if item[key] not in choices:
                raise ValueError(f'Unknown {key}')
        result.append(item)
    return dict(name=data['name'], layers=result)


def write_json(path, data):
    from tempfile import NamedTemporaryFile
    with NamedTemporaryFile('w', dir=path.parent, delete=False, encoding='utf8') as f:
        f.write(json.dumps(data, indent=2))
    Path(f.name).replace(path)


def rgb(color):
    return np.array(ImageColor.getrgb(color), np.float32) / 255


def pixels(image):
    return np.asarray(image.convert('RGB'), dtype=np.float32) / 255


def as_image(a):
    return Image.fromarray(np.rint(a * 255).astype('uint8'))


def clip(x):
    return np.clip(x, 0, 1)


def luminance(a):
    return .299*a[..., 0] + .587*a[..., 1] + .114*a[..., 2]


def set_lum(c, light):
    # Non-separable blend modes, with gamut clipping around the target luminance.
    delta = c - luminance(c)[..., None]
    scale = np.minimum(light / np.maximum(-delta.min(-1), 1e-7),
                       (1-light) / np.maximum(delta.max(-1), 1e-7))
    return light[..., None] + delta * clip(scale)[..., None]


def blend(a, b, mode):
    if mode == 'Normal':
        return b
    if mode == 'Darken':
        return np.minimum(a, b)
    if mode == 'Multiply':
        return a*b
    if mode == 'Color burn':
        return np.where(a == 1, 1, 1-clip((1-a)/np.maximum(b, 1e-7)))
    if mode == 'Lighten':
        return np.maximum(a, b)
    if mode == 'Screen':
        return 1-(1-a)*(1-b)
    if mode == 'Color dodge':
        return np.where(a == 0, 0, clip(a/np.maximum(1-b, 1e-7)))
    if mode in ('Overlay', 'Hard light'):
        return np.where((a if mode == 'Overlay' else b) <= .5, 2*a*b, 1-2*(1-a)*(1-b))
    if mode == 'Soft light':
        d = np.where(a <= .25, ((16*a-12)*a+4)*a, np.sqrt(a))
        return np.where(b <= .5, a-(1-2*b)*a*(1-a), a+(2*b-1)*(d-a))
    if mode == 'Difference':
        return abs(a-b)
    if mode == 'Exclusion':
        return a+b-2*a*b
    if mode == 'Luminosity':
        return set_lum(a, luminance(b))
    if mode == 'Color':
        return set_lum(b, luminance(a))
    hue, sat = (b, a) if mode == 'Hue' else (a, b)
    ratio = np.ptp(sat, axis=-1) / np.maximum(np.ptp(hue, axis=-1), 1e-7)
    return set_lum((hue-hue.min(-1, keepdims=True))*ratio[..., None], luminance(a))


def mask_for(a, p, radial):
    mode = p['mask']
    f = max(.00001, p['feather']/100)

    def ramp(x):
        t = clip(.5 + x/f)
        return t*t*(3-2*t)

    if mode == 'All':
        m = 1.
    elif mode in ('Center', 'Borders'):
        m = ramp(radial()-.7)
        if mode == 'Center':
            m = 1-m
    elif mode in ('Saturated', 'Muted'):
        m = ramp(np.ptp(a, axis=-1)-p['tolerance']/100)
        if mode == 'Muted':
            m = 1-m
    elif mode == 'Skin tones':
        # Soft chroma selection in YCbCr. This is a color heuristic, not face detection.
        y = luminance(a)
        cb, cr = (a[..., 2]-y)*.564, (a[..., 0]-y)*.713
        distance = ((cb+.075)/.10)**2 + ((cr-.105)/.10)**2
        m = ramp((1-distance)*.25)*ramp(y-.055)
    elif mode == 'Near color':
        m = ramp(p['tolerance']/100 - np.sqrt(np.mean((a-rgb(p['sample']))**2, axis=-1)))
    else:
        y = luminance(a)
        if mode == 'Edges':
            edges = as_image(y).filter(ImageFilter.FIND_EDGES)
            m = ramp(np.asarray(edges, np.float32)/255-p['tolerance']/100)
            m[[0, -1], :] = m[:, [0, -1]] = 0
        elif mode == 'Shadows':
            m = ramp(.33-y)
        elif mode == 'Highlights':
            m = ramp(y-.67)
        else:
            lo, hi = (.25, .75) if mode == 'Midtones' else sorted((p['low']/100, p['high']/100))
            m = ramp(y-lo)*ramp(hi-y)
    return 1-m if p['invert'] else m


def paint(a, p, radial, x, y, unit):
    kind = p['kind']
    if kind == 'Noise':
        return clip(spatial.noise(a, p, unit)), 1.
    if kind == 'Artifacts and Distortions':
        return spatial.compression(a, p, unit), 1.
    if kind in photo.KINDS:
        palette = [rgb(p[key]) for key in ('color', 'second', 'third')]
        return clip(photo.transform(a, p, x, y, unit, palette, luminance(a))), 1.
    if kind == 'Image':
        return a, 1.
    if kind in ['Blur', 'Sharpen', 'Adjust']:
        im = as_image(a)
        radius = p['radius']*unit
        if kind == 'Blur':
            im = im.filter(ImageFilter.GaussianBlur(radius))
        elif kind == 'Sharpen':
            im = im.filter(ImageFilter.UnsharpMask(radius, 150, 2))
        else:
            for key, cls in [('brightness', ImageEnhance.Brightness),
                             ('contrast', ImageEnhance.Contrast), ('saturation', ImageEnhance.Color)]:
                if p[key]:
                    im = cls(im).enhance(1+p[key]/100)
            if p['hue']:
                h, s, v = im.convert('HSV').split()
                h = h.point([(i+round(p['hue']*256/360)) % 256 for i in range(256)])
                im = Image.merge('HSV', (h, s, v)).convert('RGB')
        out = pixels(im)
        if kind == 'Adjust' and p['warmth']:
            out = clip(out + np.array([1, .2, -1], np.float32)*(p['warmth']/300))
        return out, 1.
    color = rgb(p['color'])
    if kind == 'Fill':
        return color, 1.
    if kind == 'Vignette':
        return color, clip((radial()-p['width']/100)/max(.01, p['feather']/100))
    angle = np.deg2rad(p['angle'])
    c, s = float(np.cos(angle)), float(np.sin(angle))
    horizontal = x*c+y*s
    if kind == 'Gradient':
        span = abs(c)*a.shape[1]+abs(s)*a.shape[0]
        return color + (.5+horizontal[..., None]/span)*(rgb(p['second'])-color), 1.
    period = p['spacing']*unit
    if p['pattern'] == 'Rings':
        u, v = np.hypot(x, y)/period, None
    else:
        u, v = horizontal/period, (y*c-x*s)/period
    return color, pattern_coverage(p['pattern'], u, v, period, p['width']/200, a)


def pattern_coverage(style, u, v, period, radius, source):
    # Coordinates are measured in repeats. Soften boundaries over one pixel.
    def distance(t):
        return abs(t - np.rint(t))

    if style == 'Checkerboard':
        return (np.floor(u)+np.floor(v)) % 2
    if style in ('Stripes', 'Rings'):
        d = distance(u)
    elif style == 'Spiral':
        d = distance(np.hypot(u, v) - np.arctan2(v, u)/(2*np.pi))
    elif style == 'Waves':
        d = distance(v + .27*np.sin(np.pi*u))
    elif style == 'Chevrons':
        d = distance(v + 2*distance(u/2))
    elif style == 'Triangle grid':
        diagonal = .8660254*u
        d = np.minimum(distance(v), np.minimum(distance(diagonal+.5*v), distance(diagonal-.5*v)))
    elif style == 'Honeycomb':
        # A hexagonal cell is the intersection of three strips at 60 degrees.
        def hex_radius(x, y):
            return np.maximum(x, .5*x + .8660254*y)

        x, y = distance(u), distance(v/1.7320508)*1.7320508
        d = .5 - np.minimum(hex_radius(x, y), hex_radius(.5-x, .8660254-y))
    elif style in ('Bricks', 'Dashes'):
        x = distance(u/2 + .5*np.floor(v))*2
        if style == 'Bricks':
            d = np.minimum(x, distance(v))
        else:
            d = np.hypot(np.maximum(x-.5, 0), distance(v-.5))
    else:
        if style == 'Staggered dots':
            u = u + .5*np.rint(v)
        x, y = distance(u), distance(v)
        if style == 'Grid':
            d = np.minimum(x, y)
        elif style == 'Squares':
            d = np.maximum(x, y)
        elif style == 'Diamonds':
            d = x+y
        elif style == 'Crosses':
            d = np.maximum(np.minimum(x, y), np.maximum(x, y)-.22)
        elif style in ('Dots', 'Staggered dots', 'Halftone'):
            d = np.hypot(x, y)
            if style == 'Halftone':
                radius = radius * np.sqrt(1-clip(luminance(source)))
        else:
            raise ValueError(f'Unknown pattern: {style}')
    return clip(.5+(radius-d)*period)


def load(path, limit=None):
    with Image.open(path) as im:
        if limit:
            im.draft('RGB', (limit, limit))
        im = ImageOps.exif_transpose(im)
        if limit:
            im.thumbnail((limit, limit), Image.Resampling.LANCZOS)
        return im.convert('RGBA')


def uses_seed(p):
    return p['kind'] in ('Noise', 'Film Grain', 'Texture Overlay') or (
        p['kind'] == 'Artifacts and Distortions' and p['artifact'] in ('Block glitch', 'Scanline jitter'))


def render(im, layers, *, preview_path=None):
    w, h = im.size
    x = (np.arange(w, dtype=np.float32)-(w-1)/2)[None, :]
    y = (np.arange(h, dtype=np.float32)-(h-1)/2)[:, None]
    def radial():
        return np.hypot(x/(w/2), y/(h/2))

    base = original = pixels(im)
    unit = min(w, h)/1000
    original_alpha = None
    if 'A' in im.getbands() and any(spatial.moves_pixels(p) for p in layers):
        channel = im.getchannel('A')
        if channel.getextrema()[0] < 255:
            original_alpha = np.asarray(channel, np.float32)/255
    base_alpha = original_alpha
    for index, p in enumerate(reversed(layers)):
        if not p['visible'] or not p['opacity']:
            continue
        if p['random_seed'] and uses_seed(p):
            # Keep previews steady while editing. For export, default_rng(None)
            # draws new entropy for each layer without mutating shared settings.
            seed = None if preview_path is None else hash((str(preview_path), index)) % (1 << 64)
            p = dict(p, seed=seed)
        a = original if p['source'] == 'Original' else base
        alpha = 1.
        if p['source'] == 'Custom image':
            if not p['path']:
                raise ValueError('Choose a custom image in the layer settings')
            custom = ImageOps.fit(load(p['path']), im.size, Image.Resampling.LANCZOS)
            a = pixels(custom)
            alpha = np.asarray(custom.getchannel('A'), np.float32)/255
        moved_alpha = None
        if spatial.moves_pixels(p):
            coverage = 1.
            if p['source'] == 'Custom image':
                b, alpha = spatial.move_pixels(a, alpha, p, unit)
            else:
                source_alpha = original_alpha if p['source'] == 'Original' else base_alpha
                b, moved_alpha = spatial.move_pixels(a, source_alpha, p, unit)
        else:
            b, coverage = paint(a, p, radial, x, y, unit)
        weight = np.asarray(mask_for(a, p, radial)*coverage*alpha*(p['opacity']/100), np.float32)
        if moved_alpha is not None:
            base_alpha = base_alpha + (moved_alpha-base_alpha)*weight
            weight = weight*moved_alpha/np.maximum(base_alpha, 1e-8)
        base = clip(base + weight[..., None]*(blend(base, b, p['blend'])-base))
    result = as_image(base)
    if 'A' in im.getbands():
        result.putalpha(im.getchannel('A') if base_alpha is original_alpha else as_image(clip(base_alpha)))
    return result


def export(path, folder, layers):
    im = load(path)
    metadata = PngImagePlugin.PngInfo()
    for key, value in im.info.items():
        if isinstance(value, str):
            metadata.add_text(key, value)
    result = render(im, layers)
    # Exclusive creation protects existing outputs, including symlinks.
    target = folder / (path.stem + '.png')
    number = 1
    while True:
        try:
            stream = target.open('xb')
            break
        except FileExistsError:
            number += 1
            target = folder / f'{path.stem}_{number}.png'
    try:
        with stream:
            result.save(stream, 'PNG', pnginfo=metadata, compress_level=2)
    except Exception:
        target.unlink(missing_ok=True)
        raise
    return target
