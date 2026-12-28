"""Color transforms and repeatable, resolution-aware photographic effects."""
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

KINDS = ['RGB Curves', 'Gradient Map', 'Color Balance', 'LUT', 'Film Grain', 'Bloom',
         'Chromatic Aberration', 'Selective Color', 'Posterize', 'Edge Glow',
         'Light Leaks', 'Texture Overlay']
LUTS = ['Warm print', 'Cool film', 'Faded matte', 'Custom .cube']
TEXTURES = ['Paper', 'Dust', 'Scratches', 'Canvas']
CHANNELS = ['Master', 'Red', 'Green', 'Blue']
TONES = ['Shadows', 'Midtones', 'Highlights']
POINTS = ['Black', 'Shadows', 'Midtones', 'Highlights', 'White']
CURVES = {ch: [f'curve_{ch.lower()}_{i}' for i in range(5)] for ch in CHANNELS}
BALANCE = {tone: [f'{tone.lower()}_{ch}' for ch in 'rgb'] for tone in TONES}
RANGES = {key: (-100, 100) for group in [*CURVES.values(), *BALANCE.values()] for key in group}
RANGES.update(amount=(0, 100), threshold=(0, 100), levels=(2, 32), grain_size=(1, 20),
              seed=(0, 999999), midpoint=(1, 99))
DEFAULTS = dict.fromkeys(RANGES, 0)
DEFAULTS.update(amount=35, threshold=64, levels=6, grain_size=2, midpoint=50,
                third='#fcebc2', lut=LUTS[0], cube='', texture=TEXTURES[0], seed=42, random_seed=False)


@lru_cache(maxsize=4)
def read_cube(path, modified):
    """Read standard red-fastest 3D .cube tables. mtime invalidates edited files."""
    size, table = None, []
    with open(path, encoding='utf-8-sig') as stream:
        for line in stream:
            fields = line.partition('#')[0].split()
            if not fields or fields[0] == 'TITLE':
                continue
            if fields[0] == 'LUT_3D_SIZE':
                size = int(fields[1])
                if not 2 <= size <= 65:
                    raise ValueError('Supported 3D LUT sizes are 2 through 65.')
            elif fields[0] in ('DOMAIN_MIN', 'DOMAIN_MAX'):
                if list(map(float, fields[1:])) != [float(fields[0] == 'DOMAIN_MAX')]*3:
                    raise ValueError('Only LUTs with a 0 to 1 input domain are supported.')
            elif size and len(fields) == 3 and len(table) < size**3:
                table.append(tuple(map(float, fields)))
            else:
                raise ValueError('Expected a 3D .cube file.')
    if not size or len(table) != size**3 or not np.isfinite(table).all():
        raise ValueError('Invalid 3D LUT data.')
    return ImageFilter.Color3DLUT(size, table)


def cube_filter(path):
    if not path:
        raise ValueError('Choose a .cube file for the LUT layer.')
    return read_cube(path, Path(path).stat().st_mtime_ns)


@lru_cache(maxsize=3)
def built_in_lut(name):
    def grade(r, g, b):
        if name == 'Warm print':
            return (r*1.07+.025*g, g*.99+.025*r, b*.88+.04*(1-r))
        if name == 'Cool film':
            return (.96*r-.06*(1-g), g+.07*(1-r), b*.94+.13*(1-r))
        return (.77*r+.14, .76*g+.12, .69*b+.17)
    return ImageFilter.Color3DLUT.generate(17, grade)


def curve_table(p):
    points = np.linspace(0, 1, 5)
    x = np.linspace(0, 1, 256)
    def curve(ch, values):
        knots = points + np.array([p[k] for k in CURVES[ch]])/100
        return np.interp(values, points, knots.clip(0, 1))
    return np.array([curve(ch, curve('Master', x)) for ch in CHANNELS[1:]], np.float32)


def texture(p, h, w, unit):
    rng = np.random.default_rng(p['seed'])
    scale = max(1., p['grain_size']*unit)
    shape = (max(1, round(h/scale)), max(1, round(w/scale)))
    if p['kind'] == 'Film Grain' or p['texture'] == 'Paper':
        noise = rng.standard_normal(shape, dtype=np.float32)
        if p['kind'] == 'Texture Overlay':
            noise = .55*noise + .45*np.roll(noise, 1, axis=1)
    elif p['texture'] == 'Dust':
        noise = (rng.random(shape, dtype=np.float32) < .009).astype(np.float32)*4
    elif p['texture'] == 'Scratches':
        lines = rng.random(shape[1]) < .023
        noise = (rng.random(shape, dtype=np.float32)+.25)*lines*4
    else:
        y, x = np.indices(shape, dtype=np.float32)
        if p['random_seed']:
            # Vary the weave's position without changing its spacing.
            x += rng.random()
            y += rng.random()
        noise = np.cos(np.pi*x)+np.cos(np.pi*y)
    if shape != (h, w):
        noise = np.asarray(Image.fromarray(noise).resize((w, h), Image.Resampling.BILINEAR))
    return noise[..., None]*(p['amount']/500)


def transform(a, p, x, y, unit, palette, light):
    kind = p['kind']
    h, w = a.shape[:2]
    amount = p['amount']/100

    def image(data):
        return Image.fromarray(np.rint(data.clip(0, 1)*255).astype('uint8'))

    def blur(data):
        result = image(data).filter(ImageFilter.GaussianBlur(p['radius']*unit))
        return np.asarray(result, np.float32)/255

    if kind == 'RGB Curves':
        table = curve_table(p)
        return np.stack([table[i, np.rint(a[..., i]*255).astype('uint8')] for i in range(3)], axis=-1)
    if kind == 'Gradient Map':
        lo, mid, hi = palette
        stop = p['midpoint']/100
        t = light[..., None]
        return lo + (mid-lo)*np.minimum(t/stop, 1) + (hi-mid)*np.maximum((t-stop)/(1-stop), 0)
    if kind == 'Color Balance':
        result = a.copy()
        for tone, weight in zip(TONES, ((1-light)**2, 2*light*(1-light), light**2)):
            result += weight[..., None]*np.array([p[k] for k in BALANCE[tone]], np.float32)/100
        return result
    if kind == 'LUT':
        lut = cube_filter(p['cube']) if p['lut'] == LUTS[-1] else built_in_lut(p['lut'])
        return np.asarray(image(a).filter(lut), np.float32)/255
    if kind in ('Film Grain', 'Texture Overlay'):
        return a + texture(p, h, w, unit)
    if kind == 'Posterize':
        levels = p['levels']-1
        return np.rint(a*levels)/levels
    if kind == 'Selective Color':
        match, replacement = palette[:2]
        distance = np.sqrt(np.mean((a-match)**2, axis=-1))
        weight = np.clip((p['tolerance']/100-distance)/max(.01, p['feather']/100)+.5, 0, 1)
        return a + weight[..., None]*(replacement-match)
    if kind == 'Chromatic Aberration':
        result = a.copy()
        angle = np.deg2rad(p['angle'])

        def shift(plane, coords):
            low = np.floor(coords).astype(int)
            high = np.minimum(low+1, len(coords)-1)
            fraction = (coords-low).astype(np.float32)
            return (np.take(plane, low, axis=-1)*(1-fraction) +
                    np.take(plane, high, axis=-1)*fraction)

        for index, sign in [(0, 1), (2, -1)]:
            dx, dy = sign*amount*unit*15*np.array([np.cos(angle), np.sin(angle)])
            # Clamp the sampling coordinates at the image boundaries.
            xx = np.clip(np.arange(w)+dx, 0, w-1)
            yy = np.clip(np.arange(h)+dy, 0, h-1)
            plane = a[..., index]
            result[..., index] = shift(shift(plane, xx).T, yy).T
        return result
    if kind == 'Bloom':
        bright = np.clip((light-p['threshold']/100)*4, 0, 1)
        glow = blur(a*bright[..., None])
    elif kind == 'Edge Glow':
        edges = np.asarray(image(light).filter(ImageFilter.FIND_EDGES), np.float32)/255
        edges[[0, -1], :] = edges[:, [0, -1]] = 0
        edges = np.clip(edges-p['threshold']/100, 0, 1)
        glow = (edges*.6 + blur(edges)*2)[..., None]*palette[0]
    elif kind == 'Light Leaks':
        angle = np.deg2rad(p['angle'])
        distance = (x/(w/2)-np.cos(angle))**2+(y/(h/2)-np.sin(angle))**2
        glow = np.exp(-distance/max(.01, (p['width']/80)**2))[..., None]*palette[0]
    else:
        raise ValueError(f'Unknown transform: {kind}')
    return 1-(1-a)*(1-np.minimum(glow*amount*2, 1))
