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
5. Type a name or click **Generate name** for a new timestamp without changing
   the layers. Use Ctrl+S to save JSON or Ctrl+I to import. Both dialogs remember
   the last successful effect folder across restarts, separately from image output. Recent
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
