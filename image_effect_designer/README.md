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
designs. Favorites come first, followed by presets, saved and loaded files,
then recent designs. **Browse…** opens a visual gallery. JSON files added to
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

Open an image folder, press **Ctrl+I**, and choose a JSON file from
[presets](presets/). The files run from one layer to ten. Each row below
shows the same portrait with five different effects.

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

## Designing an effect

1. Open or drop a folder. The browser lists supported, non-hidden images directly
   inside it. Select a thumbnail or use Page Up and Page Down. Double-click to
   open a file externally. Drag the dividers to resize the panes.
2. Enable **3 images** for the selection and its next two neighbors. Ctrl-click
   a thumbnail to add or remove it. Removing images leaves the other previews
   in order without filling empty slots. Adding a fourth drops the oldest.
   A plain click returns to consecutive images.
   **Compare originals** shows the source beside one edit or above each of several edits.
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
`<source>_<effect name>`. **Choose folder…** selects another directory and **Auto path** restores
the default. Existing files get numbered alternatives. **Stop export** lets active
files finish. Large full-resolution images can require substantial RAM.

Run tests with `python -m unittest -v` from this directory in the same environment.
