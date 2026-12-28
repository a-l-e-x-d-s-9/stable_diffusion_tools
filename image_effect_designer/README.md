# Image Effect Designer

A Python and PyQt6 desktop editor for building reusable image effects. Compare
the same layer stack across several photos, toggle the originals, and export
full-resolution PNGs to a separate folder.

## Quick start

From the repository root, use Python 3.10 or newer in a virtual environment.

```bash
python -m pip install -r image_effect_designer/requirements.txt
python image_effect_designer/image_effect_designer.py
```

You can pass a folder or a single image as the last argument. On Linux,
`./image_effect_designer/run_image_effect_designer.sh` uses the repository's
`venv/bin/python` when available and falls back to `python3`.

## Effect library and design shortcuts

Use the **★ Favorites and effects** dropdown above the layer controls to switch
designs. The dropdown shows the selected effect. Use the adjacent arrows or
focus the dropdown and press ↑ or ↓ to cycle through effects across sections.
Favorites come first, followed by presets, saved and loaded files,
then recent designs. Browsing a recent design only prompts for a save if
you edit it. **Browse…** opens a visual gallery. JSON files added to
`presets/` appear the next time you open the list. Saving or loading through
either window remembers a snapshot by file path across restarts.

The star beside the dropdown or on a gallery tile saves a favorite. Editing a
copy leaves the favorite unchanged. **Effect \*** marks unsaved changes. When
switching designs, choose **Save** to write a JSON file, **Discard** to switch
without saving, or **Cancel** to keep editing. Automatic Recent snapshots
do not clear the unsaved indicator.

**Variations** and **Refine** open 12 variations of the current design.
**Combine…** selects the current design as the first parent. Add more from
any page, open **★ Favorites**, change collections with **Library**, or load
multiple JSON files. **Selected** lists the parents in selection order. Click
an entry to remove it or **Clear** to start over. Click **Combine** to mix
the checked effects. Each parent needs one available layer in the 50-layer stack.

Use the mouse wheel over the grid, **Prev** and **Next**, or Page Up and
Page Down to move between pages. In enlarged view, the wheel and Left and
Right arrows step through individual effects across page boundaries.

## Generate effects

Open an image folder and press **Ctrl+G** or click **Generate…**. The gallery
renders 12 candidates locally. Use the Preview menu to switch between the
images selected in the main editor, or **Preview…** to try a different file.
**Original** bypasses the gallery effects for comparison.

1. Pick a style, palette, target layer count, intensity and creativity. Choose
   whether to allow patterns, gradients and blur. **Generate 12** builds a new
   grid. **Surprise me** selects Mixed styles with high creativity.
2. Click a preview to select it. **Ctrl-click** any tile or use **Enlarge**
   to view it at a larger size. Left and Right cycle through the whole
   collection. **Use preview**, **Save JSON…** and **Refine** act on the
   visible effect. Press Esc or Ctrl-click again to restore the grid and
   its selections. **Back** revisits earlier grids. **Regenerate** replaces
   one tile.
3. Select one candidate for **Mutate** or **Refine**. Refine makes smaller
   adjustments. Select two or more candidates for **Combine**. **Current
   effect** starts from the editor stack. **Load JSON…** accepts multiple
   presets to combine. The left panel lets you keep colors, opacity, blend
   modes, pattern settings, or layer order during these operations.
4. **Use selected** loads an editable stack into the main editor in one undo
   step. **Save JSON…** exports a standalone recipe without replacing the
   editor stack. Cancel leaves the editor unchanged.

Generated names describe the visible colors and layers. A short numeric
suffix distinguishes similar recipes. The first seed generates the first tile. Each following tile increments the
seed by one. Pin or enter a seed to repeat the same action with the same
settings, locked layers and parents. Save JSON to retain a result exactly.

Check **Lock** beside a layer name to preserve that layer and its position
during generation. You can still edit it manually. Variations and combinations
use the first selected effect as the source of locks. Locked positions and
protection layers can require more layers than the requested count, up to 50.
**Preserve skin tones** restores original color in a soft range of warm hues.
**Preserve fine detail** restores edge luminance. These controls use color and
edge masks across the whole photo and do not detect faces.

### Extract a look from one reference

Under **Reference image**, click **Choose…**. The gallery shows the reference
and three tonal swatches alongside the estimated effect on your preview.
Change intensity or protection settings and click **Extract style** again, or
select **Refine** to explore nearby looks. Only measurements are used to build
the layers. The reference file is no longer needed after saving the effect.

The estimate uses tone percentiles, color casts, saturation, directional
gradients, corner brightness, fine detail and strong repeating frequencies.
Subject colors and lighting influence the result. Repeating textures may be
approximated with stripes. This cannot recover the original editing recipe.

### Color and photographic layers

| Layer | Controls |
| --- | --- |
| RGB Curves | Select Master, Red, Green or Blue. Drag any of five tonal points vertically. Right-click a point to reset it. |
| Gradient Map | Choose colors for shadows, midtones and highlights and move the midpoint. |
| Color Balance | Adjust red, green and blue independently in three tonal ranges. |
| LUT | Use three built-in looks or a 3D `.cube` file with size 2–65 and a 0–1 input domain. Keep external LUT files in place for export. |
| Selective Color | Sample a color to replace, set its replacement and adjust the range and feather. |
| Film Grain | Set strength, size and a repeatable noise seed. |
| Bloom and Edge Glow | Adjust threshold, radius and amount. Edge Glow also has a tint. |
| Chromatic Aberration | Shift the red and blue channels along a chosen angle. |
| Posterize | Reduce the number of levels per channel. |
| Light Leaks | Set the color, angle and spread of light entering at the edge. |
| Texture Overlay | Choose paper, dust, scratches or canvas. Use an Image layer for your own texture. |

### Transform, noise and artifacts

- **Transform** flips horizontally or vertically, rotates clockwise around the
  center, then offsets the image. Positive X moves right and positive Y moves
  down, as percentages of width and height. The canvas stays the same size.
  **Wrap** repeats the opposite edge, **Mirror** reflects it and **Clamp**
  extends the last pixel. Transparency moves with the image.
- **Noise** offers Gaussian, color Gaussian, uniform, speckle, salt and pepper,
  horizontal bands and clouds. Adjust amount and grain size. Change the seed
  to get another pattern, or keep it for repeatable results at the same size.
- **Artifacts and Distortions** includes JPEG compression, pixelation, chroma
  bleed, block glitch, scanline jitter, wave, ripple, swirl and lens distortion.
  Lower JPEG quality for stronger artifacts. The layer compresses and decodes
  in memory, so exports still use PNG. JPEG blocks can look different at
  preview resolution. Signed distortion strength reverses the direction.

Enable **Random seed per image** on Noise, Film Grain, Texture Overlay,
Block glitch or Scanline jitter to give each exported image a fresh pattern.
This also applies to headless exports. Previews stay steady for the same
image while editing. Exporting again produces a new pattern. Clear the
checkbox to reuse the original numeric seed. This setting is saved per layer
and is independent of the seed used to generate effect recipes.

Use **Opacity** to mix any of these effects with the image underneath. Try a
horizontal flip at 50% for symmetry, or apply noise to shadows only.

## Headless export

Run from the repository root with a saved JSON effect. This mode needs only
NumPy and Pillow. It runs without PyQt6, a display server, or GUI preferences.

```bash
python image_effect_designer/image_effect_designer.py --headless \
  --source "/path/to/images" \
  --target "/path/to/results" \
  --effect "image_effect_designer/presets/08 Comic Press.json"
```

The Linux launcher accepts the same arguments. The target must differ from
the source. It is created if needed. Only supported, non-hidden files directly
inside the source folder are processed. Output uses the same full-resolution
PNG export and numbered filename protection as **Export all**.

Both modes use up to six worker threads by default, limited by available CPUs
and file count. The CLI accepts an optional `--workers 2` to reduce memory
use for large photos or `--workers 1` to process one file at a time. Press
Ctrl+C to stop taking new files and finish active writes.

Progress and errors go to standard error. The final count and elapsed time go
to standard output. Exit codes are 0 for success, 1 for individual file failures,
2 for invalid arguments or startup errors (including an empty folder), and 130
for an interrupted batch. A damaged image does not stop the rest of the batch.

## Preset gallery

Open an image folder and select a design under **Presets** in the effect
dropdown. You can also press **Ctrl+I** to load a JSON file from
[presets](presets/). The first ten presets use one to ten layers.
Each row below shows the same portrait with five different effects.

| [Apricot Light](presets/01%20Apricot%20Light.json) | [Silver Street](presets/02%20Silver%20Street.json) | [Tidal Glass](presets/03%20Tidal%20Glass.json) | [Rosewater](presets/04%20Rosewater.json) | [Red Thread](presets/05%20Red%20Thread.json) |
| :---: | :---: | :---: | :---: | :---: |
| ![Portrait with Apricot Light](../readme_files/image_effect_designer/01.jpg) | ![Portrait with Silver Street](../readme_files/image_effect_designer/02.jpg) | ![Portrait with Tidal Glass](../readme_files/image_effect_designer/03.jpg) | ![Portrait with Rosewater](../readme_files/image_effect_designer/04.jpg) | ![Portrait with Red Thread](../readme_files/image_effect_designer/05.jpg) |

| [Cyanotype](presets/06%20Cyanotype.json) | [Sunset Cinema](presets/07%20Sunset%20Cinema.json) | [Comic Press](presets/08%20Comic%20Press.json) | [After Hours](presets/09%20After%20Hours.json) | [Gilded Eclipse](presets/10%20Gilded%20Eclipse.json) |
| :---: | :---: | :---: | :---: | :---: |
| ![Portrait with Cyanotype](../readme_files/image_effect_designer/06.jpg) | ![Portrait with Sunset Cinema](../readme_files/image_effect_designer/07.jpg) | ![Portrait with Comic Press](../readme_files/image_effect_designer/08.jpg) | ![Portrait with After Hours](../readme_files/image_effect_designer/09.jpg) | ![Portrait with Gilded Eclipse](../readme_files/image_effect_designer/10.jpg) |

### Inside Comic Press

The eight layers in [Comic Press](presets/08%20Comic%20Press.json) combine a
halftone pattern, red dots, shadow hatching, and dark outlines. Toggle the
**Black halftone plate** layer to see how much detail the dots add across the
three previews.

![Three Comic Press previews with the eight layers and blend controls on the right](../readme_files/image_effect_designer/editor.jpg)

### Presets 11–30

| Preset | Layers | Look |
| --- | ---: | --- |
| [11 Pearl Window](presets/11%20Pearl%20Window.json) | 2 | Soft ivory highlights and gently lifted shadows. |
| [12 Juniper Trail](presets/12%20Juniper%20Trail.json) | 3 | Muted forest greens with cool shade and warm sun. |
| [13 Honey on Linen](presets/13%20Honey%20on%20Linen.json) | 4 | Warm matte portrait with fine paper fibers. |
| [14 Rain on Slate](presets/14%20Rain%20on%20Slate.json) | 4 | Steel shadows and crisp wet reflections. |
| [15 Orchard Infrared](presets/15%20Orchard%20Infrared.json) | 5 | False-color foliage against a pastel blue sky. |
| [16 Amber Darkroom](presets/16%20Amber%20Darkroom.json) | 3 | Deep black and amber split toning with a tight vignette. |
| [17 Winter Negative](presets/17%20Winter%20Negative.json) | 3 | Reversed silver tones with a cold violet cast. |
| [18 Blue Hour Ferry](presets/18%20Blue%20Hour%20Ferry.json) | 4 | Indigo twilight with a warm light entering from the right. |
| [19 Velvet Theatre](presets/19%20Velvet%20Theatre.json) | 5 | Crimson shadows and softly lit skin. |
| [20 Expired Slide](presets/20%20Expired%20Slide.json) | 7 | Faded film with orange edge leaks and aged emulsion. |
| [21 Mint Risograph](presets/21%20Mint%20Risograph.json) | 6 | Two inks with a slight registration shift and dotted shadows. |
| [22 Paprika Cutout](presets/22%20Paprika%20Cutout.json) | 6 | Bold red, ochre and cream shapes with crisp dark outlines. |
| [23 Graphite Study](presets/23%20Graphite%20Study.json) | 5 | Pencil contours over pale paper with crosshatched shadows. |
| [24 Indigo Weave](presets/24%20Indigo%20Weave.json) | 4 | Deep indigo and flax with woven highlights. |
| [25 Topographic Tide](presets/25%20Topographic%20Tide.json) | 6 | Turquoise contour bands with fine wave lines. |
| [26 Arcade Signal](presets/26%20Arcade%20Signal.json) | 6 | A curved-screen look with scan lines and RGB fringes. |
| [27 Ultraviolet Wire](presets/27%20Ultraviolet%20Wire.json) | 4 | Violet silhouettes traced with bright cyan edges. |
| [28 Solar Flare](presets/28%20Solar%20Flare.json) | 6 | Fiery yellow cores and red halos fading to near black. |
| [29 Moon Jelly](presets/29%20Moon%20Jelly.json) | 6 | Translucent aqua highlights with concentric rings and lilac haze. |
| [30 Brass Observatory](presets/30%20Brass%20Observatory.json) | 8 | Antique brass on dark green with a geometric border. |

## Designing an effect

1. Open or drop a folder. The browser lists supported, non-hidden images directly
   inside it. Select a thumbnail or use Page Up and Page Down. Double-click to
   open a file externally. Drag the dividers to resize the panes.
2. Enable **3 images** for the selection and its next two neighbors. Ctrl-click
   a thumbnail to add or remove it. Removing images leaves the other previews
   in order without filling empty slots. Adding a fourth drops the oldest.
   A plain click returns to consecutive images.
   **Compare originals** places the original above the edit for landscape
   images and multiple previews. A single portrait or square image appears
   side by side with its edit. Captions show **Original** and **With effect**.
   Hover over a caption to see the file path.
   Export all still processes the entire folder.
3. Start with the Adjust layer or pick a type and click **Add layer**. For example,
   try a Fill with a warm orange, Soft light, 35% opacity and the Midtones mask.
   Add a Pattern layer with the Dots style at 15% opacity and set the mask to Shadows. Click a color swatch
   to preview a new color and enter an exact hex value.
4. Stack up to 50 layers. Layers render bottom to top. Drag a layer or use the arrows. Uncheck it to
   hide it. With the list focused, Ctrl+C, Ctrl+V and Delete edit layers.
   Ctrl+Z and Ctrl+Y undo and redo up to 30 edits.
5. Type a name or click **Generate name** for a descriptive name based on the active layers without changing
   the layers. Use Ctrl+S to save JSON or Ctrl+I to import. Both dialogs remember
   the last successful effect folder across restarts, separately from image output. The Recent section
   keeps the latest version of up to 20 names in the app configuration
   directory. Give variants different names to retain them separately.

## Patterns

Select **Pattern** and click **Add layer**. Choose a thumbnail from **Style** or use
Up and Down to compare styles while keeping the layer settings. Add multiple
Pattern layers to combine designs. Older effects convert automatically on load.

- Lines and curves include Stripes, Waves, Chevrons, Dashes, Rings and Spiral.
- Repeated shapes include Dots, Staggered dots, Squares, Diamonds and Crosses.
- Tiling options include Grid, Checkerboard, Bricks, Honeycomb and Triangle grid.
- Halftone makes larger dots in darker parts of the selected input.

## Color picker

Click any color swatch. Drag around the ring to set hue, then drag in the
triangle toward the pure color, white or black. Switch between HSL, HSV and RGB
for fine adjustments, or paste a six-digit hex code.

Use the eyedropper to the right of any color swatch to pick a displayed pixel
directly from a preview. Enable **Compare originals** to sample the unedited
images too. A circle beside the crosshair shows the current color, and the status bar
shows its hex value. Esc or
right-click cancels sampling. The eyedropper beside the hex field in the color
window temporarily hides that window, then returns so you can adjust the pick.

Recent colors are shared between effects. Click **Original** to reset the
selection. **Apply color** saves one undo step and Esc cancels the preview.

## Inputs, masks and output

**Composite** processes everything below this layer. **Original** processes
the unedited photo. **Custom image** uses a center-cropped external image
and its alpha as additional coverage. Presets reference that file by absolute
path. Use the Image layer to place the custom pixels directly.

The mask is computed from the chosen input. The result always blends over the
stack below. For fills and patterns the input controls the mask, since the paint
itself is generated. With Normal at 100% and no mask, an Original adjustment
replaces lower layers. Use opacity, blending or a mask to retain them.
Pattern spacing and blur radius are in pixels per 1,000 pixels of the shorter
side. Reduced previews can differ slightly for fine details and edge masks.

**Export all** snapshots the current stack and writes full-size 8-bit PNGs,
preserving source transparency and PNG text such as generation parameters.
Animated or multipage inputs use the first frame. Format support depends on
Pillow and its installed codecs. The default sibling folder is
`<source>_<effect name>`. Type into **Output** or use **Choose folder…**.
A name like `Prints` creates a sibling of the source folder. For a full path,
the parent directory must already exist. **Export all** creates the final
folder. **Auto path** restores the default. Existing files get numbered alternatives. **Stop export** lets active
files finish. Large full-resolution images can require substantial RAM.

Run tests with `python -m unittest -v` from this directory in the same environment.
