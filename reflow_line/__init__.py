# SPDX-License-Identifier: GPL-3.0-or-later
bl_info = {
    "name": "Reflow Line",
    "author": "Reflow",
    "version": (1, 0, 0),
    "blender": (3, 6, 0),
    "location": "Object > Reflow Line",
    "description": "Draw and edit one row of existing meshes",
    "category": "Object",
}
import bpy, blf, gpu
from mathutils import Vector as V
from bpy_extras import view3d_utils as view
from gpu_extras.batch import batch_for_shader
from .layout import tracks, minimum_span, distance, span

AX = {k: V(v) for k, v in zip("XYZ", [(1, 0, 0), (0, 1, 0), (0, 0, 1)])}
COL = {"X": (1, 0.35, 0.28, 1), "Y": (0.46, 1, 0.34, 1), "Z": (0.38, 0.65, 1, 1)}
MINT = (0.34, 1, 0.86, 1)
WHITE = (1, 1, 1, 1)
GOLD = (1, 0.7, 0.22, 1)
DARK = (0.02, 0.04, 0.06, 0.96)


def bounds(o, graph):
    ev = o.evaluated_get(graph)
    mesh = ev.to_mesh()
    try:
        return [ev.matrix_world @ v.co for v in mesh.vertices]
    finally:
        ev.to_mesh_clear()


def center(pts):
    return V([(min(p[i] for p in pts) + max(p[i] for p in pts)) / 2 for i in range(3)])


class REFLOWLINE_OT_draw(bpy.types.Operator):
    bl_idname = "object.reflow_line"
    bl_label = "Reflow Line"
    bl_description = "Select two or more independent meshes and draw a row"
    bl_options = {"UNDO", "BLOCKING"}

    @classmethod
    def poll(cls, c):
        return (
            c.mode == "OBJECT"
            and c.area
            and c.area.type == "VIEW_3D"
            and len(c.selected_objects) >= 2
        )

    def invoke(self, c, e):
        self.area = c.area
        self.region = next(r for r in c.area.regions if r.type == "WINDOW")
        self.rv = c.space_data.region_3d
        graph = c.evaluated_depsgraph_get()
        self.items = {}
        for o in c.selected_objects:
            if (
                o.type != "MESH"
                or o.parent
                or o.constraints
                or any(o.lock_location)
                or o not in c.selected_editable_objects
            ):
                self.report(
                    {"WARNING"},
                    "Select independent editable meshes with unlocked locations and no constraints",
                )
                return {"CANCELLED"}
            pts = bounds(o, graph)
            if not pts:
                self.report({"WARNING"}, "Empty mesh: " + o.name)
                return {"CANCELLED"}
            self.items[o] = (o.location.copy(), pts, center(pts))
        active = (
            c.active_object if c.active_object in self.items else next(iter(self.items))
        )
        self.home = self.items[active][2].copy()
        self.origin = self.home.copy()
        self.normal = "Z"
        self.a = (
            self.b
        ) = self.end = self.grip = self.axis = self.field = self.order = None
        self.edit = (
            self.free
        ) = self.pitch = self.reverse = self.cursor = self.help = False
        self.allow = self.guides = True
        self.contact = 0
        self.history = []
        self.msg = ""
        self.hint = None
        self.anchor = None
        self.mouse = self.xy(e)
        self.hover = self.hit(self.mouse, self.origin)
        self.draw_id = bpy.types.SpaceView3D.draw_handler_add(
            self.hud, (), "WINDOW", "POST_PIXEL"
        )
        c.window_manager.modal_handler_add(self)
        self.area.tag_redraw()
        return {"RUNNING_MODAL"}

    def xy(self, e):
        return V((e.mouse_x - self.region.x, e.mouse_y - self.region.y))

    def screen(self, p):
        return (
            view.location_3d_to_region_2d(self.region, self.rv, p)
            if p is not None
            else None
        )

    def hit(self, q, base):
        ray = view.region_2d_to_vector_3d(self.region, self.rv, q)
        start = view.region_2d_to_origin_3d(
            self.region, self.rv, q, clamp=max(100, self.rv.view_distance * 10)
        )
        if self.axis:
            d = AX[self.axis]
            v = d - ray * ray.dot(d)
            if v.length < 0.035:
                return None
            return base + d * (start - base).dot(v) / v.length_squared
        n = (
            self.rv.view_rotation @ AX["Z"]
            if self.free and self.a is not None
            else AX[self.normal]
        )
        if abs(ray.dot(n)) < 0.035:
            return None
        point = start + ray * ((base - start).dot(n) / ray.dot(n))
        return point - n * (point - base).dot(n)

    def state(self):
        return (
            self.a,
            self.b,
            self.order,
            self.edit,
            self.pitch,
            self.reverse,
            self.allow,
            self.contact,
            self.free,
            self.guides,
            self.origin,
            self.normal,
            self.cursor,
        )

    def restore(self, s):
        (
            self.a,
            self.b,
            self.order,
            self.edit,
            self.pitch,
            self.reverse,
            self.allow,
            self.contact,
            self.free,
            self.guides,
            self.origin,
            self.normal,
            self.cursor,
        ) = s
        self.grip = self.axis = self.hint = self.anchor = None
        self.refresh()

    def reset_objects(self):
        for o, (loc, _, _) in self.items.items():
            o.location = loc

    def refresh(self):
        if self.b is None:
            self.end = None
            self.reset_objects()
            return
        u = (self.b - self.a).normalized()
        n = AX[self.normal]
        n = n - u * n.dot(u)
        if n.length < 1e-5:
            n = u.orthogonal()
        n.normalize()
        side = n.cross(u)
        self.sorted_items = self.order or tuple(
            sorted(self.items, key=lambda o: (self.items[o][2].dot(u), o.name))
        )
        order = self.sorted_items[::-1] if self.reverse else self.sorted_items
        offsets = []
        self.sizes = []
        for o in order:
            loc, pts, mid = self.items[o]
            xs = [p.dot(u) for p in pts]
            lo = min(xs)
            hi = max(xs)
            self.sizes.append(hi - lo)
            depth = (
                mid.dot(n)
                if not self.contact
                else (min if self.contact == 1 else max)(p.dot(n) for p in pts)
            )
            offsets.append(
                loc + self.a - u * ((lo + hi) / 2) - side * mid.dot(side) - n * depth
            )
        raw = (self.b - self.a).length
        self.length = (
            raw if self.allow else max(raw, minimum_span(self.sizes, self.pitch))
        )
        self.end = self.a + u * self.length
        xs, self.tight = tracks(self.sizes, self.length, self.pitch)
        self.value = (
            xs[1] - xs[0]
            if self.pitch
            else (self.length - sum(self.sizes)) / (len(xs) - 1)
        )
        for o, base, x in zip(order, offsets, xs):
            o.location = base + u * x

    def moving(self):
        return self.a if self.grip == "A" or self.b is None else self.end

    def rebase(self, q):
        base = self.moving()
        if base is not None:
            self.anchor = (base, self.hit(q, base), self.rv.perspective_matrix.copy())

    def move(self, q, fine=False):
        self.msg = ""
        self.hint = None
        if self.a is None:
            self.hover = self.hit(q, self.origin)
            if self.hover is None:
                self.msg = "Edge-on plane. Orbit or choose another normal."
            return
        if self.edit and not self.grip:
            return
        if self.anchor is None:
            self.rebase(self.mouse)
        base, old, matrix = self.anchor
        if matrix != self.rv.perspective_matrix:
            self.rebase(q)
            return
        hit = self.hit(q, base)
        if hit is None or old is None:
            self.msg = "Orbit to see the movement direction"
            self.rebase(q)
            return
        raw = base + (hit - old) * (0.1 if fine else 1)
        self.anchor = (raw, hit, matrix)
        p = raw
        if self.guides and not self.axis and self.grip != "A":
            options = []
            directions = dict(AX)
            if self.grip == "B":
                original = (self.saved[1] - self.saved[0]).normalized()
                if self.free or abs(original.dot(AX[self.normal])) < 1e-6:
                    directions["Length"] = original
            for key, d in directions.items():
                if not self.free and (
                    key == self.normal
                    or abs((raw - self.a).dot(AX[self.normal])) > 1e-6
                ):
                    continue
                v = raw - self.a
                target = self.a + d * v.dot(d)
                x, y = self.screen(raw), self.screen(target)
                if (
                    x is not None
                    and y is not None
                    and v.length > 1e-6
                    and abs(d.dot(v.normalized())) > 0.996
                    and (x - y).length < 9
                ):
                    options.append(((x - y).length, key, target))
            if options:
                _, self.hint, p = min(options)
        if self.grip == "A":
            self.b = self.b + (p - self.a)
            self.a = p
        elif (p - self.a).length > 1e-6:
            self.b = p
        self.refresh()

    def close(self):
        if self.draw_id is not None:
            bpy.types.SpaceView3D.draw_handler_remove(self.draw_id, "WINDOW")
            self.draw_id = None
        self.area.tag_redraw()

    def cancel(self, c):
        self.reset_objects()
        self.close()

    def numeric(self, c, e):
        k = e.type
        if e.value != "PRESS":
            return
        self.msg = ""
        if k in {"ESC", "RIGHTMOUSE"}:
            self.restore(self.saved)
            self.field = None
            return
        if k == "BACK_SPACE":
            self.text = self.text[:-1]
            return
        if k not in {"TAB", "RET", "NUMPAD_ENTER"}:
            if e.unicode and e.unicode.lower() in "0123456789.-+ bumc":
                self.text += e.unicode.lower()
            return
        if self.text:
            try:
                value = distance(self.text, c.scene.unit_settings.scale_length)
                length = span(self.sizes, self.field, value)
                if self.field != "Length":
                    self.pitch = self.field == "Pitch"
                self.b = self.a + (self.b - self.a).normalized() * length
                self.refresh()
            except ValueError as err:
                self.msg = str(err)
                return
        if k == "TAB":
            fields = ["Length", "Gap", "Pitch"]
            self.field = fields[(fields.index(self.field) + (-1 if e.shift else 1)) % 3]
            self.text = ""
        else:
            self.history.append(self.saved)
            self.field = None
            self.anchor = None

    def modal(self, c, e):
        try:
            return self.handle(c, e)
        except Exception:
            self.cancel(c)
            raise

    def handle(self, c, e):
        run = {"RUNNING_MODAL"}
        k = e.type
        q = self.xy(e)
        press = e.value == "PRESS"
        self.area.tag_redraw()
        if self.field:
            self.numeric(c, e)
            if not self.field:
                self.rebase(q)
            return run
        if (
            k
            in {
                "MIDDLEMOUSE",
                "WHEELUPMOUSE",
                "WHEELDOWNMOUSE",
                "TRACKPADPAN",
                "TRACKPADZOOM",
                "MOUSEROTATE",
            }
            or k.startswith("NDOF")
            or (k.startswith("NUMPAD") and k != "NUMPAD_ENTER")
            or (k == "LEFTMOUSE" and e.alt)
        ):
            return {"PASS_THROUGH"}
        if k == "MOUSEMOVE":
            self.move(q, e.shift)
            self.mouse = q
            return run
        if k == "LEFTMOUSE" and e.value == "RELEASE" and self.grip:
            self.move(q, e.shift)
            self.history.append(self.saved)
            self.grip = self.axis = self.anchor = self.hint = None
            return run
        if k == self.axis and e.value == "RELEASE":
            self.axis = None
            self.rebase(q)
            return run
        if not press:
            return run
        self.msg = ""
        if k in {"ESC", "RIGHTMOUSE"}:
            if self.grip:
                self.restore(self.saved)
                return run
            self.cancel(c)
            return {"CANCELLED"}
        if k == "H":
            self.help = not self.help
            return run
        if k == "Z" and e.ctrl:
            if self.grip:
                self.restore(self.saved)
            elif self.history:
                self.restore(self.history.pop())
            return run
        if k in AX:
            if self.a is None:
                self.normal = k
                self.hover = self.hit(q, self.origin)
            else:
                self.axis = k
                self.hint = None
                self.rebase(q)
            return run
        if k == "C" and self.a is None:
            self.cursor = not self.cursor
            self.origin = (
                c.scene.cursor.location.copy() if self.cursor else self.home.copy()
            )
            self.hover = self.hit(q, self.origin)
            return run
        if k in {"I", "V"}:
            if k == "I":
                self.guides = not self.guides
            elif self.a is not None:
                self.free = not self.free
            self.hint = None
            self.rebase(q)
            return run
        if self.grip:
            return run
        if k == "BACK_SPACE":
            if self.a is not None:
                self.history.append(self.state())
            if self.edit:
                self.edit = False
            else:
                self.a = self.b = self.order = None
            self.axis = self.anchor = self.hint = None
            self.refresh()
            return run
        if k == "LEFTMOUSE":
            self.mouse = q
            if self.edit:
                handles = [
                    ((xy - q).length, name)
                    for name, p in [("A", self.a), ("B", self.end)]
                    if (xy := self.screen(p)) is not None
                ]
                if handles and min(handles)[0] < 22:
                    self.saved = self.state()
                    self.grip = min(handles)[1]
                    self.rebase(q)
                return run
            if self.a is None:
                p = self.hit(q, self.origin)
                if p is not None:
                    self.history.append(self.state())
                    self.a = p
                    self.rebase(q)
                return run
            self.move(q, e.shift)
            if self.b is not None:
                self.order = self.sorted_items
                self.edit = True
                self.axis = self.hint = self.anchor = None
            return run
        if self.b is None:
            return run
        if k in {"RET", "NUMPAD_ENTER"}:
            self.close()
            return {"FINISHED"}
        if k == "N":
            self.saved = self.state()
            self.text = ""
            self.field = "Length"
            return run
        if k not in {"TAB", "ONE", "B", "R", "T"}:
            return run
        self.history.append(self.state())
        if k == "TAB":
            self.order = self.sorted_items
            self.edit = not self.edit
            self.rebase(q)
        if k == "ONE":
            self.pitch = not self.pitch
        if k == "B":
            self.allow = not self.allow
        if k == "R":
            self.reverse = not self.reverse
        if k == "T":
            self.contact = (self.contact + 1) % 3
        self.refresh()
        return run

    def hud(self):
        if bpy.context.area != self.area or bpy.context.region != self.region:
            return
        shader = gpu.shader.from_builtin(
            "2D_UNIFORM_COLOR" if bpy.app.version < (4, 0, 0) else "UNIFORM_COLOR"
        )

        def poly(mode, points, color):
            shader.bind()
            shader.uniform_float("color", color)
            batch_for_shader(shader, mode, {"pos": points}).draw(shader)

        def line(p, q, color):
            x, y = self.screen(p), self.screen(q)
            if x is not None and y is not None:
                poly("LINES", [x, y], color)

        w, h = self.region.width, self.region.height
        scale = max(1, min(1.6, bpy.context.preferences.system.ui_scale, w / 710))

        def tag(x, y, text, color=WHITE):
            size = int(14 * scale)
            if bpy.app.version < (4, 0, 0):
                blf.size(0, size, 72)
            else:
                blf.size(0, size)
            while len(text) > 1 and blf.dimensions(0, text)[0] > w - 42:
                text = text[:-1]
            tw = blf.dimensions(0, text)[0] / 2 + 10
            th = 14 * scale
            x = max(tw + 5, min(w - tw - 5, x))
            y = max(th + 4, min(h - th - 4, y))
            poly(
                "TRIS",
                [
                    (x - tw, y - th),
                    (x + tw, y - th),
                    (x + tw, y + th),
                    (x - tw, y - th),
                    (x + tw, y + th),
                    (x - tw, y + th),
                ],
                DARK,
            )
            blf.position(0, x - tw + 10, y - size * 0.35, 0)
            blf.color(0, *color)
            blf.draw(0, text)

        old = gpu.state.blend_get()
        gpu.state.blend_set("ALPHA")
        try:
            stage = (
                "Place A"
                if self.a is None
                else "Edit endpoints"
                if self.edit
                else "Draw B"
            )
            tag(
                w / 2,
                h - 62 * scale,
                "REFLOW LINE     /     "
                + stage
                + "     /     "
                + ("View" if self.free else self.normal + " plane normal")
                + "     /     Guides "
                + ("on" if self.guides else "off"),
                MINT,
            )
            if self.a is None:
                axes = [v for k, v in AX.items() if k != self.normal]
                step = self.rv.view_distance * 0.045
                for d, t in [axes, axes[::-1]]:
                    for i in range(-5, 6):
                        p = self.origin + t * i * step
                        line(
                            p - d * 5 * step, p + d * 5 * step, (0.4, 0.85, 0.94, 0.32)
                        )
                xy = self.screen(self.hover)
                if xy is not None:
                    tag(*xy, "A", MINT)
            else:
                key = self.axis or self.hint
                if key == "Length":
                    tag(w / 2, 116 * scale, "Length only", MINT)
                elif key:
                    p = self.moving()
                    d = AX[key] * self.rv.view_distance * 2
                    line(p - d, p + d, COL[key])
                if self.end is not None:
                    line(self.a, self.end, GOLD if self.tight else MINT)
                    tag(
                        w / 2,
                        78 * scale,
                        f"{self.length:.3f} BU    /    "
                        + ("Pitch" if self.pitch else "Gap")
                        + f" {self.value:.3f}    /    "
                        + ["Center", "Bottom", "Top"][self.contact]
                        + "    /    "
                        + (
                            "Expanded"
                            if self.length > (self.b - self.a).length + 1e-6
                            else "Overlap"
                            if self.tight
                            else "Overlap allowed"
                            if self.allow
                            else "Fit"
                        ),
                        GOLD if self.tight else WHITE,
                    )
                for name, p in [("A", self.a), ("B", self.end)]:
                    xy = self.screen(p)
                    if xy is not None:
                        tag(*xy, name, MINT)
            keys = (
                "Click  Place A     XYZ  Plane     C  Cursor / return"
                if self.a is None
                else (
                    "Drag  A / B     Enter  Apply"
                    if self.edit
                    else "Click  Edit endpoints     Enter  Apply"
                )
                + "     N  Size     Hold XYZ"
            )
            tag(w / 2, 34 * scale, keys + "     H  Help     Esc  Cancel")
            if self.help and not self.field:
                rows = (
                    ["XYZ   Choose plane normal", "C   Cursor / active center"]
                    if self.a is None
                    else [
                        "A   Move row     B handle   Resize",
                        "1   Gap / pitch     B key   Allow overlap",
                        "T   Contact     R   Reverse",
                        "Hold XYZ   Move along world axis",
                        "V   Plane / view     I   Guides",
                        "Shift   Fine     Tab   Draw / edit",
                        "N   Length, gap or pitch",
                        "Backspace   Back     Ctrl Z   Undo",
                    ]
                )
                for i, row in enumerate(rows):
                    tag(175 * scale, h - (108 + i * 32) * scale, row)
            if self.field:
                tag(
                    w / 2,
                    h - 106 * scale,
                    self.field + "     " + self.text + "|    BU / mm / cm / m",
                    MINT,
                )
                tag(w / 2, h - 140 * scale, "Tab  Next     Enter  Set     Esc  Discard")
            if self.msg:
                tag(w / 2, 116 * scale, self.msg, GOLD)
        finally:
            gpu.state.blend_set(old)


def menu(self, c):
    self.layout.operator(REFLOWLINE_OT_draw.bl_idname)


def register():
    bpy.utils.register_class(REFLOWLINE_OT_draw)
    bpy.types.VIEW3D_MT_object.append(menu)


def unregister():
    bpy.types.VIEW3D_MT_object.remove(menu)
    bpy.utils.unregister_class(REFLOWLINE_OT_draw)
