# Filter Presets for Krita

A Krita plugin that lets you build, save, and apply presets made of ordered filter stacks. Pick filters from Krita's filter catalog, adjust their parameters in Krita's native dialogs, save the stack as a named preset, and re-apply it to any paint layer in one action.

Built for Krita 5.3 (tested on 5.3.5). Requires Python's `PyQt5` (bundled with Krita) and standard library only — no external dependencies.

## What it does

- **Presets** are named, ordered lists of filters. Order matters: filters apply from bottom to top, matching Krita's layer stack.
- **Record/Edit/Preview** mode puts your preset's filters on the target layer as live filter masks, so you can see the result on the canvas while you add, remove, reorder, or edit filters.
- **Apply This** flattens the selected preset's filters into the active paint layer in one undoable step. Pre-existing masks on that layer (transparency masks, selection masks, your own filter masks) are preserved — they are detached before flatten and reattached afterwards.
- **Per-filter visibility**: untick a filter in the cue to hide its mask for the current session. Ticked filters are what gets saved when you click *Save the Preset*.

## Install

### Recommended: import from file (Krita 5.3+)

1. Download the plugin as a `.zip` archive.
2. In Krita: **Tools → Scripts → Import Python Plugin from File...**
3. Select the `.zip`. Krita unpacks it into your `pykrita/` directory.
4. When Krita prompts you to enable the plugin, accept. If it doesn't prompt, go to **Settings → Configure Krita → Python Plugin Manager** and tick **Filter Presets**.
5. Restart Krita.

### Manual install (fallback)

If the import-from-file action isn't available or doesn't work, copy the `filter_presets/` folder into your Krita resources `pykrita` directory:

- **Windows:** `%APPDATA%\krita\pykrita\`
- **Linux:** `~/.local/share/krita/pykrita/`
- **macOS:** `~/Library/Application Support/krita/pykrita/`

Then restart Krita and make sure the plugin is ticked in **Settings → Configure Krita → Python Plugin Manager**.

The folder must contain `filter_presets.py`, `filter_catalog.py`, and `__init__.py` (the package marker). `presets.json` is created automatically next to the plugin on first save.

## How to use

Open the plugin from **Tools → Scripts → Filter Presets**.

### Create a preset

1. Select a paint layer in the layers docker.
2. Click **Create a New Preset** and give it a name.
3. Tick **Record/Edit/Preview**. The plugin targets the paint layer that was active when you enabled it.
4. From the **Filters** tree on the right, select a filter and click **Run This Filter**. Krita's native filter dialog opens; adjust parameters and close it. The filter is added to the cue on the left with the settings you chose.
5. Repeat for more filters. Drag cue items to reorder them. Untick an item to hide it for this session.
6. Click **Save the Preset** to write the current cue (only ticked filters) to the preset.

### Apply a preset

Select a preset in the preset list, make sure the paint layer you want is active, and click **Apply This**. The filters are flattened into the layer as one undoable action. If the layer has other masks (transparency, selection, user filters), those are preserved.

### Notes

- **"Apply This" flattens the layer.** Filters that sample neighboring pixels (blur, edge detection, sharpen) can look slightly different on transparent edges after flatten — this is Krita's behavior, not the plugin's.
- **"Apply This" is disabled while Record/Edit/Preview is on.** Turn off recording first if you want to apply a different preset to the layer.
- **Preset order is drag-and-drop.** Drag a preset in the list to reorder. The store is saved after the drop.
- **Presets are stored as JSON** in `presets.json` next to the plugin. Edit it by hand if you need to; the format is `{"name": "...", "filters": [{"internal": "...", "display": "...", "properties": {...}}]}`.

## Known limitations

- Only 8-bit RGBA paint layers are supported as targets.
- Apply This doesn't work on locked layers, group layers, vector layers, filter layers/masks, or other non-paint-layer nodes. The plugin will show a warning.
- Deleting the recording target layer and then undoing the delete can restore the plugin's temporary filter masks as permanent children of the layer. This is Krita's undo semantics; the plugin has no way to prevent it.
- Closing Krita's native filter dialog (OK or Cancel) always adds the filter to the cue. Use **Remove Selected Filter** to drop it.
- If `presets.json` is malformed or unreadable, the plugin starts with an empty preset list.

## License

GPL-3.0-or-later. See [LICENSE](LICENSE).

## Credits

Plugin by acc4commissions. Developed with assistance from Grok 4.7 (xAI) and DeepSeek (DeepSeek-V3). The overall architecture and behavior were checked by the author, but significant portions of the code were AI-written. Use at your own risk.

Questions, bug reports, etc.: acc4commissions@gmail.com

Repo: https://github.com/acc4github/krita-filter-presets
