# Reflow Line

[中文说明](docs/README.zh-CN.md)

Draw a line in Blender and spread selected meshes along it. Drag either endpoint, switch between equal gaps and equal center spacing, or type an exact distance. Objects keep their rotation and scale.

[Download Reflow Line for free](https://github.com/zlyang3/reflow-line/releases/download/v1.1.1/Reflow-Line-1.1.1.zip) · [Compare editions](#compare-editions) · [Get Reflow on Gumroad](https://zhulun.gumroad.com/l/reflow-blender)

![Align book spines to a shelf edge using the lower-left anchor](docs/anchors.gif)

## Install

Download **Reflow-Line-1.1.1.zip** from Releases. Keep it zipped. In Blender Preferences, use **Add-ons → Install** in 3.6 or **Install from Disk** in 4.2 and later. Enable **Reflow Line**.

Building from a checkout? Run `python build.py` and install the ZIP in `dist/`. GitHub's automatic source archive contains the whole project and needs this build step.

Tested on Windows with Blender 3.6.9, 4.2.1, 4.5.17, 5.2.5 and 5.3.0.

## Try the bookshelf

1. Open [Shelf.blend](examples/Shelf.blend). Eight books are selected.
2. In Object Mode, press **F3** and run **Reflow Line**. Turn on **S** for geometry snapping.
3. Click the **bottom-left dot** in the anchor grid. Hover over the inside left corner of the front shelf edge. The translucent box shows where the first book will sit.
4. Click the vertex for A. Draw right along the front edge and click the opposite inside corner for B. Each book now rests on the shelf with its spine flush, even though their depths differ.
5. Drag A to move the row or B to resize it. Press **Enter** to apply.

![Click Side offset in the N panel](docs/offsets.png)

To inset the spines, press **N** before A, type `5cm` in Side offset and confirm. Tab moves to Normal offset. Both fields also appear after the spacing fields once the row exists. Positive offsets follow the positive side and normal directions. Enter zero to clear an offset.

The result is a set of ordinary Blender objects. The handles last for the current operation. Blender Undo restores the previous arrangement.

## Choosing an anchor

The nine dots represent the starting cross-section of each projected bounding box. Click the fixed grid or hold **Space** to freeze the preview and click a dot on the object. Use the grid if dots overlap in the current view. Choosing a dot replaces both keep-position modes.

Columns select the negative side, center or positive side. Rows select top, center or bottom. Side is the plane normal crossed with the direction from A to B. On XY, drawing toward +X makes the left column the low-Y edge. Drawing in reverse swaps the sides. Before B, the preview assumes +X (+Y on YZ). The first object and its footprint can change as you draw.

**S** targets vertices, edge midpoints and edges of other visible meshes. A can set the plane depth. A locked plane or axis can project a later target, and overlap prevention can expand a row. Hidden edges of visible meshes may be picked. The tool does not infer intersections between separate surfaces. Toggle S off and on to refresh references.

## Controls

| Key | Action |
| --- | --- |
| X, Y, Z before A | Choose the drawing plane normal |
| C before A | Toggle between the active mesh center and the 3D cursor |
| Hold X, Y, Z after A | Move along a world axis |
| V / I | Toggle view-space movement / direction guides |
| Middle mouse / wheel | Orbit / zoom while drawing |
| Shift | Move more slowly |
| Tab | Switch between drawing B and editing handles |
| 1 | Switch between equal clear gaps and equal center pitch |
| B | Allow overlap or expand the span to fit |
| D | Keep each original coordinate along the drawing plane normal |
| S | Toggle geometry snapping |
| Space + click | Pick a cross-section dot directly |
| G | Cycle side center, negative, positive or keep original lateral position |
| T / R | Cycle center, bottom and top contact / reverse order |
| N | Set offsets, outer length, gap or pitch. Click a row or use Tab / Shift+Tab to change fields. Distances accept BU, mm, cm and m |
| H | Show contextual shortcuts |
| Ctrl Z / Backspace | Undo a layout edit / go back one stage |
| Esc | Cancel the active input or drag first, then the layout |
| Enter | Accept input or apply the layout |

![Set an exact 30 cm gap](docs/shelf.gif)

## Keep original depth

Press **D** before drawing or while editing. XY keeps each original Z, XZ keeps Y and YZ keeps X. The values come from the start of the operation, even if the preview already moved the objects. Length and spacing use the projected row when tilted. A row pointing straight along the normal has no projected length. Press D again to restore contact placement. T also returns to contact placement.

## Scope

Select at least two independent editable meshes with unlocked locations, no parents and no constraints. Spacing uses evaluated mesh extents projected along the row. Fit prevents overlap between adjacent projected spans. It does not check collisions against the rest of the scene. Contact is relative to the selected plane normal projected perpendicular to the row. For predictable grounding, choose a normal that is not parallel to the row.

## Compare editions

Both editions can be installed together. Reflow Line works offline and covers a single row of existing meshes. Choose Reflow to build a grid from one key, fit switches to a tilted panel or adjust the orientation of an entire layout.

| Feature | Reflow Line (free) | Reflow (full) |
|---|---|---|
| Single rows, equal gaps and equal center spacing | Yes | Yes |
| Contact points, geometry snapping and precise offsets | Yes | Yes |
| Rectangular and skewed grids | — | Yes |
| Linked copies from one mesh | — | Yes |
| Match edge and face directions and control object rotation | — | Yes |
| Practice scenes | Bookshelf | Six start and result pairs |

![Dragging a corner to square a grid in the full edition](docs/05-Handles.png)

[Get Reflow on Gumroad](https://zhulun.gumroad.com/l/reflow-blender) · [Grid example](https://github.com/zlyang3/reflow-line/blob/main/docs/03-Grid.png) · [Tilted panel](https://github.com/zlyang3/reflow-line/blob/main/docs/04-Surface.png)

## Development

Run `python tests/test_layout.py` for spacing tests. The Blender integration test installs the built ZIP, so use a disposable Blender profile with first-run setup completed. From the repo root run `blender --factory-startup --enable-event-simulate examples/Shelf.blend -P tests/blender.py`. It exits Blender when done. Look for LINE PASS. Set FULL_ZIP to an optional full-edition installer to test coexistence.

## License

Add-on code is available under [GPL-3.0-or-later](LICENSE).
