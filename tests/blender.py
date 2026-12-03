import bpy, os, sys, traceback
from pathlib import Path
from mathutils import Vector as V
from bpy_extras.view3d_utils import location_3d_to_region_2d as screen

root = Path(__file__).resolve().parents[1]


def run():
    c = bpy.context
    w = c.window
    a = next(a for a in c.screen.areas if a.type == "VIEW_3D")
    sp = a.spaces.active
    r = next(r for r in a.regions if r.type == "WINDOW")
    rv = sp.region_3d
    for path, module in [
        (os.environ.get("FULL_ZIP"), "reflow"),
        (root / "dist/Reflow-Line-1.1.1.zip", "reflow_line"),
    ]:
        if path:
            assert bpy.ops.preferences.addon_install(
                filepath=str(path), overwrite=True
            ) == {"FINISHED"}
            assert bpy.ops.preferences.addon_enable(module=module) == {"FINISHED"}
    mod = sys.modules["reflow_line"]
    cls = mod.REFLOWLINE_OT_draw
    active = []
    old = cls.modal

    def track(self, c, e):
        active[:] = [self]
        return old(self, c, e)

    cls.modal = track
    sp.show_gizmo = False
    sp.overlay.show_cursor = False
    sp.overlay.show_text = False
    sp.overlay.show_outline_selected = False
    rv.view_distance = 8.8
    rv.update()
    original = {o: o.location.copy() for o in c.selected_objects}
    saved = {o.name: v for o, v in original.items()}
    assert len(original) == 8
    with c.temp_override(area=a, region=r):
        bpy.ops.ed.undo_push(message="Shelf")
        assert bpy.ops.object.reflow_line("INVOKE_DEFAULT") == {"RUNNING_MODAL"}

    def send(k, p=None, val="PRESS", **kw):
        q = screen(r, rv, p) if p is not None else V((r.width / 2, r.height / 2))
        w.event_simulate(
            type=k,
            value="NOTHING" if k == "MOUSEMOVE" else val,
            x=r.x + round(q.x),
            y=r.y + round(q.y),
            **kw
        )

    def snap(i):
        if os.environ.get("FRAMES"):
            bpy.ops.screen.screenshot(
                filepath=str(Path(os.environ["FRAMES"]) / ("%03d.png" % i))
            )

    A = V((-4, 0, 0))
    B = V((4, 0, 0))
    send("C", A)
    yield
    send("MOUSEMOVE", A)
    yield
    t = active[0]
    assert t.cursor
    snap(0)
    send("LEFTMOUSE", A)
    yield
    send("MOUSEMOVE", V((1, 0, 0)))
    yield
    send("T")
    yield
    for i in range(1, 27):
        send("MOUSEMOVE", V((1 + 3 * i / 26, 0, 0)))
        yield
        snap(i)
    send("LEFTMOUSE", B)
    yield
    assert t.edit and abs(t.length - 8) < 0.03
    snap(27)
    send("ONE")
    yield
    assert t.pitch
    send("ONE")
    yield
    send("N")
    yield
    send("TAB")
    yield
    for key, ch in [("THREE", "3"), ("ZERO", "0"), ("C", "c"), ("M", "m")]:
        send(key, unicode=ch)
        yield
    snap(28)
    send("RET")
    yield
    assert abs(t.value - 0.3) < 1e-5 and not t.pitch
    snap(29)
    send("N")
    yield
    x, _, scale, rows = t.input_layout()
    assert list(rows) == ["Length", "Gap", "Pitch", "Side offset", "Normal offset"]
    w.event_simulate(
        type="LEFTMOUSE",
        value="PRESS",
        x=r.x + round(x + 50 * scale),
        y=r.y + round(rows["Side offset"]),
    )
    yield
    assert t.field == "Side offset"
    snap(32)
    send("TAB")
    yield
    assert t.field == "Normal offset"
    send("ESC")
    yield
    send("D")
    yield
    assert t.keep_depth and all(o.location.z == v.z for o, v in original.items())
    send("H")
    yield
    snap(31)
    send("H")
    yield
    send("Z", ctrl=True)
    yield
    assert not t.keep_depth and t.contact == 1
    send("D")
    yield
    send("T")
    yield
    assert not t.keep_depth and t.contact == 1
    # Test the two other normals and tilted rows against the original transforms.
    prior = t.state()
    for key, idx in [("X", 0), ("Y", 1), ("Z", 2)]:
        t.normal = key
        t.keep_depth = True
        t.allow = True
        t.a = V((2, 3, 4))
        t.b = t.a + V((6, 8, 10))
        t.refresh()
        assert all(o.location[idx] == v[idx] for o, v in original.items())
        expected = (V((6, 8, 10)).length_squared - (6, 8, 10)[idx] ** 2) ** 0.5
        assert abs(t.length - expected) < 1e-5, (
            key,
            t.length,
            expected,
            t.a,
            t.b,
            t.row_vector(t.b - t.a),
            t.normal,
            t.keep_depth,
        )
    t.restore(prior)
    c.view_layer.update()
    print("KEEP XYZ, PROJECTED SPAN AND UNDO PASS", flush=True)
    books = sorted(original, key=lambda o: o.location.x)
    spans = []
    for o in books:
        pts = [o.matrix_world @ v.co for v in o.data.vertices]
        assert abs(min(p.z for p in pts)) < 0.001
        spans.append((min(p.x for p in pts), max(p.x for p in pts)))

    assert all(abs(b[0] - a[1] - 0.3) < 0.001 for a, b in zip(spans, spans[1:]))
    print("BOTTOM AND 30 CM PASS", flush=True)
    send("B")
    yield
    send("LEFTMOUSE", t.end)
    yield
    assert t.grip == "B"
    send("MOUSEMOVE", A + V((2, 0, 0)))
    yield
    assert not t.tight and t.length > 4
    send("ESC")
    yield
    assert not t.grip and abs(t.value - 0.3) < 1e-5
    p = t.a.copy()
    send("LEFTMOUSE", p)
    yield
    send("Z", p)
    yield
    send("MOUSEMOVE", p + V((0, 0, 1)))
    yield
    assert abs(t.a.z - p.z - 1) < 0.04
    send("Z", t.a, "RELEASE")
    yield
    send("LEFTMOUSE", t.a, "RELEASE")
    yield
    send("Z", ctrl=True)
    yield
    assert (t.a - p).length < 0.001
    send("R")
    yield
    assert books[0].location.x > books[-1].location.x
    send("R")
    yield
    send("RET")
    yield
    bpy.ops.object.select_all(action="DESELECT")
    a.tag_redraw()
    yield
    snap(30)
    with c.temp_override(area=a, region=r):
        assert bpy.ops.ed.undo() == {"FINISHED"}
    yield
    assert all(
        (bpy.data.objects[n].location - v).length < 1e-5 for n, v in saved.items()
    )
    for n in saved:
        bpy.data.objects[n].select_set(True)
    c.view_layer.objects.active = bpy.data.objects[next(iter(saved))]
    with c.temp_override(area=a, region=r):
        assert bpy.ops.object.reflow_line("INVOKE_DEFAULT") == {"RUNNING_MODAL"}
    send("C", A)
    yield
    send("LEFTMOUSE", A)
    yield
    send("MOUSEMOVE", B)
    yield
    assert any(
        (bpy.data.objects[n].location - v).length > 0.1 for n, v in saved.items()
    )
    send("ESC")
    yield
    assert all(
        (bpy.data.objects[n].location - v).length < 1e-5 for n, v in saved.items()
    )
    print("UNDO AND CANCEL PASS", flush=True)
    # The inside corners belong to the unselected shelf. No preconfigured anchors.
    with c.temp_override(area=a, region=r):
        assert bpy.ops.object.reflow_line("INVOKE_DEFAULT") == {"RUNNING_MODAL"}
    left, right = V((-4.28, -0.95, 0)), V((4.28, -0.95, 0))
    send("MOUSEMOVE", left)
    yield
    t = active[0]
    send("S", left)
    yield
    assert t.marker[1] == "Vertex" and (t.hover - left).length < 1e-5
    for factor, kind in [(0.5, "Midpoint"), (0.26, "Edge"), (0, "Vertex")]:
        target = left.lerp(right, factor)
        send("MOUSEMOVE", target)
        yield
        assert t.marker[1] == kind and (t.hover - target).length < 0.02, (
            kind,
            t.marker,
        )
    snap(40)
    send("SPACE", left)
    yield
    send("LEFTMOUSE", t.preview_box()[1][1, 1])
    yield
    assert (t.side, t.contact) == (1, 1) and t.a is None
    send("SPACE", left, "RELEASE")
    yield
    for key in [(2, 2), (1, 1)]:
        q = t.panel()[2][key]
        w.event_simulate(
            type="LEFTMOUSE", value="PRESS", x=r.x + round(q.x), y=r.y + round(q.y)
        )
        yield
        assert (t.side, t.contact) == key and t.a is None
    send("MOUSEMOVE", left)
    yield
    assert (t.preview_box()[1][1, 1] - left).length < 1e-5
    snap(41)
    send("N", left)
    yield
    for key, ch in [("FIVE", "5"), ("C", "c"), ("M", "m")]:
        send(key, unicode=ch)
        yield
    send("TAB")
    yield
    send("TWO", unicode="2")
    yield
    send("C", unicode="c")
    yield
    send("M", unicode="m")
    yield
    send("RET")
    yield
    assert abs(t.side_offset - 0.05) < 1e-6 and abs(t.normal_offset - 0.02) < 1e-6
    send("MOUSEMOVE", left)
    yield
    preview = t.preview_box()[1][1, 1].copy()
    send("LEFTMOUSE", left)
    yield
    for i in range(21):
        send("MOUSEMOVE", left.lerp(right, 0.58 + 0.42 * i / 20))
        yield
        snap(42 + i)
    assert t.marker[1] == "Vertex" and (t.end - right).length < 1e-5
    send("LEFTMOUSE", right)
    yield
    assert (t.cage[1, 1] - preview).length < 1e-5
    for o in c.selected_objects:
        pts = mod.bounds(o, c.evaluated_depsgraph_get())
        assert abs(min(p.y for p in pts) + 0.90) < 1e-5
        assert abs(min(p.z for p in pts) - 0.02) < 1e-5
    snap(63)
    send("Z", ctrl=True)
    yield
    assert t.a is None
    send("Z", ctrl=True)
    yield
    assert not t.side_offset and not t.normal_offset
    send("LEFTMOUSE", left)
    yield
    send("MOUSEMOVE", right)
    yield
    send("LEFTMOUSE", right)
    yield
    for o in c.selected_objects:
        pts = mod.bounds(o, c.evaluated_depsgraph_get())
        assert (
            abs(min(p.y for p in pts) + 0.95) < 1e-5
            and abs(min(p.z for p in pts)) < 1e-5
        )
    snap(64)
    send("G")
    yield
    send("G")
    yield
    assert t.side == 3
    for o in c.selected_objects:
        assert abs(o.location.y - saved[o.name].y) < 1e-5
    send("ESC")
    yield
    print(
        "ANCHOR GRID, VERTEX SNAP, PREVIEW, OFFSETS AND FLUSH PLACEMENT PASS",
        flush=True,
    )
    if os.environ.get("FULL_ZIP"):
        bpy.ops.preferences.addon_disable(module="reflow_line")
        assert bpy.ops.object.reflow_draw.get_rna_type()
    print("LINE PASS", bpy.app.version, flush=True)


it = run()


def tick():
    try:
        next(it)
        return 0.13
    except StopIteration:
        pass
    except Exception:
        traceback.print_exc()
    bpy.ops.wm.quit_blender()


bpy.app.timers.register(tick, first_interval=1)
