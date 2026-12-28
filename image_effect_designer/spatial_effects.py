"""Transform, noise and artifact layers shared by the editor and batch renderer."""
from io import BytesIO

import numpy as np
from PIL import Image

NOISE = ['Gaussian', 'Color Gaussian', 'Uniform', 'Speckle', 'Salt and pepper',
         'Horizontal bands', 'Clouds']
DISTORTIONS = ['Block glitch', 'Scanline jitter', 'Wave', 'Ripple', 'Swirl', 'Lens distortion']
ARTIFACTS = ['JPEG compression', 'Pixelation', 'Chroma bleed'] + DISTORTIONS
EDGES = ['Wrap', 'Mirror', 'Clamp']
DEFAULTS = dict(offset_x=0, offset_y=0, rotation=0, flip_x=False, flip_y=False,
                edge='Wrap', noise=NOISE[0], artifact=ARTIFACTS[0], quality=12,
                scale=30, distortion=30)
RANGES = dict(offset_x=(-100, 100), offset_y=(-100, 100), rotation=(-180, 180),
              quality=(1, 100), scale=(1, 200), distortion=(-100, 100))
CHOICES = dict(noise=NOISE, artifact=ARTIFACTS, edge=EDGES)


def noise(a, p, unit):
    rng = np.random.default_rng(p['seed'])
    h, w = a.shape[:2]
    mode = p['noise']
    strength = p['amount']/100
    size = p['grain_size']*unit
    if mode == 'Clouds':
        size *= 20

    def plane():
        shape = (max(1, round(h/max(1, size))), max(1, round(w/max(1, size))))
        if mode == 'Horizontal bands':
            shape = (shape[0], 1)
        if mode in ('Uniform', 'Salt and pepper'):
            data = rng.random(shape, dtype=np.float32)
        else:
            data = rng.standard_normal(shape, dtype=np.float32)
        if shape != (h, w):
            method = Image.Resampling.NEAREST if mode == 'Salt and pepper' else Image.Resampling.BILINEAR
            data = np.asarray(Image.fromarray(data).resize((w, h), method))
        return data

    if mode == 'Color Gaussian':
        return a + np.stack([plane() for _ in range(3)], axis=-1)*(strength*.32)
    field = plane()[..., None]
    if mode == 'Salt and pepper':
        return np.where(field < strength*.25, 0., np.where(field > 1-strength*.25, 1., a))
    if mode == 'Uniform':
        field = (field-.5)*3
    if mode == 'Speckle':
        return a*(1+field*strength*.65)
    return a + field*(strength*.32)


def compression(a, p, unit):
    """Run an actual JPEG round trip, or decimate pixel or chroma resolution."""
    image = Image.fromarray(np.rint(a*255).astype('uint8'))
    if p['artifact'] == 'JPEG compression':
        with BytesIO() as stream:
            image.save(stream, 'JPEG', quality=p['quality'], subsampling=2)
            with Image.open(stream) as decoded:
                return np.asarray(decoded, np.float32)/255
    block = max(2, round(p['scale']*unit))
    small = tuple(max(1, round(n/block)) for n in image.size)

    def reduce(channel, method):
        return channel.resize(small, Image.Resampling.BOX).resize(image.size, method)

    if p['artifact'] == 'Pixelation':
        result = reduce(image, Image.Resampling.NEAREST)
    else:
        y, cb, cr = image.convert('YCbCr').split()
        result = Image.merge('YCbCr', (y, reduce(cb, Image.Resampling.BILINEAR),
                                      reduce(cr, Image.Resampling.BILINEAR))).convert('RGB')
    return np.asarray(result, np.float32)/255


def indices(coords, length, edge):
    if edge == 'Mirror':
        span = max(1, length-1)
        coords = span - np.abs(coords % (2*span) - span)
    if edge == 'Wrap':
        coords = coords % length
    else:
        coords = coords.clip(0, length-1)
    low = coords.astype(np.intp)
    fraction = coords-low.astype(np.float32)
    high = low+1
    if edge == 'Wrap':
        high %= length
        low %= length
    else:
        high = high.clip(max=length-1)
    return low, high, fraction[..., None]


def moves_pixels(p):
    return p['kind'] == 'Transform' or (
        p['kind'] == 'Artifacts and Distortions' and p['artifact'] in DISTORTIONS)


def move_pixels(a, alpha, p, unit):
    if alpha is None:
        return remap(a, p, unit), None
    # Interpolate premultiplied colors to avoid halos at transparent edges.
    rgba = np.dstack((a*alpha[..., None], alpha))
    moved = remap(rgba, p, unit)
    moved_alpha = moved[..., 3].copy()
    return moved[..., :3]/np.maximum(moved_alpha[..., None], 1e-8), moved_alpha


def remap(a, p, unit):
    """Inverse mapping in strips bounds temporary memory on full-size exports."""
    h, w = a.shape[:2]
    mode = 'Transform' if p['kind'] == 'Transform' else p['artifact']
    edge = p['edge']
    dx, dy = w*p['offset_x']/100, h*p['offset_y']/100
    if mode == 'Transform':
        if p['flip_x']:
            a = a[:, ::-1]
        if p['flip_y']:
            a = a[::-1]
        if not p['rotation'] and dx.is_integer() and dy.is_integer():
            if not dx and not dy:
                return a
            if edge == 'Wrap':
                return np.roll(a, (int(dy), int(dx)), axis=(0, 1))
    angle = np.deg2rad(p['rotation'])
    c, s = float(np.cos(angle)), float(np.sin(angle))
    cx, cy = (w-1)/2, (h-1)/2
    x = np.arange(w, dtype=np.float32)[None, :]-cx
    strength = p['distortion']/100
    size = max(1., p['scale']*unit)
    radius = min(h, w)/2
    result = np.empty_like(a)
    rng = np.random.default_rng(p['seed'])
    strip = max(1, 131072//w)
    if mode in ('Scanline jitter', 'Block glitch'):
        cols = 1 if mode == 'Scanline jitter' else int(np.ceil(w/size))
        shifts = rng.standard_normal((int(np.ceil(h/size)), cols), dtype=np.float32)
        if mode == 'Block glitch':
            shifts[np.abs(shifts) < 1] = 0
        shifts *= strength*w*.12
    for start in range(0, h, strip):
        stop = min(start+strip, h)
        y = np.arange(start, stop, dtype=np.float32)[:, None]-cy
        if mode == 'Transform':
            u = (x-dx)*c + (y-dy)*s
            v = (y-dy)*c - (x-dx)*s
        elif mode in ('Scanline jitter', 'Block glitch'):
            rows = (np.arange(start, stop)/size).astype(int)
            columns = 0 if cols == 1 else (np.arange(w)/size).astype(int)
            u, v = x + shifts[rows[:, None], columns], y
        elif mode == 'Wave':
            u, v = x + np.sin(y*(2*np.pi/size))*strength*radius*.15, y
        else:
            r = np.hypot(x, y)/radius
            if mode == 'Swirl':
                theta = strength*np.pi*np.maximum(1-r, 0)**2
                cos, sin = np.cos(theta), np.sin(theta)
                u, v = x*cos + y*sin, y*cos - x*sin
            else:
                if mode == 'Ripple':
                    factor = 1 + strength*.15*np.sin(r*(2*np.pi*radius/size))/(r+.2)
                else:
                    factor = 1 + strength*.5*r*r/(1+r*r)
                u, v = x*factor, y*factor
        x0, x1, fx = indices(u+cx, w, edge)
        y0, y1, fy = indices(v+cy, h, edge)
        top = a[y0, x0]*(1-fx) + a[y0, x1]*fx
        bottom = a[y1, x0]*(1-fx) + a[y1, x1]*fx
        result[start:stop] = top*(1-fy) + bottom*fy
    return result
