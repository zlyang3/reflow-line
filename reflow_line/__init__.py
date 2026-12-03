# SPDX-License-Identifier: GPL-3.0-or-later
bl_info = {
    "name": "Reflow Line",
    "author": "Reflow",
    "version": (1, 1, 1),
    "blender": (3, 6, 0),
    "location": "Object > Reflow Line",
    "description": "Draw and edit one row of existing meshes",
    "category": "Object",
}
import bpy, blf, gpu, math
from .picking import References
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
        self.keep_depth = False
        self.side = self.contact = 0
        self.side_offset = self.normal_offset = 0.0
        self.refs = self.marker = None
        self.frozen = False
        self.preview_cache = {}
        self.cage = None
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
            self.keep_depth,
            self.contact,
            self.side,
            self.side_offset,
            self.normal_offset,
            self.free,
            self.guides,
            self.origin,
            self.normal,
            self.cursor,
        )

    def restore(self, s):
        self.marker = None
        (
            self.a,
            self.b,
            self.order,
            self.edit,
            self.pitch,
            self.reverse,
            self.allow,
            self.keep_depth,
            self.contact,
            self.side,
            self.side_offset,
            self.normal_offset,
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

    def planar(self, delta):
        normal = AX[self.normal]
        return delta - normal * delta.dot(normal)

    def row_vector(self, delta):
        return self.planar(delta) if self.keep_depth else delta

    def frame(self, u):
        n = AX[self.normal]
        n = n - u * n.dot(u)
        if n.length < 1e-5:
            n = u.orthogonal()
        n.normalize()
        return u, n.cross(u), n

    def extents(self, o, axes):
        pts = self.items[o][1]
        result = []
        for d in axes:
            values = [p.dot(d) for p in pts]
            lo, hi = min(values), max(values)
            result.append(((lo + hi) / 2, lo, hi))
        return result

    def cross_shift(self, origin, axes, ext):
        _, side, n = axes
        lateral = (
            0
            if self.side == 3
            else origin.dot(side) + self.side_offset - ext[1][self.side]
        )
        depth = (
            0
            if self.keep_depth
            else origin.dot(n) + self.normal_offset - ext[2][self.contact]
        )
        return side * lateral + n * depth

    def section(self, origin, axes, ext, shift):
        u, side, n = axes
        return {
            (i, j): u * ext[0][1] + side * ext[1][i] + n * ext[2][j] + shift
            for i in range(3)
            for j in range(3)
        }

    def preview_box(self):
        p = self.a if self.a is not None else self.hover
        if p is None:
            return None
        u = AX["Y" if self.normal == "X" else "X"]
        axes = self.frame(u)
        key = (self.normal, self.reverse)
        if key not in self.preview_cache:
            o = sorted(
                self.items,
                key=lambda o: (self.items[o][2].dot(u), o.name),
                reverse=self.reverse,
            )[0]
            self.preview_cache[key] = (o.name, self.extents(o, axes))
        name, ext = self.preview_cache[key]
        shift = self.cross_shift(p, axes, ext) + u * (p.dot(u) - ext[0][1])
        return name, self.section(p, axes, ext, shift), u * (ext[0][2] - ext[0][1])

    def panel(self):
        k = min(
            1.45,
            max(0.9, self.region.width / 1200),
            max(0.85, self.region.height / 600),
        )
        right = min(
            [self.region.width]
            + [
                r.x - self.region.x
                for r in self.area.regions
                if r.type == "UI" and r.width > 5
            ]
        )
        center = V((right - 105 * k, self.region.height - 205 * k))
        return (
            center,
            k,
            {
                (i, j): center + V((x, y)) * (31 * k)
                for i, x in enumerate((0, -1, 1))
                for j, y in enumerate((0, -1, 1))
            },
        )

    def choose(self, key):
        self.history.append(self.state())
        self.side, self.contact = key
        self.keep_depth = False
        self.refresh()

    def pick(self, q):
        self.marker = self.refs.pick(self, q) if self.refs else None
        return self.marker[0].copy() if self.marker else None

    def refresh(self):
        if self.b is None:
            self.end = None
            self.reset_objects()
            return
        direction = self.row_vector(self.b - self.a)
        u = direction.normalized()
        axes = self.frame(u)
        self.sorted_items = self.order or tuple(
            sorted(self.items, key=lambda o: (self.items[o][2].dot(u), o.name))
        )
        order = self.sorted_items[::-1] if self.reverse else self.sorted_items
        offsets = []
        self.sizes = []
        for o in order:
            ext = self.extents(o, axes)
            self.sizes.append(ext[0][2] - ext[0][1])
            offsets.append(
                self.cross_shift(self.a, axes, ext) + u * (self.a.dot(u) - ext[0][0])
            )
            if o == order[0]:
                first_ext = ext
        raw = direction.length
        self.length = (
            raw if self.allow else max(raw, minimum_span(self.sizes, self.pitch))
        )
        self.end = self.b + u * (self.length - raw)
        xs, self.tight = tracks(self.sizes, self.length, self.pitch)
        self.value = (
            xs[1] - xs[0]
            if self.pitch
            else (self.length - sum(self.sizes)) / (len(xs) - 1)
        )
        for o, base, x in zip(order, offsets, xs):
            shift = base + u * x
            if o == order[0]:
                self.cage = self.section(self.a, axes, first_ext, shift)
            target = self.items[o][0] + shift
            if self.keep_depth:
                index = "XYZ".index(self.normal)
                target[index] = self.items[o][0][index]
            o.location = target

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
            self.hover = self.pick(q)
            if self.hover is None:
                self.hover = self.hit(q, self.origin)
            if self.hover is None:
                self.msg = "Edge-on plane. Orbit or choose another normal."
            return
        if self.edit and not self.grip:
            self.marker = None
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
        snap = self.pick(q)
        if snap is not None:
            if self.axis:
                d = AX[self.axis]
                p = base + d * (snap - base).dot(d)
            elif self.free:
                p = snap
            else:
                p = base + self.planar(snap - base)
        elif self.guides and not self.axis and self.grip != "A":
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
        elif self.row_vector(p - self.a).length > 1e-6:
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

    def fields(self):
        return (["Length", "Gap", "Pitch"] if self.b is not None else []) + [
            "Side offset",
            "Normal offset",
        ]

    def input_layout(self):
        w, h = self.region.width, self.region.height
        k = min(bpy.context.preferences.system.ui_scale, 1.55, w / 370, h / 440)
        right = min(
            [w]
            + [
                r.x - self.region.x
                for r in self.area.regions
                if r.type == "UI" and r.width > 5
            ]
        )
        x = max(4, right - 350 * k)
        top = h - 94 * k
        return (
            x,
            top,
            k,
            {name: top - (61 + i * 33) * k for i, name in enumerate(self.fields())},
        )

    def field_value(self, name):
        if name == "Side offset":
            return f"{self.side_offset:g}" + (" (off)" if self.side == 3 else "")
        if name == "Normal offset":
            return f"{self.normal_offset:g}" + (" (off)" if self.keep_depth else "")
        if name == "Length":
            return f"{self.length:.4g}"
        if (name == "Pitch") == self.pitch:
            return f"{self.value:.4g}"
        return (
            "varies"
            if max(
                abs((a + b) - (self.sizes[0] + self.sizes[1]))
                for a, b in zip(self.sizes, self.sizes[1:])
            )
            > 1e-5
            else f"{self.value+(1 if not self.pitch else -1)*(self.sizes[0]+self.sizes[1])/2:.4g}"
        )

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
        selected = None
        if k == "LEFTMOUSE":
            x, _, scale, rows = self.input_layout()
            q = self.xy(e)
            if x <= q.x <= x + 328 * scale:
                selected = next(
                    (name for name, y in rows.items() if abs(q.y - y) <= 16 * scale),
                    None,
                )
            if not selected or selected == self.field:
                return
        if k not in {"TAB", "RET", "NUMPAD_ENTER", "LEFTMOUSE"}:
            if e.unicode and e.unicode.lower() in "0123456789.-+ bumc":
                self.text += e.unicode.lower()
            return
        if self.text:
            try:
                value = distance(self.text, c.scene.unit_settings.scale_length)
                if self.field in ("Side offset", "Normal offset"):
                    if self.field == "Side offset":
                        self.side_offset = value
                        if self.side == 3:
                            self.side = 0
                    else:
                        self.normal_offset = value
                        self.keep_depth = False
                    self.refresh()
                    return self.next_field(k, e.shift, selected)
                length = span(self.sizes, self.field, value)
                if self.field != "Length":
                    self.pitch = self.field == "Pitch"
                direction = self.row_vector(self.b - self.a)
                self.b = self.b + direction.normalized() * (length - direction.length)
                self.refresh()
            except ValueError as err:
                self.msg = str(err)
                return
        self.next_field(k, e.shift, selected)

    def next_field(self, k, shift, selected):
        if k == "TAB" or selected:
            fields = self.fields()
            self.field = (
                selected
                or fields[
                    (fields.index(self.field) + (-1 if shift else 1)) % len(fields)
                ]
            )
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
        if k == "SPACE" and not self.grip:
            if e.value not in {"PRESS", "RELEASE"}:
                return run
            self.frozen = press
            if not press:
                self.rebase(q)
            return run
        if not self.grip and k in {"MOUSEMOVE", "LEFTMOUSE"}:
            center, scale, nodes = self.panel()
            inside = (
                abs(q.x - center.x) < 91 * scale and abs(q.y - center.y) < 83 * scale
            )
            if inside or self.frozen:
                if press and k == "LEFTMOUSE":
                    if not inside:
                        box = self.preview_box() if self.b is None else None
                        points = (
                            box[1] if box else self.cage if self.b is not None else {}
                        )
                        nodes = {key: self.screen(p) for key, p in points.items()}
                    hits = [
                        ((q - xy).length, key)
                        for key, xy in nodes.items()
                        if xy is not None
                    ]
                    if hits and min(hits)[0] < 16 * scale:
                        self.choose(min(hits)[1])
                return run
        if k == "MOUSEMOVE":
            self.move(q, e.shift)
            self.mouse = q
            return run
        if k == "LEFTMOUSE" and e.value == "RELEASE" and self.grip:
            self.move(q, e.shift)
            self.history.append(self.saved)
            self.grip = self.axis = self.anchor = self.hint = self.marker = None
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
        if k == "S":
            self.refs = None if self.refs else References(c, self.items)
            self.marker = None
            self.move(q)
            return run
        if k in {"G", "T"}:
            if not self.grip:
                self.history.append(self.state())
            if k == "G":
                self.side = (self.side + 1) % 4
            elif self.keep_depth:
                self.keep_depth = False
            else:
                self.contact = (self.contact + 1) % 3
            self.refresh()
            return run
        if k == "D":
            if (
                not self.keep_depth
                and self.b is not None
                and self.planar(self.b - self.a).length < 1e-6
            ):
                self.msg = "Draw across the plane before keeping " + self.normal
                return run
            if not self.grip:
                self.history.append(self.state())
            self.keep_depth = not self.keep_depth
            self.refresh()
            self.rebase(q)
            return run
        if k in AX:
            if self.a is None:
                self.normal = k
                self.move(q)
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
            self.move(q)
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
                self.a = self.b = self.order = self.marker = None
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
                p = self.pick(q)
                if p is None:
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
                self.axis = self.hint = self.anchor = self.marker = None
            return run
        if k == "N" and self.b is None:
            self.saved = self.state()
            self.text = ""
            self.field = "Side offset"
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
        if k not in {"TAB", "ONE", "B", "R"}:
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
        self.refresh()
        return run

    def hud(self):
        if bpy.context.area != self.area or bpy.context.region != self.region:
            return
        shader = gpu.shader.from_builtin(
            "2D_UNIFORM_COLOR" if bpy.app.version < (4, 0, 0) else "UNIFORM_COLOR"
        )

        def poly(mode, points, color):
            gpu.state.blend_set("ALPHA")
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

        def dot(q, r, color):
            ring = [
                q + V((math.cos(i * math.pi / 10), math.sin(i * math.pi / 10))) * r
                for i in range(20)
            ]
            poly(
                "TRIS", [p for i in range(20) for p in (q, ring[i - 1], ring[i])], color
            )

        def picker():
            box = self.preview_box() if self.b is None else None
            nodes = box[1] if box else self.cage if self.b is not None else {}
            corners = [(1, 1), (2, 1), (2, 2), (1, 2)]
            if box:
                name, _, d = box
                front = [nodes[k] for k in corners]
                back = [p + d for p in front]
                faces = [front, back] + [
                    [front[i - 1], front[i], back[i], back[i - 1]] for i in range(4)
                ]
                for face in faces:
                    pts = [self.screen(p) for p in face]
                    if any(p is None for p in pts):
                        continue
                    poly(
                        "TRIS",
                        [pts[i] for i in (0, 1, 2, 0, 2, 3)],
                        (0.18, 0.94, 0.83, 0.10),
                    )
                    poly("LINE_STRIP", pts + [pts[0]], (0.34, 1, 0.86, 0.7))
                tag(
                    w / 2,
                    80 * scale,
                    "Preview   "
                    + name
                    + "    /    +"
                    + ("Y" if self.normal == "X" else "X")
                    + " until B",
                    MINT,
                )
            chosen = (
                (self.side, self.contact)
                if not self.keep_depth and self.side != 3
                else None
            )
            if box or self.frozen:
                for key in sorted(nodes, key=lambda key: key == chosen):
                    q = self.screen(nodes[key])
                    if q is not None:
                        dot(q, 6 if key == chosen else 4, DARK)
                        dot(
                            q,
                            4 if key == chosen else 2,
                            GOLD if key == chosen else WHITE,
                        )
            if chosen in nodes:
                anchor = self.a if self.a is not None else self.hover
                if anchor is not None and (nodes[chosen] - anchor).length > 1e-6:
                    line(anchor, nodes[chosen], GOLD)
            if self.marker:
                q = self.screen(self.marker[0])
                if q is not None:
                    dot(q, 8, GOLD)
                    dot(q, 5, DARK)
                    label = self.marker[1]
                    actual = self.moving() if self.b is not None else self.a
                    if actual is not None and (actual - self.marker[0]).length > 1e-5:
                        line(self.marker[0], actual, GOLD)
                        label += " / constrained"
                    tag(q.x, q.y + 32 * scale, label, GOLD)
            center, k, buttons = self.panel()
            x, y = center
            pts = [
                center + V((i, j)) * k
                for i, j in [(-90, -82), (90, -82), (90, 82), (-90, 82)]
            ]
            poly("TRIS", [pts[i] for i in (0, 1, 2, 0, 2, 3)], DARK)
            tag(x, y + 62 * k, "Pick anchor", MINT)
            for i in range(3):
                poly(
                    "LINES",
                    [buttons[i, 1], buttons[i, 2], buttons[1, i], buttons[2, i]],
                    (0.4, 0.55, 0.64, 1),
                )
            for key, q in buttons.items():
                dot(q, 8 * k, GOLD if key == chosen else WHITE)
                dot(q, 4 * k, GOLD if key == chosen else DARK)
            side = ["Center", "Side -", "Side +", "Keep side"][self.side]
            depth = (
                "Keep " + self.normal
                if self.keep_depth
                else ["Center", "Bottom", "Top"][self.contact]
            )
            tag(x, y - 61 * k, side + " / " + depth, GOLD)
            tag(x, y - 98 * k, "Space + click on object")
            if self.side_offset or self.normal_offset:
                tag(
                    x,
                    y - 132 * k,
                    f"Side {self.side_offset:+g}    Up {self.normal_offset:+g} BU",
                )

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
                + (
                    ("View" if self.free else self.normal + " plane normal")
                    + ("   /   Keep original " + self.normal if self.keep_depth else "")
                )
                + "     /     Guides "
                + ("on" if self.guides else "off")
                + ("    /    Snap ON" if self.refs else ""),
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
                    tag(xy.x - 24 * scale, xy.y, "A", MINT)
            else:
                key = self.axis or self.hint
                if key == "Length":
                    tag(w / 2, 116 * scale, "Length only", MINT)
                elif key:
                    p = self.moving()
                    d = AX[key] * self.rv.view_distance * 2
                    line(p - d, p + d, COL[key])
                if self.end is not None:
                    guide_end = self.a + self.row_vector(self.end - self.a)
                    line(self.a, guide_end, GOLD if self.tight else MINT)
                    if (guide_end - self.end).length > 1e-5:
                        line(guide_end, self.end, COL[self.normal])
                    tag(
                        w / 2,
                        78 * scale,
                        f"{self.length:.3f} BU    /    "
                        + ("Pitch" if self.pitch else "Gap")
                        + f" {self.value:.3f}    /    "
                        + (
                            "Projected"
                            if self.keep_depth
                            else ["Center", "Bottom", "Top"][self.contact]
                        )
                        + "    /    "
                        + (
                            "Expanded"
                            if self.length
                            > self.row_vector(self.b - self.a).length + 1e-6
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
            if not self.field:
                picker()
            keys = (
                "Click  Place A    S  Snap    G / T  Anchor    N  Offset"
                if self.a is None
                else (
                    "Drag endpoints     Enter  Apply"
                    if self.edit
                    else "Click  Edit endpoints     Enter  Apply"
                )
                + "     N  Size     Hold XYZ"
            )
            tag(w / 2, 34 * scale, keys + "     H  Help     Esc  Cancel")
            if self.help and not self.field:
                rows = []
                if self.edit:
                    rows.extend(
                        [
                            ("DRAG HANDLES", MINT),
                            ("Drag point A   Move the row", WHITE),
                            ("Drag point B   Resize or turn", WHITE),
                        ]
                    )
                rows.append(("KEYBOARD", GOLD))
                if self.a is None:
                    lines = [
                        "[X] [Y] [Z]   Plane normal",
                        "[C]   Cursor / active center",
                    ]
                else:
                    lines = [
                        "Hold [X] [Y] [Z]   World axis",
                        "[V]   Plane / view     [I]   Guides",
                        "[Shift]   Fine movement",
                    ]
                    if self.b is not None:
                        lines += [
                            "[1]   Gap / pitch     [R]   Reverse",
                            "[B]   Toggle overlap",
                            "[N]   Length, gap or pitch",
                            "[Tab]   Draw / edit",
                        ]
                    lines += ["[Backspace]   Back     [Ctrl Z]   Undo"]
                lines.insert(
                    0,
                    "[D]   Keep original "
                    + self.normal
                    + "   "
                    + ("ON" if self.keep_depth else "OFF"),
                )
                lines += [
                    "[G] Side    [T] Height",
                    "[S] Geometry snap    [N] Offsets",
                    "Hold Space   Pick on object",
                ]
                rows.extend((text, WHITE) for text in lines)
                step = min(32 * scale, (h - 212 * scale) / len(rows))
                left = (
                    max(
                        [0]
                        + [
                            r.x + r.width - self.region.x
                            for r in self.area.regions
                            if r.type == "TOOLS"
                        ]
                    )
                    + 12
                )
                top = h - 92 * scale
                size = max(10, min(int(14 * scale), int(step * 0.65)))
                if bpy.app.version < (4, 0, 0):
                    blf.size(0, size, 72)
                else:
                    blf.size(0, size)
                right = (
                    left
                    + max(blf.dimensions(0, row)[0] for row, _ in rows)
                    + 32 * scale
                )
                bottom = top - step * len(rows) - 12 * scale
                poly(
                    "TRIS",
                    [
                        (left, bottom),
                        (right, bottom),
                        (right, top),
                        (left, bottom),
                        (right, top),
                        (left, top),
                    ],
                    DARK,
                )
                for i, (row, color) in enumerate(rows):
                    blf.position(
                        0,
                        left + 16 * scale,
                        top - 6 * scale - (i + 0.5) * step - size * 0.34,
                        0,
                    )
                    blf.color(0, *color)
                    blf.draw(0, row)
            if self.field:
                x, top, k, rows = self.input_layout()

                def rect(left, bottom, right, upper, color):
                    poly(
                        "TRIS",
                        [
                            (left, bottom),
                            (right, bottom),
                            (right, upper),
                            (left, bottom),
                            (right, upper),
                            (left, upper),
                        ],
                        color,
                    )

                def text(dx, y, t, color=WHITE, size=14):
                    px = max(9, round(size * k))
                    if bpy.app.version < (4, 0, 0):
                        blf.size(0, px, 72)
                    else:
                        blf.size(0, px)
                    blf.position(0, x + dx * k, y - px * 0.34, 0)
                    blf.color(0, *color)
                    blf.draw(0, t)

                last = min(rows.values())
                rect(x, last - 84 * k, x + 328 * k, top, DARK)
                text(
                    16,
                    top - 23 * k,
                    "Row dimensions" if self.b is not None else "Placement offsets",
                    MINT,
                    16,
                )
                text(268, top - 23 * k, "BU", WHITE, 12)
                for name, y in rows.items():
                    focus = name == self.field
                    if focus:
                        rect(
                            x + 7 * k,
                            y - 15 * k,
                            x + 321 * k,
                            y + 15 * k,
                            (0.10, 0.19, 0.22, 1),
                        )
                        rect(x + 7 * k, y - 15 * k, x + 10 * k, y + 15 * k, MINT)
                    text(17, y, name, MINT if focus else WHITE)
                    value = self.field_value(name)
                    if focus:
                        value = (self.text[-14:] + "|") if self.text else "|   " + value
                    text(162, y, value)
                text(
                    16,
                    last - 37 * k,
                    "Click a row or Tab     BU / mm / cm / m",
                    WHITE,
                    12,
                )
                text(
                    16,
                    last - 63 * k,
                    "Enter   Set values       Esc   Discard",
                    MINT,
                    13,
                )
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
