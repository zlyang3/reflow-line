# Reflow Line

[中文说明](docs/README.zh-CN.md)

Draw a line in Blender and spread selected meshes along it. Drag either endpoint, switch between equal gaps and equal center spacing, or type an exact distance. Objects keep their rotation and scale.

![Eight books arranged with a 30 cm clear gap in Blender](docs/shelf.gif)

## Install

Download **Reflow-Line-1.0.1.zip** from Releases. Keep it zipped. In Blender Preferences, use **Add-ons → Install** in 3.6 or **Install from Disk** in 4.2 and later. Enable **Reflow Line**.

Building from a checkout? Run `python build.py` and install the ZIP in `dist/`. GitHub's automatic source archive contains the whole project and needs this build step.

Tested on Windows with Blender 3.6.9, 4.2.1, 4.5.17, 5.2.5 and 5.3.0.

## Try the bookshelf

1. Open [Shelf.blend](examples/Shelf.blend). Eight books are selected.
2. In Object Mode, press **F3** and run **Reflow Line**. Press **C** to use the 3D cursor at shelf height.
3. Click near the left edge and move right. Press **T** once to rest the books on their bottoms.
4. Click to set B. Drag A to move the row or B to change its length and direction.
5. Press **N**, then **Tab** to select Gap. Type `30cm` and press **Enter**. Press **Enter** again to finish.

The result is a set of ordinary Blender objects. The handles last for the current operation. Blender Undo restores the previous arrangement.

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
| T / R | Cycle center, bottom and top contact / reverse order |
| N | Set outer length, gap or pitch. Tab cycles fields. Distances accept BU, mm, cm and m |
| H | Show contextual shortcuts |
| Ctrl Z / Backspace | Undo a layout edit / go back one stage |
| Esc | Cancel the active input or drag first, then the layout |
| Enter | Accept input or apply the layout |

## Keep original depth

Press **D** before drawing or while editing. XY keeps each original Z, XZ keeps Y and YZ keeps X. The values come from the start of the operation, even if the preview already moved the objects. Length and spacing use the projected row when tilted. A row pointing straight along the normal has no projected length. Press D again to restore contact placement. T also returns to contact placement.

## Scope

Select at least two independent editable meshes with unlocked locations, no parents and no constraints. Spacing uses evaluated mesh extents projected along the row. Fit prevents overlap between adjacent projected spans. It does not check collisions against the rest of the scene. Contact is relative to the selected plane normal projected perpendicular to the row. For predictable grounding, choose a normal that is not parallel to the row.

Reflow Line works offline and can be installed alongside **Reflow**. Line handles a single row of existing objects. The full edition adds grids, linked copies, geometry picking, layout axes and orientation controls.

## Development

Run `python tests/test_layout.py` for spacing tests. The Blender integration test installs the built ZIP, so use a disposable Blender profile with first-run setup completed. From the repo root run `blender --factory-startup --enable-event-simulate examples/Shelf.blend -P tests/blender.py`. It exits Blender when done. Look for LINE PASS. Set FULL_ZIP to an optional full-edition installer to test coexistence.

## License

Add-on code is available under [GPL-3.0-or-later](LICENSE).
