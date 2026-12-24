"""Draw Setuav Studio's isometric icons from small 3D models.

Each ``icon_<name>`` function builds a scene; the camera looks from (+1, +1, +1)
with z up, faces are shaded by one light and outlined. ``python iso.py`` writes
every icon as ``<name>.svg`` into the folder it belongs to (see ``destination``).
"""

import argparse
import itertools
import math
from pathlib import Path

C30 = math.cos(math.radians(30))
LIGHT = (0.45, -0.1, 1.0)
_l = math.sqrt(sum(c * c for c in LIGHT))
LIGHT = tuple(c / _l for c in LIGHT)

COLORS = {
    "f": (0x3C, 0xBC, 0xFF),  # fuselage blue
    "w": (0xFF, 0xE2, 0x3A),  # wing yellow
    "m": (0xDE, 0xE2, 0xE8),  # metal gray
    "a": (0xFF, 0x5C, 0x4A),  # accent red
    "c": (0x7C, 0x84, 0x90),  # carbon
    "e": (0x4C, 0xD9, 0x7B),  # electrical green
    "k": (0x4A, 0x4E, 0x55),  # black lead
    "l": (0xA6, 0xDA, 0xFF),  # motor light blue
    "s": (0xE6, 0xC8, 0x8C),  # propeller sand
    "o": (0xFF, 0xA0, 0x40),  # folder orange
    "p": (0xFF, 0xB8, 0x6B),  # pod light orange
    "u": (0xE8, 0xC8, 0x6A),  # point mass light gold
    "x": (0xFF, 0xFF, 0xFF),  # paper white
    "t": (0x00, 0xD1, 0xD1),  # spar tube cyan, as in the 3D view
    "h": (0xFF, 0x69, 0xB5),  # hinge tube pink, as in the 3D view
    "b50": (0x45, 0x89, 0xFF),  # IBM Carbon Blue 50 (airframe geometry group)
    "t50": (0x00, 0x9D, 0x9A),  # IBM Carbon Teal 50 (propulsion & battery group)
    "cg40": (0xA2, 0xA9, 0xB0),  # IBM Carbon Cool-Gray 40 (brushed steel)
    "carb": (0x4D, 0x55, 0x62),  # dark carbon-graphite rings/clamps
    "glass": (0x24, 0x2B, 0x36),  # dark intake / recess
}
OUTLINE = "#16191d"


def sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def norm(v):
    length = math.sqrt(sum(c * c for c in v)) or 1.0
    return tuple(c / length for c in v)


def rotate(p, axis, deg):
    a = math.radians(deg)
    c, s_ = math.cos(a), math.sin(a)
    x, y, z = p
    if axis == "x":
        return (x, y * c - z * s_, y * s_ + z * c)
    if axis == "y":
        return (x * c + z * s_, y, -x * s_ + z * c)
    return (x * c - y * s_, x * s_ + y * c, z)


def badge_svg(glyph):
    """A red glyph in the lower-right corner of the icon, outlined for contrast."""
    red = "#{:02x}{:02x}{:02x}".format(*COLORS["a"])
    if glyph == "magnifier":
        lens = '<circle cx="16.6" cy="16.6" r="3.9" fill="none" stroke="{c}" stroke-width="{w}"/>'
        handle = '<path d="M19.4 19.4 L22.6 22.6" stroke="{c}" stroke-width="{w}" stroke-linecap="round"/>'
        return (
            lens.format(c=OUTLINE, w=3.6)
            + handle.format(c=OUTLINE, w=4.2)
            + lens.format(c=red, w=1.7)
            + handle.format(c=red, w=2.3)
        )
    if glyph == "point":
        return f'<circle cx="18.6" cy="18.6" r="3.6" fill="{red}" stroke="{OUTLINE}" stroke-width="1.1"/>'
    text = (
        'x="18.4" y="23.2" text-anchor="middle" font-family="DejaVu Sans, Arial, sans-serif" '
        'font-weight="bold" font-size="13"'
    )
    return (
        f'<text {text} fill="{OUTLINE}" stroke="{OUTLINE}" stroke-width="2.2" stroke-linejoin="round">{glyph}</text>'
        f'<text {text} fill="{red}">{glyph}</text>'
    )


class Scene:
    def __init__(self, turn=(), body="m", badge=None, fit=22.8, overlay=""):
        self.faces = []
        self.overlay = overlay  # SVG drawn over the icon, in its 24 px box
        self.fit = fit  # pixels the icon's longer side fills
        self.badge = badge  # glyph of the red analysis badge in the lower-right corner
        self.body = body  # color of the neutral ("n") and ghost ("g") faces
        self.turn = turn  # (axis, degrees) rotations applied to every point

    def face(self, pts, color="n", layer=0, two_sided=False):
        for axis, deg in self.turn:
            pts = [rotate(p, axis, deg) for p in pts]
        n = (0, 0, 0)
        for i in range(1, len(pts) - 1):
            c = cross(sub(pts[i], pts[0]), sub(pts[i + 1], pts[0]))
            n = (n[0] + c[0], n[1] + c[1], n[2] + c[2])
        n = norm(n)
        if n[0] + n[1] + n[2] <= 1e-6:
            if not two_sided:
                return
            n = (-n[0], -n[1], -n[2])
        self.faces.append((layer, pts, n, color))

    def loft(self, rings, color="n", caps=(True, True), layer=0, flip=False):
        k = len(rings[0])
        for r0, r1 in itertools.pairwise(rings):
            for i in range(k):
                q = [r0[i], r0[(i + 1) % k], r1[(i + 1) % k], r1[i]]
                self.face(q[::-1] if flip else q, color, layer)
        if caps[0]:
            self.face(rings[0][::-1] if not flip else rings[0], color, layer)
        if caps[1]:
            self.face(rings[-1] if not flip else rings[-1][::-1], color, layer)

    def box(self, x0, y0, z0, x1, y1, z1, color="n", layer=0):
        b = [(x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0)]
        t = [(x, y, z1) for x, y, _ in b]
        self.loft([b, t], color, layer=layer)

    def natural_scale(self):
        """The scale that fits this icon alone into the 24 px box."""

        def proj(p):
            return ((p[1] - p[0]) * C30, (p[0] + p[1]) * 0.5 - p[2])

        pts = [proj(p) for _layer, face, _n, _c in self.faces for p in face]
        xs = [x for x, _ in pts]
        ys = [y for _, y in pts]
        return self.fit / max(max(xs) - min(xs), max(ys) - min(ys))

    def svg(self, scale=None):
        def proj(p):
            return ((p[1] - p[0]) * C30, (p[0] + p[1]) * 0.5 - p[2])

        polys = []
        for _layer, pts, n, color in sorted(
            self.faces, key=lambda f: (f[0], sum(sum(p) for p in f[1]) / len(f[1]))
        ):
            b = 0.64 + 0.45 * max(0.0, sum(a * light for a, light in zip(n, LIGHT, strict=True)))
            base = COLORS[self.body if color in ("n", "g") else color]
            rgb = "#{:02x}{:02x}{:02x}".format(*tuple(min(255, round(c * b)) for c in base))
            polys.append(([proj(p) for p in pts], rgb, color == "g"))
        xs = [x for pl, _, _ in polys for x, _ in pl]
        ys = [y for pl, _, _ in polys for _, y in pl]
        w, h = max(xs) - min(xs), max(ys) - min(ys)
        s = scale or self.fit / max(w, h)
        cx = cy = 10.8 if self.badge else 12.0
        ox = cx - (min(xs) + max(xs)) / 2 * s
        oy = cy - (min(ys) + max(ys)) / 2 * s

        def path(pl, c):
            return (
                f'<path d="M{" L".join(f"{x * s + ox:.2f} {y * s + oy:.2f}" for x, y in pl)} Z" '
                f'fill="{c}" stroke="{c}" stroke-width="0.25" stroke-linejoin="round"/>'
            )

        def outline(pl):
            return (
                f'<path d="M{" L".join(f"{x * s + ox:.2f} {y * s + oy:.2f}" for x, y in pl)} Z" '
                f'fill="{OUTLINE}" stroke="{OUTLINE}" stroke-width="1.1" stroke-linejoin="round"/>'
            )

        under = "".join(outline(pl) for pl, c, g in polys if not g)
        ghost = "".join(path(pl, c) for pl, c, g in polys if g)
        ghost_under = "".join(outline(pl) for pl, c, g in polys if g)
        body = (
            (f'<g opacity="0.78">{ghost_under}{ghost}</g>' if ghost else "")
            + under
            + "".join(path(pl, c) for pl, c, g in polys if not g)
        )
        if self.badge:
            body += badge_svg(self.badge)
        body += self.overlay
        return f'<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24">{body}</svg>'


def ring(center, axis, r, n=16, ry=None, phase=0.0):
    """Circle (or ellipse) of radius r around an axis 'x', 'y' or 'z'."""
    ry = ry or r
    out = []
    for i in range(n):
        a = 2 * math.pi * i / n + phase
        u, v = r * math.cos(a), ry * math.sin(a)
        cx, cy, cz = center
        out.append(
            {"x": (cx, cy + u, cz + v), "y": (cx + u, cy, cz + v), "z": (cx + u, cy + v, cz)}[axis]
        )
    return out


def cylinder(sc, center, axis, r, length, color="n", n=18, layer=0):
    c0 = center
    d = {"x": (length, 0, 0), "y": (0, length, 0), "z": (0, 0, length)}[axis]
    c1 = (c0[0] + d[0], c0[1] + d[1], c0[2] + d[2])
    r0, r1 = ring(c0, axis, r, n), ring(c1, axis, r, n)
    if axis == "y":
        r0, r1 = r0[::-1], r1[::-1]
    sc.loft([r0, r1], color, layer=layer)


# --- wing -------------------------------------------------------------------
TH = 0.2


def thick(c):
    c = min(max(c, 0.0), 1.0)
    return (
        5
        * TH
        * (0.2969 * math.sqrt(c) - 0.126 * c - 0.3516 * c * c + 0.2843 * c**3 - 0.1036 * c**4)
    )


def airfoil(c0, c1, n=14):
    cs = [c0 + (c1 - c0) * (1 - math.cos(math.pi * i / n)) / 2 for i in range(n + 1)]
    top = [(c, thick(c)) for c in cs]
    bot = [(c, -thick(c)) for c in reversed(cs)]
    return top + bot


SPAN = 1.8


def wing_station(s):  # s: 0 tip .. SPAN root ; returns (le_x, chord)
    f = s / SPAN
    return (0.35 * (1 - f), 0.8 + 0.6 * f)


def wing_piece(sc, s0, s1, c0, c1, color="n", z_off=0.0, dz=0.0, station=None):
    rings = []
    for s in (s0, s1):
        le, ch = (station or wing_station)(s)
        y = s
        rings.append(
            [(le + c * ch, y, (t + z_off) * ch + dz * (c - c0) * ch) for c, t in airfoil(c0, c1)]
        )
    sc.loft(rings, color)


def wing(sc, skip=None):
    wing_piece(sc, 0, SPAN, 0, 1)


def icon_geometry_add_lifting_surface():
    sc = Scene((("y", 28), ("z", -12)), body="b50")
    wing(sc)
    return sc


def icon_geometry_add_control_surface():
    sc = Scene((("y", 28), ("z", -12)), body="b50")
    wing_piece(sc, 0, 0.15, 0, 1)
    wing_piece(sc, 0.15, 1.2, 0, 0.66)
    wing_piece(sc, 0.17, 1.18, 0.68, 1, "a")
    wing_piece(sc, 1.2, SPAN, 0, 1)
    return sc


def icon_geometry_add_root_fairing():
    """Carbon Blue 50 wing with a flared red LERX/strake root fairing at the root end."""
    sc = Scene((("y", 28), ("z", -12)), body="b50")
    blend_start = 1.05
    wing_piece(sc, 0, blend_start, 0, 1)

    rings = []
    n_steps = 8
    for i in range(n_steps + 1):
        u = i / n_steps
        s = blend_start + (SPAN - blend_start) * u
        le, ch = wing_station(s)
        w = u * u
        le_ext = 0.42 * ch * w
        te_ext = 0.36 * ch * w
        ch_b = ch + le_ext + te_ext
        th_scale = 1.0 + 0.30 * w
        rings.append([(le - le_ext + c * ch_b, s, t * ch * th_scale) for c, t in airfoil(0, 1)])
    sc.loft(rings, "a")
    return sc


def icon_geometry_add_winglet():
    """Carbon Blue 50 wing extending right with a curved red sharklet winglet sweeping sharply upward."""
    sc = Scene((("z", 36), ("x", 4)), body="b50")
    tip_y = 1.15

    def _st(s):
        f = s / tip_y  # 0 root -> 1 tip
        return (0.20 * f, 1.32 - 0.36 * f)

    wing_piece(sc, 0.0, tip_y, 0, 1, station=_st)

    le0, ch0 = _st(tip_y)
    rings = []
    n_steps = 14
    arc_len = 1.55
    y_cur = tip_y
    z_cur = 0.0
    prev_cant = 0.0
    for i in range(n_steps + 1):
        u = i / n_steps
        t_bend = min(u / 0.45, 1.0)
        cant = math.radians(78.0 * 0.5 * (1.0 - math.cos(math.pi * t_bend)))
        if i > 0:
            ds = arc_len / n_steps
            avg = 0.5 * (prev_cant + cant)
            y_cur += ds * math.cos(avg)
            z_cur += ds * math.sin(avg)
        prev_cant = cant
        ch_u = ch0 * (1.0 - 0.50 * u)
        le_u = le0 + 0.46 * (u**1.15)
        cos_c, sin_c = math.cos(cant), math.sin(cant)
        rings.append(
            [
                (le_u + c * ch_u, y_cur - t * ch_u * sin_c, z_cur + t * ch_u * cos_c)
                for c, t in airfoil(0, 1)
            ]
        )
    sc.loft(rings, "a")
    return sc


def icon_geometry_add_boom():
    """Tapered Carbon Blue 50 hollow tailboom with machined steel end wall and carbon clamp bands."""
    sc = Scene((("z", -18),), body="b50", fit=18.8)
    length = 3.7
    n = 28
    outer = [
        ring((0, 0.0, 0), "y", 0.32, n)[::-1],
        ring((0, length, 0), "y", 0.19, n)[::-1],
    ]
    inner = [
        ring((0, 0.0, 0), "y", 0.22, n)[::-1],
        ring((0, length, 0), "y", 0.115, n)[::-1],
    ]
    sc.loft(inner, "carb", caps=(False, False), layer=0, flip=True)
    sc.loft(outer, "n", caps=(True, False), layer=1)
    o_ring, i_ring = outer[1], inner[1]
    for j in range(n):
        sc.face(
            [o_ring[j], o_ring[(j + 1) % n], i_ring[(j + 1) % n], i_ring[j]],
            "m",
            layer=2,
            two_sided=True,
        )
    for y_pos, rad in ((0.85, 0.305), (2.35, 0.252)):
        c0 = ring((0, y_pos, 0), "y", rad, n)[::-1]
        c1 = ring((0, y_pos + 0.22, 0), "y", rad - 0.008, n)[::-1]
        sc.loft([c0, c1], "carb", caps=(False, False), layer=2)
    return sc


def icon_geometry_add_pod():
    """Compact Carbon Blue 50 pod with a flat circular front face toward the viewer."""
    sc = Scene((("z", -18),), body="b50", fit=17.5)
    n = 36
    stations_y = [
        (0.00, 0.04),
        (0.32, 0.21),
        (0.72, 0.36),
        (1.18, 0.44),
        (1.62, 0.44),
        (1.92, 0.40),
        (2.08, 0.35),
    ]
    body_rings = [ring((0, y, 0), "y", r, n)[::-1] for y, r in stations_y]
    sc.loft(body_rings, "n", caps=(True, True), layer=0)
    return sc


def tube(sc, r_out, r_in, length, color, n=36):
    """Hollow tube along y, open end facing the viewer."""
    outer = [ring((0, 0, 0), "y", r_out, n)[::-1], ring((0, length, 0), "y", r_out, n)[::-1]]
    inner = [ring((0, 0, 0), "y", r_in, n)[::-1], ring((0, length, 0), "y", r_in, n)[::-1]]
    sc.loft(inner, color, caps=(False, False), layer=0, flip=True)
    sc.loft(outer, color, caps=(False, False), layer=1)
    o, i = outer[1], inner[1]
    for j in range(n):
        sc.face([o[j], o[(j + 1) % n], i[(j + 1) % n], i[j]], color, layer=2, two_sided=True)


def icon_manufacturing_spar():
    sc = Scene((("z", -20),), body="c")
    tube(sc, 0.32, 0.22, 3.0, "c")
    return sc


def icon_manufacturing_wing_joint():
    """A hex-head screw with a threaded shank."""
    sc = Scene((("y", 18), ("z", -20)))
    r_major, r_minor, pitch, length = 0.3, 0.22, 0.2, 2.1
    rings = []
    steps = int(length / (pitch / 2))
    for i in range(steps + 1):
        z = -length + i * pitch / 2
        r = r_major if i % 2 else r_minor
        if z < -length + 0.35:  # pointed tip
            r *= max((z + length) / 0.35, 0.05)
        rings.append(ring((0, 0, z), "z", r, 24))
    sc.loft(rings, "n")
    sc.loft([ring((0, 0, 0.0), "z", 0.62, 6), ring((0, 0, 0.42), "z", 0.62, 6)], "n", layer=1)
    sc.loft([ring((0, 0, 0.42), "z", 0.58, 6), ring((0, 0, 0.5), "z", 0.5, 6)], "n", layer=1)
    return sc


def icon_manufacturing_servo_bay():
    """A hobby servo: body with mounting ears and its output spline."""
    sc = Scene((("z", -10),))
    L, W, H = 1.6, 0.8, 1.45  # body length (x), width (y), height (z)
    sc.box(-L / 2, -W / 2, 0.0, L / 2, W / 2, H, "e")
    ear_z = H * 0.72
    sc.box(-L / 2 - 0.32, -W / 2, ear_z, L / 2 + 0.32, W / 2, ear_z + 0.12, "e")
    shaft_x = L / 2 - 0.42
    cylinder(sc, (shaft_x, 0, H), "z", 0.3, 0.1, "e", n=28)
    cylinder(sc, (shaft_x, 0, H + 0.1), "z", 0.1, 0.12, "m", n=16)
    return sc


# --- fuselage ---------------------------------------------------------------
FUS_L, FUS_R, SEG = 2.5, 0.6, 28


def interp_r(x):
    """Streamlined fuselage radius: rounded nose at x = FUS_L, tapering tail."""
    t = x / FUS_L
    if t >= 0.78:
        u = min((t - 0.78) / 0.22, 1.0)
        return FUS_R * max(1 - u**2.2, 0.0) ** (1 / 2.2) + 0.004
    if t >= 0.6:
        return FUS_R
    u = t / 0.6
    return FUS_R * (0.16 + 0.84 * math.sin(u * math.pi / 2) ** 0.9)


def stations(x0=0.0, x1=FUS_L):
    xs = [x0 + (x1 - x0) * i / 20 for i in range(21)]
    if x1 >= FUS_L - 1e-9:
        xs = [x for x in xs if x < FUS_L * 0.88] + [
            FUS_L * (0.88 + 0.12 * (1 - math.cos(math.pi / 2 * i / 6))) for i in range(7)
        ]
    return sorted({round(x, 5) for x in xs if x0 <= x <= x1})


def fus_ring(x, scale=1.0):
    r = interp_r(x) * scale
    return ring((x, 0, 0), "x", r, SEG, ry=r * 1.05)


def plate(sc, pts, z0, z1, color="n"):
    sc.loft([[(x, y, z0) for x, y in pts], [(x, y, z1) for x, y in pts]], color)


def tail(sc):
    pts2 = [(0.0, 0.05), (0.62, 0.08), (0.34, 0.95), (0.1, 0.95)]
    t = 0.04
    sc.loft([[(x, -t, z) for x, z in pts2], [(x, t, z) for x, z in pts2]], "n")
    plate(sc, [(0.0, 0.0), (0.42, 0.0), (0.28, 0.6), (0.06, 0.6)], -0.02, 0.03)
    plate(sc, [(0.0, -0.6), (0.28, -0.6), (0.42, 0.0), (0.0, 0.0)], -0.02, 0.03)


def fuselage(sc, x0=0.0, x1=FUS_L, color="n"):
    sc.loft([fus_ring(x) for x in stations(x0, x1)], color)


def _superellipse_ring_x(x, ry, rz, z0=0.0, n=24, p=2.5):
    pts = []
    for i in range(n):
        a = 2.0 * math.pi * i / n
        ca, sa = math.cos(a), math.sin(a)
        y = math.copysign(abs(ca) ** (2.0 / p), ca) * ry
        z = z0 + math.copysign(abs(sa) ** (2.0 / p), sa) * rz
        pts.append((x, y, z))
    return pts


def icon_geometry_add_fuselage():
    """Parametric Carbon Blue 50 UAV fuselage with structural station bulkhead rings."""
    sc = Scene((("z", -14), ("y", 10)), body="b50", fit=22.4)
    length = 3.55

    def profile(t):
        if t > 0.78:
            u = (t - 0.78) / 0.22
            r = max(1.0 - u**2.0, 0.0) ** 0.5
            return (0.49 * r + 0.015, 0.46 * r + 0.015, -0.05 * u)
        if t > 0.44:
            return (0.49, 0.46, 0.0)
        u = t / 0.44
        s = 0.20 + 0.80 * (math.sin(u * math.pi / 2.0) ** 0.85)
        return (0.49 * s, 0.46 * s, 0.15 * (1.0 - s))

    ts = sorted(
        {round(i / 22, 4) for i in range(23)}
        | {round(0.84 + 0.16 * (1.0 - math.cos(math.pi * 0.5 * i / 6)), 4) for i in range(7)}
    )
    sc.loft([_superellipse_ring_x(t * length, *profile(t), n=24, p=2.5) for t in ts], "n")
    for t_ring in (0.30, 0.56, 0.78):
        t0, t1 = t_ring - 0.022, t_ring + 0.022
        ry0, rz0, z0 = profile(t0)
        ry1, rz1, z1 = profile(t1)
        r0 = _superellipse_ring_x(t0 * length, ry0 * 1.07, rz0 * 1.07, z0, n=24, p=2.5)
        r1 = _superellipse_ring_x(t1 * length, ry1 * 1.07, rz1 * 1.07, z1, n=24, p=2.5)
        sc.loft([r0, r1], "carb", caps=(False, False), layer=1)
    return sc


def icon_manufacturing_nose_cut():
    sc = Scene((("z", -22),), body="b50")
    cut = FUS_L * 0.8
    sc.loft([fus_ring(x) for x in stations(0.0, cut)], "n")
    nose = [fus_ring(cut)] + [fus_ring(x) for x in stations(cut, FUS_L) if x > cut]
    shift = 0.22
    sc.loft([[(p[0] + shift, p[1], p[2]) for p in r] for r in nose], "a")
    return sc


def icon_manufacturing_access_cover():
    sc = Scene((("z", -22),), body="b50")
    fuselage(sc)
    xs = list(stations(0.95, 2.0))
    arcs = []
    for x in xs:
        r = interp_r(x) * 1.04
        arcs.append(
            [
                (x, r * math.cos(a), r * 1.05 * math.sin(a))
                for a in (math.radians(15 + 125 * i / 14) for i in range(15))
            ]
        )
    for r0, r1 in itertools.pairwise(arcs):
        for i in range(len(r0) - 1):
            sc.face([r0[i], r0[i + 1], r1[i + 1], r1[i]], "a", layer=1)
    return sc


def icon_manufacturing_fuselage_shell():
    sc = Scene(body="b50")
    xs = stations(0.45 * FUS_L, 0.8 * FUS_L)
    outer = [fus_ring(x) for x in xs]
    inner = [fus_ring(x, 0.8) for x in xs]
    sc.loft(inner, "a", caps=(False, False), layer=0, flip=True)
    sc.loft(outer, "n", caps=(False, False), layer=1)
    o, i = outer[-1], inner[-1]
    k = len(o)
    for j in range(k):
        sc.face([o[j], o[(j + 1) % k], i[(j + 1) % k], i[j]], "n", layer=2, two_sided=True)
    return sc


def icon_manufacturing_landing_skid():
    """Carbon Blue 50 fuselage belly with an accent red curved belly landing skid."""
    sc = Scene((("z", -14), ("y", 6)), body="b50", fit=21.2)
    body_stations = [
        (-1.25, 0.36, 0.32, 0.18),
        (-0.55, 0.56, 0.48, 0.14),
        (0.35, 0.56, 0.48, 0.14),
        (0.95, 0.42, 0.36, 0.12),
        (1.30, 0.12, 0.10, 0.10),
    ]
    sc.loft(
        [_superellipse_ring_x(x, ry, rz, z0, n=22) for x, ry, rz, z0 in body_stations],
        "n",
        layer=1,
    )
    spine = [
        (-1.05, -0.58, -0.44),
        (-0.55, -0.60, -0.46),
        (0.20, -0.60, -0.46),
        (0.68, -0.52, -0.38),
        (1.02, -0.34, -0.20),
        (1.24, -0.08, 0.02),
    ]
    hw = 0.13
    rings = [[(x, -hw, zb), (x, hw, zb), (x, hw, zt), (x, -hw, zt)] for x, zb, zt in spine]
    sc.loft(rings, "a", caps=(True, True), layer=2)
    sc.box(-0.72, -0.11, -0.46, -0.42, 0.11, -0.18, "a", layer=1)
    sc.box(0.20, -0.11, -0.46, 0.50, 0.11, -0.18, "a", layer=1)
    return sc


def icon_manufacturing_air_vent():
    """Carbon Blue 50 fuselage section with an accent red NACA cooling scoop and dark throat."""
    sc = Scene((("z", -14), ("y", 8)), body="b50", fit=21.4)
    body_stations = [
        (-1.35, 0.52, 0.46, 0.0),
        (-0.50, 0.62, 0.54, 0.0),
        (0.50, 0.62, 0.54, 0.0),
        (1.35, 0.46, 0.40, 0.0),
    ]
    sc.loft(
        [_superellipse_ring_x(x, ry, rz, z0, n=24) for x, ry, rz, z0 in body_stations],
        "n",
        layer=0,
    )
    scoop_rings = [
        [(-0.62, -0.12, 0.52), (-0.62, 0.12, 0.52), (-0.62, 0.09, 0.56), (-0.62, -0.09, 0.56)],
        [(0.02, -0.26, 0.50), (0.02, 0.26, 0.50), (0.02, 0.22, 0.72), (0.02, -0.22, 0.72)],
        [(0.52, -0.34, 0.46), (0.52, 0.34, 0.46), (0.52, 0.30, 0.80), (0.52, -0.30, 0.80)],
    ]
    sc.loft(scoop_rings, "a", caps=(True, False), layer=1)
    sc.face(
        [(0.52, -0.28, 0.48), (0.52, 0.28, 0.48), (0.52, 0.24, 0.74), (0.52, -0.24, 0.74)],
        "glass",
        layer=2,
        two_sided=True,
    )
    return sc


def icon_manufacturing_boom_joint():
    """Round Carbon Blue 50 boom halves joined by an accent red coupler sleeve and steel pins."""
    sc = Scene((("z", -18),), body="b50", fit=20.6)
    n = 28
    sc.loft(
        [ring((0, 0.0, 0), "y", 0.30, n)[::-1], ring((0, 1.18, 0), "y", 0.30, n)[::-1]],
        "n",
        caps=(True, True),
        layer=0,
    )
    sc.loft(
        [ring((0, 1.08, 0), "y", 0.43, n)[::-1], ring((0, 2.22, 0), "y", 0.43, n)[::-1]],
        "a",
        caps=(True, True),
        layer=1,
    )
    cylinder(sc, (0.0, 1.38, 0.36), "z", 0.09, 0.28, "m", n=14, layer=2)
    cylinder(sc, (0.0, 1.92, 0.36), "z", 0.09, 0.28, "m", n=14, layer=2)
    outer = [ring((0, 2.14, 0), "y", 0.30, n)[::-1], ring((0, 3.35, 0), "y", 0.30, n)[::-1]]
    inner = [ring((0, 2.14, 0), "y", 0.18, n)[::-1], ring((0, 3.35, 0), "y", 0.18, n)[::-1]]
    sc.loft(inner, "carb", caps=(False, False), layer=1, flip=True)
    sc.loft(outer, "n", caps=(False, False), layer=2)
    o_ring, i_ring = outer[1], inner[1]
    for j in range(n):
        sc.face(
            [o_ring[j], o_ring[(j + 1) % n], i_ring[(j + 1) % n], i_ring[j]],
            "m",
            layer=3,
            two_sided=True,
        )
    return sc


def icon_manufacturing_body_joint():
    """Parted Carbon Blue 50 fuselage halves showing an accent red stepped joiner lip."""
    sc = Scene((("z", -14), ("y", 8)), body="b50", fit=21.2)
    n = 24
    rear = [
        _superellipse_ring_x(-1.45, 0.44, 0.40, 0.0, n),
        _superellipse_ring_x(-0.80, 0.58, 0.52, 0.0, n),
        _superellipse_ring_x(-0.18, 0.60, 0.54, 0.0, n),
    ]
    sc.loft(rear, "n", caps=(True, True), layer=0)
    lip = [
        _superellipse_ring_x(-0.18, 0.50, 0.45, 0.0, n),
        _superellipse_ring_x(0.26, 0.50, 0.45, 0.0, n),
    ]
    sc.loft(lip, "a", caps=(False, True), layer=1)
    front = [
        _superellipse_ring_x(0.34, 0.60, 0.54, 0.0, n),
        _superellipse_ring_x(0.95, 0.54, 0.48, 0.0, n),
        _superellipse_ring_x(1.48, 0.34, 0.30, 0.0, n),
    ]
    sc.loft(front, "n", caps=(True, True), layer=2)
    return sc


def icon_vehicle():
    """V-tail tactical UAV: Cool-Gray 40 fuselage with Carbon Blue 50 wings and V-tail."""
    sc = Scene((("z", -30),), body="b50", fit=22.6)
    sc.loft([fus_ring(x, 0.44) for x in stations()], "cg40")

    def surface(y0, y1, le0, ch0, le1, ch1, z0, z1, flip=False):
        rings = []
        for yy, le, ch, z in ((y0, le0, ch0, z0), (y1, le1, ch1, z1)):
            rings.append(
                [(le + c * ch, (-yy if flip else yy), z + t * ch) for c, t in airfoil(0, 1)]
            )
        if flip:
            rings = [r[::-1] for r in rings]
        sc.loft(rings, "b50")

    x_le = 0.45 * FUS_L
    for flip in (False, True):
        surface(0.16, 2.55, x_le, 0.54, x_le + 0.26, 0.26, 0.05, 0.14, flip)
        surface(0.05, 0.78, 0.04, 0.38, -0.10, 0.22, 0.05, 0.64, flip)
    return sc


# --- propulsion -------------------------------------------------------------
def motor(sc, x=0.0, color="t50", mount_color="cg40"):
    cylinder(sc, (x - 0.30, 0, 0), "x", 0.50, 0.24, mount_color, n=32)
    cylinder(sc, (x - 0.06, 0, 0), "x", 0.44, 0.08, "m", n=32)
    cylinder(sc, (x + 0.02, 0, 0), "x", 0.56, 0.62, color, n=32)
    cylinder(sc, (x + 0.64, 0, 0), "x", 0.20, 0.09, "m", n=20)
    cylinder(sc, (x + 0.73, 0, 0), "x", 0.08, 0.36, "m", n=12)


def icon_propulsion_motor():
    sc = Scene()
    motor(sc)
    return sc


def icon_manufacturing_motor_mount():
    sc = Scene()
    motor(sc)
    sc.box(-0.42, -0.85, -0.85, -0.27, 0.85, 0.85, "a")
    return sc


def blade(sc, x, angle, length=1.6, color="n"):
    a = math.radians(angle)
    u = (0, math.cos(a), math.sin(a))
    v = (0, -math.sin(a), math.cos(a))
    k = length / 1.6
    shape = [
        (0.15, -0.1),
        (0.5 * k, -0.2),
        (1.15 * k, -0.15),
        (1.5 * k, -0.1),
        (length, -0.03),
        (length, 0.04),
        (1.5 * k, 0.1),
        (1.1 * k, 0.22),
        (0.55 * k, 0.26),
        (0.15, 0.15),
    ]

    def pt(s, w, dx):
        return (x + dx, u[1] * s + v[1] * w, u[2] * s + v[2] * w)

    sc.loft([[pt(s, w, 0) for s, w in shape], [pt(s, w, 0.06) for s, w in shape]], color)


def propeller(sc, x=0.0, color="s", length=1.6):
    for angle in (90, 210, 330):
        blade(sc, x, angle, length, color)
    cylinder(sc, (x - 0.06, 0, 0), "x", 0.26, 0.2, color, n=18)
    rings = [
        ring((x + 0.12 + 0.36 * t, 0, 0), "x", 0.26 * (1 - t) ** 0.7 + 0.001, 18)
        for t in (0, 0.3, 0.6, 1.0)
    ]
    sc.loft(rings, color)


def icon_propulsion_propeller():
    """Brushed steel 3-blade propeller with machined spinner."""
    sc = Scene((("z", 45),))
    for angle in (90, 210, 330):
        blade(sc, 0.0, angle, length=1.6, color="cg40")
    cylinder(sc, (-0.06, 0, 0), "x", 0.26, 0.2, "m", n=20)
    rings = [
        ring((0.12 + 0.36 * t, 0, 0), "x", 0.26 * (1 - t) ** 0.7 + 0.002, 20)
        for t in (0, 0.3, 0.6, 1.0)
    ]
    sc.loft(rings, "m")
    return sc


def icon_propulsion_propulsor():
    """Carbon Teal 50 outrunner motor with brushed steel 3-blade propeller and spinner."""
    sc = Scene((), body="t50", fit=21.2)
    motor(sc)
    for angle in (90, 210, 330):
        blade(sc, 1.15, angle, length=1.32, color="cg40")
    cylinder(sc, (1.09, 0, 0), "x", 0.27, 0.18, "m", n=20)
    rings = [
        ring((1.27 + 0.38 * t, 0, 0), "x", 0.27 * (1 - t) ** 0.72 + 0.002, 20)
        for t in (0, 0.3, 0.6, 1.0)
    ]
    sc.loft(rings, "m")
    return sc


def icon_propulsion_battery():
    """Chamfered Carbon Teal 50 hard-case battery module with brushed steel lid, charge bars, and bolt."""
    sc = Scene((("z", 24),), body="t50", fit=20.2)
    w, length, height, ch = 1.08, 1.95, 1.15, 0.14

    def rect_ch(z, m=0.0):
        x0, x1 = -m, w + m
        y0, y1 = -m, length + m
        return [
            (x0 + ch, y0, z),
            (x1 - ch, y0, z),
            (x1, y0 + ch, z),
            (x1, y1 - ch, z),
            (x1 - ch, y1, z),
            (x0 + ch, y1, z),
            (x0, y1 - ch, z),
            (x0, y0 + ch, z),
        ]

    sc.loft([rect_ch(0.0), rect_ch(height * 0.78)], "n")
    sc.loft([rect_ch(height * 0.78, 0.04), rect_ch(height, 0.04)], "cg40", layer=1)
    for idx in range(3):
        yy0 = 0.40 + idx * 0.42
        sc.box(w * 0.34, yy0, height, w * 0.66, yy0 + 0.24, height + 0.06, "n", layer=2)
    bolt = [
        (0.98, 0.96),
        (0.70, 0.46),
        (0.92, 0.46),
        (0.74, 0.04),
        (1.20, 0.60),
        (0.96, 0.60),
        (1.18, 0.96),
    ]
    x = w + 0.006
    sc.face([(x, y, 0.12 + z * (height * 0.62)) for y, z in bolt], "x", layer=1, two_sided=True)
    return sc


def icon_point_mass():
    """3D CG medallion coin matching center_of_gravity (red and metallic quadrants, steel rim)."""
    turn = (("y", -35.26 - 10.0), ("z", 45.0 - 26.0))
    sc = Scene(turn, body="a", fit=18.8)
    r_out, r_in = 1.0, 0.84
    n_q = 12
    n_tot = 4 * n_q
    x0, x1 = -0.19, 0.19

    r_back = ring((x0, 0, 0), "x", r_out, n_tot)
    r_front = ring((x1, 0, 0), "x", r_out, n_tot)
    sc.loft([r_back, r_front], "c", caps=(True, False), layer=0)

    r_in_front = ring((x1, 0, 0), "x", r_in, n_tot)
    for j in range(n_tot):
        jn = (j + 1) % n_tot
        sc.face([r_front[j], r_front[jn], r_in_front[jn], r_in_front[j]], "c", layer=1)

    phase = math.radians(14.0)
    for q in range(4):
        q_col = "a" if q % 2 == 0 else "m"
        a0 = phase + q * math.pi / 2.0
        a1 = phase + (q + 1) * math.pi / 2.0
        pts = [(x1, 0.0, 0.0)] + [
            (
                x1,
                r_in * math.cos(a0 + (a1 - a0) * i / n_q),
                r_in * math.sin(a0 + (a1 - a0) * i / n_q),
            )
            for i in range(n_q + 1)
        ]
        sc.face(pts, q_col, layer=2)
    return sc


# --- other ------------------------------------------------------------------
class Raw:
    def __init__(self, body):
        self.body = body

    def natural_scale(self):
        return None

    def svg(self, scale=None):
        return (
            '<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24">'
            + self.body
            + "</svg>"
        )


def icon_center_of_gravity():
    def grad(gid, base):
        hi = "#{:02x}{:02x}{:02x}".format(*tuple(min(255, round(c * 1.0)) for c in base))
        mid = "#{:02x}{:02x}{:02x}".format(*tuple(round(c * 0.72) for c in base))
        lo = "#{:02x}{:02x}{:02x}".format(*tuple(round(c * 0.36) for c in base))
        return (
            f'<radialGradient id="{gid}" cx="8.5" cy="7.5" r="15" gradientUnits="userSpaceOnUse">'
            f'<stop offset="0" stop-color="{hi}"/><stop offset="0.55" stop-color="{mid}"/><stop offset="1" stop-color="{lo}"/></radialGradient>'
        )

    return Raw(
        "<defs>" + grad("n", COLORS["m"]) + grad("a", COLORS["a"]) + "</defs>"
        f'<circle cx="12" cy="12" r="10.4" fill="{OUTLINE}"/><circle cx="12" cy="12" r="9.8" fill="url(#n)"/>'
        '<path d="M12 12 V2.2 A9.8 9.8 0 0 1 21.8 12 Z" fill="url(#a)"/>'
        '<path d="M12 12 V21.8 A9.8 9.8 0 0 1 2.2 12 Z" fill="url(#a)"/>'
    )


def icon_manufacturing():
    """A print bed, a part printed in layers and the nozzle above it."""
    sc = Scene()
    sc.box(-0.85, -0.85, -0.16, 0.85, 0.85, 0.0)
    for i in range(4):
        z0 = i * 0.22
        sc.box(-0.48, -0.48, z0 + 0.05, 0.48, 0.48, z0 + 0.22, "a")
    sc.box(-0.26, -0.26, 1.45, 0.26, 0.26, 1.95)
    rings = [ring((0, 0, 1.45 - 0.38 * t), "z", 0.2 * (1 - t) + 0.04, 16) for t in (0, 1)]
    sc.loft(rings, "n")
    return sc


def icon_manufacturing_control_surface_hinge():
    """The hinge tube, thinner than the spar, with an arrow turning around it."""
    sc = Scene((("z", -20),), body="c")
    tube(sc, 0.17, 0.1, 3.0, "c")
    y = 1.2
    pts = [
        (0.62 * math.cos(math.radians(a)), y, 0.62 * math.sin(math.radians(a)))
        for a in (200 - 230 * i / 24 for i in range(25))
    ]
    tube_path(sc, pts[:-3], 0.09, "a", n=12, layer=1)
    cone(sc, pts[-4], sub(pts[-1], pts[-4]), 0.24, 0.42, "a", layer=1)
    return sc


# --- analyses -------------------------------------------------------------
def _basis(t):
    t = norm(t)
    up = (0, 0, 1) if abs(t[2]) < 0.9 else (1, 0, 0)
    u = norm(cross(t, up))
    v = cross(t, u)
    return u, v


def tube_path(sc, pts, r, color, n=12, layer=0):
    """A round tube swept along a polyline; the cross-section is carried along, so it never twists."""
    rings = []
    prev_u = None
    for i, p in enumerate(pts):
        a = pts[max(i - 1, 0)]
        b = pts[min(i + 1, len(pts) - 1)]
        t = norm(sub(b, a))
        if prev_u is None:
            u, v = _basis(t)
        else:
            dot = sum(prev_u[k] * t[k] for k in range(3))
            u = norm(tuple(prev_u[k] - dot * t[k] for k in range(3)))
            v = cross(t, u)
        prev_u = u
        rings.append(
            [
                tuple(
                    p[k]
                    + r
                    * (math.cos(2 * math.pi * j / n) * u[k] + math.sin(2 * math.pi * j / n) * v[k])
                    for k in range(3)
                )
                for j in range(n)
            ]
        )
    sc.loft(rings, color, layer=layer)


def cone(sc, base, direction, r, length, color, n=16, layer=0):
    d = norm(direction)
    u, v = _basis(d)
    tip = tuple(base[k] + d[k] * length for k in range(3))
    ring_b = [
        tuple(
            base[k]
            + r * (math.cos(2 * math.pi * j / n) * u[k] + math.sin(2 * math.pi * j / n) * v[k])
            for k in range(3)
        )
        for j in range(n)
    ]
    ring_t = [
        tuple(
            tip[k]
            + 0.002 * (math.cos(2 * math.pi * j / n) * u[k] + math.sin(2 * math.pi * j / n) * v[k])
            for k in range(3)
        )
        for j in range(n)
    ]
    sc.loft([ring_b, ring_t], color, layer=layer)


def straight_arrow(sc, start, end, r=0.07, color="a", layer=1):
    head = 0.34
    d = norm(sub(end, start))
    shaft_end = tuple(end[k] - d[k] * head for k in range(3))
    tube_path(sc, [start, shaft_end], r, color, layer=layer)
    cone(sc, shaft_end, d, r * 2.6, head, color, layer=layer)


def pin(sc, tip, height=0.9, r=0.26, color="a", layer=2):
    """A map pin: a ball on a cone pointing at ``tip``."""
    cz = tip[2] + height
    cone(
        sc,
        (tip[0], tip[1], cz - r * 0.4),
        (0, 0, -1),
        r * 0.75,
        height - r * 0.4,
        color,
        layer=layer,
    )
    nl, nm = 10, 20
    rings = []
    for i in range(1, nl):
        th = math.pi * i / nl
        rings.append(
            [
                (
                    tip[0] + r * math.sin(th) * math.cos(2 * math.pi * j / nm),
                    tip[1] + r * math.sin(th) * math.sin(2 * math.pi * j / nm),
                    cz - r * math.cos(th),
                )
                for j in range(nm)
            ]
        )
    sc.loft(rings, color, layer=layer)


SECTION_VIEW = (("z", -45),)  # the profile faces the viewer, chord horizontal
SECTION_CHORD, SECTION_SPAN = 1.6, 1.1


def section_station(_s):
    return (0.0, SECTION_CHORD)


def wing_section(sc, c0=0.0, c1=1.0, color="n"):
    global TH
    keep, TH = TH, 0.28
    wing_piece(sc, 0, SECTION_SPAN, c0, c1, color=color, station=section_station)
    TH = keep


def _aero(glyph):
    sc = Scene(SECTION_VIEW, body="w", badge=glyph)
    wing_section(sc)
    return sc


def icon_aero_alpha_sweep():
    return _aero("α")


def icon_aero_beta_sweep():
    return _aero("β")


def icon_aero_control_deflection():
    sc = Scene(SECTION_VIEW, body="w", badge="δ")
    wing_section(sc, 0.0, 0.7)
    hinge = 0.72 * SECTION_CHORD
    a = math.radians(26)
    rings = []
    for yy in (0, SECTION_SPAN):
        ring_pts = []
        for c, t in airfoil(0.72, 1.0):
            x, z = c * SECTION_CHORD - hinge, t * SECTION_CHORD
            ring_pts.append(
                (hinge + x * math.cos(a) + z * math.sin(a), yy, -x * math.sin(a) + z * math.cos(a))
            )
        rings.append(ring_pts)
    sc.loft(rings, "n")
    return sc


def icon_aero_operating_point():
    return _aero("point")


PROP_VIEW = (("z", 45),)


def _propulsion(glyph):
    sc = Scene(PROP_VIEW, badge=glyph)
    propeller(sc, length=1.4)
    return sc


def icon_propulsion_throttle_sweep():
    return _propulsion("%")


def icon_propulsion_airspeed_sweep():
    return _propulsion("V")


def icon_propulsion_operating_point():
    return _propulsion("point")


def icon_flight_performance():
    """The aircraft in flight: wingtip and tail motion streaks trail behind it."""
    sc = icon_vehicle()
    sc.fit = 22.4
    x_tip = 0.45 * FUS_L + 0.12
    for sy in (-2.25, 2.25):
        tube_path(sc, [(x_tip - 1.55, sy, 0.13), (x_tip, sy, 0.13)], 0.085, "a", layer=1, n=12)
    tube_path(sc, [(-1.05, 0.0, 0.05), (-0.08, 0.0, 0.05)], 0.075, "a", layer=1, n=12)
    return sc


# --- parameters -----------------------------------------------------------
GLYPH_D = (-1 / math.sqrt(2), 1 / math.sqrt(2), 0.0)  # screen-horizontal, left to right
GLYPH_N = (1 / math.sqrt(2), 1 / math.sqrt(2), 0.0)  # toward the viewer


def glyph_point(u, v, w):
    return tuple(GLYPH_D[k] * u + GLYPH_N[k] * w + (v if k == 2 else 0.0) for k in range(3))


def glyph_prism(sc, outline, color, depth=0.32):
    """Extrude a 2D outline (u right, v up) toward the viewer."""
    back = [glyph_point(u, v, -depth / 2) for u, v in outline]
    front = [glyph_point(u, v, depth / 2) for u, v in outline]
    n = len(outline)
    area = sum(
        outline[i][0] * outline[(i + 1) % n][1] - outline[(i + 1) % n][0] * outline[i][1]
        for i in range(n)
    )
    if area < 0:
        back, front = back[::-1], front[::-1]
    for j in range(n):
        k = (j + 1) % n
        sc.face([back[j], back[k], front[k], front[j]], color, two_sided=True)
    sc.face(front, color, layer=1, two_sided=True)


def bar(u0, v0, u1, v1, width):
    du, dv = u1 - u0, v1 - v0
    length = math.hypot(du, dv)
    pu, pv = -dv / length * width / 2, du / length * width / 2
    return [(u0 + pu, v0 + pv), (u1 + pu, v1 + pv), (u1 - pu, v1 - pv), (u0 - pu, v0 - pv)]


def arc_pts(cu, cv, r, a0, a1, n=10):
    return [
        (
            cu + r * math.cos(math.radians(a0 + (a1 - a0) * i / n)),
            cv + r * math.sin(math.radians(a0 + (a1 - a0) * i / n)),
        )
        for i in range(n + 1)
    ]


GLYPH_FIT = 16.5


# Parameters group palette: Instrument Amber + machined steel (technical CAD style)
_PARAM_OUTLINE = "#121519"
_PARAM_AMBER_TOP = "#fcd34d"
_PARAM_AMBER_MAIN = "#f59e0b"
_PARAM_STEEL_TOP = "#e2e8f0"
_PARAM_STEEL_MAIN = "#b8c4d4"


def icon_constant():
    """Instrument Amber pi symbol."""
    pi = "M 3.3 4.9 H 20.7 V 8.0 H 17.0 V 19.1 H 14.0 V 8.0 H 10.2 V 19.1 H 7.2 V 8.0 H 3.3 Z"
    return Raw(
        f'<path d="{pi}" fill="{_PARAM_AMBER_MAIN}" stroke="{_PARAM_OUTLINE}" stroke-width="1.05" stroke-linejoin="miter"/>'
        f'<path d="M 3.9 5.6 H 20.1" stroke="{_PARAM_AMBER_TOP}" stroke-width="0.9"/>'
    )


def icon_formula():
    """Technical axes with Instrument Amber parametric curve and fx glyph."""
    return Raw(
        f'<path d="M 4.4 20.0 V 3.2 M 3.0 18.6 H 21.0" stroke="{_PARAM_OUTLINE}" stroke-width="3.0" stroke-linecap="square"/>'
        f'<path d="M 4.4 20.0 V 3.2 M 3.0 18.6 H 21.0" stroke="{_PARAM_STEEL_MAIN}" stroke-width="1.4" stroke-linecap="square"/>'
        f'<path d="M 6.0 16.8 C 8.4 16.4 10.2 12.8 12.6 10.2 C 14.8 7.8 17.2 6.0 20.2 5.4" fill="none" stroke="{_PARAM_OUTLINE}" stroke-width="4.2" stroke-linecap="round"/>'
        f'<path d="M 6.0 16.8 C 8.4 16.4 10.2 12.8 12.6 10.2 C 14.8 7.8 17.2 6.0 20.2 5.4" fill="none" stroke="{_PARAM_AMBER_MAIN}" stroke-width="2.2" stroke-linecap="round"/>'
        f'<text x="6.4" y="9.8" fill="{_PARAM_OUTLINE}" stroke="{_PARAM_OUTLINE}" stroke-width="2.2" stroke-linejoin="round" font-family="DejaVu Serif, Georgia, serif" font-style="italic" font-weight="bold" font-size="9.2">fx</text>'
        f'<text x="6.4" y="9.8" fill="{_PARAM_STEEL_TOP}" font-family="DejaVu Serif, Georgia, serif" font-style="italic" font-weight="bold" font-size="9.2">fx</text>'
    )


def icon_constraint():
    """Machined steel boundary walls clamping an Instrument Amber <= limit."""
    return Raw(
        f'<path d="M 2.8 3.6 H 6.0 V 20.4 H 2.8 Z" fill="{_PARAM_STEEL_MAIN}" stroke="{_PARAM_OUTLINE}" stroke-width="1.05"/>'
        f'<path d="M 3.4 4.4 V 19.6" stroke="{_PARAM_STEEL_TOP}" stroke-width="0.7"/>'
        f'<path d="M 18.0 3.6 H 21.2 V 20.4 H 18.0 Z" fill="{_PARAM_STEEL_MAIN}" stroke="{_PARAM_OUTLINE}" stroke-width="1.05"/>'
        f'<path d="M 18.6 4.4 V 19.6" stroke="{_PARAM_STEEL_TOP}" stroke-width="0.7"/>'
        f'<path d="M 15.6 7.4 L 8.6 10.8 L 15.6 14.0 M 8.6 16.8 H 15.8" fill="none" stroke="{_PARAM_OUTLINE}" stroke-width="3.2" stroke-linecap="square" stroke-linejoin="miter"/>'
        f'<path d="M 15.6 7.4 L 8.6 10.8 L 15.6 14.0 M 8.6 16.8 H 15.8" fill="none" stroke="{_PARAM_AMBER_MAIN}" stroke-width="1.9" stroke-linecap="square" stroke-linejoin="miter"/>'
    )


def icon_run_analysis():
    """A gear with a play triangle in front of it."""
    sc = Scene(fit=22.0)
    teeth, n_per = 9, 8
    angles = [2 * math.pi * i / (teeth * n_per) for i in range(teeth * n_per)]

    def tooth_r(a):
        f = (a * teeth / (2 * math.pi)) % 1.0
        if f < 0.18 or f > 0.82:
            return 1.0
        if 0.32 < f < 0.68:
            return 0.78
        return 1.0 - 0.22 * ((f - 0.18) / 0.14 if f < 0.5 else (0.82 - f) / 0.14)

    d = 0.3
    gu, gv = -0.25, 0.22
    outer = [(gu + tooth_r(a) * math.cos(a), gv + tooth_r(a) * math.sin(a)) for a in angles]
    hole = [(gu + 0.32 * math.cos(a), gv + 0.32 * math.sin(a)) for a in angles]
    o0 = [glyph_point(u, v, -d / 2) for u, v in outer]
    o1 = [glyph_point(u, v, d / 2) for u, v in outer]
    i0 = [glyph_point(u, v, -d / 2) for u, v in hole]
    i1 = [glyph_point(u, v, d / 2) for u, v in hole]
    n = len(outer)
    for j in range(n):
        k = (j + 1) % n
        sc.face([o0[j], o0[k], o1[k], o1[j]], "f", two_sided=True)
        sc.face([i0[j], i0[k], i1[k], i1[j]], "f", two_sided=True)
    for j in range(n):
        k = (j + 1) % n
        sc.face([o1[j], o1[k], i1[k], i1[j]], "f", layer=1, two_sided=True)
    # play triangle, in front and to the lower right
    tri = [(-0.05, -1.05), (1.15, -0.3), (-0.05, 0.45)]
    back = [glyph_point(u, v, d / 2 + 0.05) for u, v in tri]
    front = [glyph_point(u, v, d / 2 + 0.4) for u, v in tri]
    for j in range(3):
        k = (j + 1) % 3
        sc.face([back[j], back[k], front[k], front[j]], "e", layer=2, two_sided=True)
    sc.face(front, "e", layer=3, two_sided=True)
    return sc


def icon_outputs():
    """A written sheet with an arrow carrying it out: the files a run made."""
    sc = Scene(fit=22.0)
    sheet = [(-1.0, -1.25), (0.55, -1.25), (0.55, 0.75), (0.05, 1.25), (-1.0, 1.25)]
    glyph_slab(sc, sheet, -0.12, 0.12, "x")
    glyph_slab(sc, [(0.05, 1.25), (0.05, 0.75), (0.55, 0.75)], 0.12, 0.16, "m", 1, 2)
    for v, u1 in ((0.75, -0.2), (0.35, 0.25), (-0.05, 0.25)):
        glyph_slab(sc, bar(-0.7, v, u1, v, 0.16), 0.12, 0.15, "c", 1, 2)
    arrow = [
        (-0.3, -0.66),
        (0.6, -0.66),
        (0.6, -1.0),
        (1.35, -0.45),
        (0.6, 0.1),
        (0.6, -0.24),
        (-0.3, -0.24),
    ]
    glyph_slab(sc, arrow, 0.3, 0.62, "o", 2, 3)
    return sc


def icon_scripts():
    """A sheet with the angle brackets of code in front of it, in Python's colors."""
    sc = Scene(fit=22.0)
    sheet = [(-0.85, -1.25), (0.85, -1.25), (0.85, 0.7), (0.3, 1.25), (-0.85, 1.25)]
    glyph_slab(sc, sheet, -0.12, 0.12, "x")
    glyph_slab(sc, [(0.3, 1.25), (0.3, 0.7), (0.85, 0.7)], 0.12, 0.16, "m", 1, 2)
    for side, color in ((-1, "f"), (1, "w")):
        bracket = [
            (0.2, 0.42),
            (0.66, 0.42),
            (1.2, -0.3),
            (0.66, -1.02),
            (0.2, -1.02),
            (0.74, -0.3),
        ]
        glyph_slab(sc, [(side * u, v) for u, v in bracket], 0.3, 0.6, color, 2, 3)
    return sc


def icon_script_new():
    sc = icon_scripts()
    sc.badge = "+"
    return sc


def icon_script_run():
    """The script with the play triangle of the other runs in front of it."""
    sc = icon_scripts()
    glyph_slab(sc, [(0.0, -1.2), (1.2, -0.45), (0.0, 0.3)], 0.65, 0.95, "e", 4, 5)
    return sc


def icon_script_save():
    """The script with a disk in front of it."""
    sc = icon_scripts()
    disk = [(-0.05, -1.2), (1.2, -1.2), (1.2, -0.15), (0.95, 0.1), (-0.05, 0.1)]
    glyph_slab(sc, disk, 0.65, 0.9, "b50", 4, 5)
    glyph_slab(sc, rect(0.2, -1.2, 0.95, -0.6), 0.9, 0.94, "x", 6, 7)
    glyph_slab(sc, rect(0.25, -0.25, 0.75, 0.1), 0.9, 0.94, "m", 6, 7)
    return sc


def icon_manufacturing_add_feature():
    sc = icon_manufacturing()
    sc.badge = "+"
    return sc


def icon_manufacturing_generate():
    """Printed layers with a play triangle in front: generate the parts."""
    sc = Scene(fit=22.0)
    for i in range(4):
        z0 = i * 0.32
        sc.box(-0.75 - 0.02 * i, -0.75, z0 + 0.1, 0.75, 0.75 + 0.02 * i, z0 + 0.32, "a")
    d = 0.3
    tri = [(-0.35, -1.35), (1.35, -0.3), (-0.35, 0.75)]
    shift = (0.6, 0.6, 0.05)

    def gp(u, v, w):
        p = glyph_point(u, v, w)
        return (p[0] + shift[0], p[1] + shift[1], p[2] + shift[2])

    back = [gp(u, v, 0.4) for u, v in tri]
    front = [gp(u, v, 0.4 + d) for u, v in tri]
    for j in range(3):
        k = (j + 1) % 3
        sc.face([back[j], back[k], front[k], front[j]], "e", layer=2, two_sided=True)
    sc.face(front, "e", layer=3, two_sided=True)
    return sc


# --- file and edit commands --------------------------------------------------
FILE_TURN = (("z", -24),)


def glyph_slab(sc, outline, w0, w1, color, layer=0, front_layer=1, place=glyph_point):
    """A flat slab: ``outline`` in the glyph plane, from depth w0 to w1."""
    back = [place(u, v, w0) for u, v in outline]
    front = [place(u, v, w1) for u, v in outline]
    n = len(outline)
    for j in range(n):
        k = (j + 1) % n
        sc.face([back[j], back[k], front[k], front[j]], color, layer=layer, two_sided=True)
    sc.face(front, color, layer=front_layer, two_sided=True)
    return front


# --- settings -------------------------------------------------------------


def icon_settings_general():
    """Three slider tracks with their knobs at different heights."""
    sc = Scene(FILE_TURN, fit=21.0)
    glyph_slab(sc, [(-1.0, -1.0), (1.0, -1.0), (1.0, 1.0), (-1.0, 1.0)], -0.12, 0.0, "m")
    for u, knob, color in ((-0.55, 0.35, "a"), (0.0, -0.4, "f"), (0.55, 0.15, "e")):
        glyph_slab(
            sc,
            [(u - 0.06, -0.78), (u + 0.06, -0.78), (u + 0.06, 0.78), (u - 0.06, 0.78)],
            0.0,
            0.04,
            "k",
            layer=1,
            front_layer=2,
        )
        glyph_slab(
            sc,
            [
                (u - 0.2, knob - 0.14),
                (u + 0.2, knob - 0.14),
                (u + 0.2, knob + 0.14),
                (u - 0.2, knob + 0.14),
            ],
            0.04,
            0.2,
            color,
            layer=3,
            front_layer=4,
        )
    return sc


def icon_settings_appearance():
    """A painter's palette with four paints."""
    sc = Scene(FILE_TURN, fit=21.0)
    outline = []
    for i in range(48):
        a = 2 * math.pi * i / 48
        r = 1.0 + 0.08 * math.cos(3 * a)
        outline.append((r * math.cos(a), 0.82 * r * math.sin(a)))
    glyph_slab(sc, outline, -0.08, 0.08, "s")
    hole = [
        (0.42 + 0.17 * math.cos(2 * math.pi * i / 20), -0.4 + 0.15 * math.sin(2 * math.pi * i / 20))
        for i in range(20)
    ]
    glyph_slab(sc, hole, 0.08, 0.1, "k", layer=2, front_layer=3)
    for (u, v), color in (
        ((-0.5, 0.32), "a"),
        ((0.0, 0.5), "w"),
        ((0.5, 0.3), "f"),
        ((-0.45, -0.3), "e"),
    ):
        blob = [
            (u + 0.2 * math.cos(2 * math.pi * i / 20), v + 0.18 * math.sin(2 * math.pi * i / 20))
            for i in range(20)
        ]
        glyph_slab(sc, blob, 0.08, 0.16, color, layer=2, front_layer=3)
    return sc


def icon_settings_units():
    """A ruler with its tick marks."""
    sc = Scene((("z", -24), ("x", 0)), fit=22.0)

    def place(u, v, w):
        a = math.radians(35)
        uu, vv = u * math.cos(a) - v * math.sin(a), u * math.sin(a) + v * math.cos(a)
        return glyph_point(uu, vv, w)

    glyph_slab(
        sc, [(-1.3, -0.32), (1.3, -0.32), (1.3, 0.32), (-1.3, 0.32)], -0.08, 0.08, "w", place=place
    )
    for i in range(11):
        u = -1.1 + 0.22 * i
        tick = 0.3 if i % 5 == 0 else 0.16
        glyph_slab(
            sc,
            [
                (u - 0.025, 0.32 - tick),
                (u + 0.025, 0.32 - tick),
                (u + 0.025, 0.32),
                (u - 0.025, 0.32),
            ],
            0.08,
            0.1,
            "k",
            layer=2,
            front_layer=3,
            place=place,
        )
    return sc


def icon_settings_startup():
    """A clock: when the application starts."""
    sc = Scene(FILE_TURN, fit=21.0)
    rim = [(math.cos(2 * math.pi * i / 40), math.sin(2 * math.pi * i / 40)) for i in range(40)]
    glyph_slab(sc, rim, -0.18, 0.0, "f")
    face = [
        (0.82 * math.cos(2 * math.pi * i / 40), 0.82 * math.sin(2 * math.pi * i / 40))
        for i in range(40)
    ]
    glyph_slab(sc, face, 0.0, 0.03, "x", layer=2, front_layer=3)
    glyph_slab(sc, bar(0.0, 0.0, 0.0, 0.58, 0.12), 0.03, 0.08, "k", layer=4, front_layer=5)
    glyph_slab(sc, bar(0.0, 0.0, 0.42, -0.18, 0.12), 0.03, 0.08, "a", layer=4, front_layer=5)
    return sc


# --- tools and status bar ---------------------------------------------------
def disc_pts(cu, cv, r, n=40, ry=None):
    ry = ry or r
    return [
        (cu + r * math.cos(2 * math.pi * i / n), cv + ry * math.sin(2 * math.pi * i / n))
        for i in range(n)
    ]


def rect(u0, v0, u1, v1):
    return [(u0, v0), (u1, v0), (u1, v1), (u0, v1)]


def icon_aero_airfoil_analysis():
    sc = Scene(SECTION_VIEW, body="w", badge="Cl")
    wing_section(sc)
    return sc


def icon_propulsion_component_database():
    """Stacked database disks."""
    sc = Scene(fit=21.0)
    for i in range(3):
        z0 = i * 0.55
        cylinder(sc, (0, 0, z0), "z", 1.0, 0.42, "l", n=36)
    return sc


def icon_debug_panel():
    """A beetle: red shell, dark head and legs."""
    sc = Scene((("z", -45),), fit=21.5)
    rings = []
    for i in range(1, 12):
        th = math.pi / 2 * i / 11
        rings.append(
            [
                (
                    0.75 * math.cos(2 * math.pi * j / 28) * math.sin(th) * 1.0,
                    1.0 * math.sin(2 * math.pi * j / 28) * math.sin(th),
                    0.6 * math.cos(th),
                )
                for j in range(28)
            ]
        )
    sc.loft(rings[::-1], "a", caps=(False, True), layer=1)
    cylinder(sc, (0, 1.0, 0.18), "y", 0.32, 0.35, "k", n=18, layer=1)
    for y in (-0.5, 0.0, 0.5):
        for side in (1, -1):
            tube_path(
                sc,
                [(side * 0.6, y, 0.1), (side * 1.05, y + 0.15, 0.2), (side * 1.25, y + 0.05, -0.2)],
                0.06,
                "k",
                n=8,
            )
    return sc


def icon_cancel():
    """A red disc with a white cross."""
    sc = Scene(FILE_TURN, fit=21.0)
    glyph_slab(sc, disc_pts(0, 0, 1.0), -0.15, 0.0, "a")
    glyph_slab(sc, bar(-0.45, -0.45, 0.45, 0.45, 0.24), 0.0, 0.05, "x", layer=2, front_layer=3)
    glyph_slab(sc, bar(-0.45, 0.45, 0.45, -0.45, 0.24), 0.0, 0.05, "x", layer=2, front_layer=3)
    return sc


def icon_view_layers():
    """Three stacked sheets: the viewport layers."""
    sc = Scene(fit=22.0)
    for i, color in enumerate(("f", "w", "a")):
        z0 = i * 0.42
        sc.box(-1.0, -1.0, z0, 1.0, 1.0, z0 + 0.16, color)
    return sc


def icon_manufacturing_inspect():
    sc = icon_manufacturing()
    sc.badge = "magnifier"
    return sc


def icon_manufacturing_printer():
    """A 3D printer: frame, gantry with the print head, bed and a printed part."""
    sc = Scene(fit=22.0)
    w, h, p = 1.0, 2.0, 0.12
    for x in (-w, w - p):
        for y in (-w, w - p):
            sc.box(x, y, 0.0, x + p, y + p, h, "k")
    sc.box(-w, -w, h - p, w, -w + p, h, "k")
    sc.box(-w, w - p, h - p, w, w, h, "k")
    sc.box(-w, -w, 0.0, w, w, 0.14, "k")
    sc.box(-w + p, -0.08, 1.3, w - p, 0.08, 1.42, "m", layer=1)
    sc.box(-0.22, -0.22, 1.12, 0.22, 0.22, 1.5, "o", layer=2)
    rings = [ring((0, 0, 1.12 - 0.22 * t), "z", 0.12 * (1 - t) + 0.02, 12) for t in (0, 1)]
    sc.loft(rings, "m", layer=2)
    sc.box(-0.75, -0.75, 0.14, 0.75, 0.75, 0.26, "m", layer=1)
    sc.box(-0.3, -0.3, 0.26, 0.3, 0.3, 0.62, "a", layer=1)
    return sc


# --- 3D view ------------------------------------------------------------------
CUBE = (-1.0, -1.0, -1.0, 1.0, 1.0, 1.0)


def cube_edges(sc, color, r=0.07, layer=2):
    x0, y0, z0, x1, y1, z1 = CUBE
    corners = [(x, y, z) for x in (x0, x1) for y in (y0, y1) for z in (z0, z1)]
    for i, a in enumerate(corners):
        for b in corners[i + 1 :]:
            if sum(1 for k in range(3) if a[k] != b[k]) == 1:
                tube_path(sc, [a, b], r, color, n=10, layer=layer)


def highlight(sc, face, color="a", layer=1):
    """A colored face laid just over one face of the cube."""
    e = 1.003
    quads = {
        "top": [(-1, -1, e), (1, -1, e), (1, 1, e), (-1, 1, e)],
        "bottom": [(-1, -1, -e), (-1, 1, -e), (1, 1, -e), (1, -1, -e)],
        "front": [(e, -1, -1), (e, 1, -1), (e, 1, 1), (e, -1, 1)],
        "side": [(-1, e, -1), (-1, e, 1), (1, e, 1), (1, e, -1)],
    }
    sc.face(quads[face], color, layer=layer, two_sided=True)


def icon_view_solid():
    sc = Scene(fit=20.0, body="m")
    sc.box(*CUBE, "m")
    return sc


def icon_view_wireframe():
    sc = Scene(fit=20.0, body="m")
    cube_edges(sc, "m", r=0.09)
    return sc


def icon_view_transparent():
    sc = Scene(fit=20.0, body="m")
    sc.box(*CUBE, "g")
    cube_edges(sc, "m")
    return sc


def _camera(face):
    """A gray wire cube with the face the camera looks at filled blue."""
    sc = Scene(fit=20.0, body="m")
    cube_edges(sc, "m", r=0.09)
    highlight(sc, face, color="f", layer=1 if face == "bottom" else 3)
    return sc


def icon_camera_top():
    return _camera("top")


def icon_camera_bottom():
    return _camera("bottom")


def icon_camera_front():
    return _camera("front")


def icon_camera_side():
    return _camera("side")


def icon_camera_iso():
    sc = Scene(fit=20.0, body="m")
    sc.box(*CUBE, "m")
    return sc


def icon_view_fit():
    """A gray cube inside four blue corner brackets."""
    brackets = "".join(
        f'<path d="M{x} {y + dy * 5} L{x} {y} L{x + dx * 5} {y}" fill="none" stroke="{{c}}" '
        f'stroke-width="{{w}}" stroke-linecap="round" stroke-linejoin="round"/>'
        for x, y, dx, dy in ((2, 2, 1, 1), (22, 2, -1, 1), (2, 22, 1, -1), (22, 22, -1, -1))
    )
    blue = "#{:02x}{:02x}{:02x}".format(*COLORS["f"])
    overlay = brackets.format(c=OUTLINE, w=3.4) + brackets.format(c=blue, w=1.8)
    sc = Scene(fit=13.0, body="m", overlay=overlay)
    sc.box(*CUBE, "m")
    return sc


def icon_viewer_3d():
    """The three axes: x red, y green, z blue."""
    sc = Scene(fit=21.0)
    for end, color in (((1.9, 0, 0), "a"), ((0, 1.9, 0), "e"), ((0, 0, 1.9), "f")):
        straight_arrow(sc, (0.0, 0.0, 0.0), end, r=0.12, color=color)
    return sc


ICONS = {k[5:]: v for k, v in globals().items() if k.startswith("icon_")}
# Icons that show the same object share one scale, so the object keeps its size.
FAMILIES = (
    ("aero_alpha_sweep", "aero_beta_sweep", "aero_control_deflection", "aero_operating_point"),
    ("propulsion_throttle_sweep", "propulsion_airspeed_sweep", "propulsion_operating_point"),
)
STUDIO = Path(__file__).resolve().parents[5]
# Icon folders by name prefix; every other icon belongs to the core.
PLUGIN_FOLDERS = (
    ("geometry_", "src/plugins/geometry/assets/icons"),
    ("propulsion_", "src/plugins/electrical_propulsion/assets/icons"),
    ("aero_", "src/plugins/aerodynamics/assets/icons"),
    ("flight_performance", "src/plugins/flight_performance/assets/icons"),
    ("debug_", "devtools/debug-plugin/src/setuav_debug/assets/icons"),
)
CORE_FOLDER = "src/setuav_studio/assets/icons"


def destination(name):
    """The SVG file of icon ``name``, or None for an icon that belongs to no Studio
    folder; those are written only with ``--out``."""
    if name.startswith("manufacturing"):
        return None
    folder = next((path for prefix, path in PLUGIN_FOLDERS if name.startswith(prefix)), CORE_FOLDER)
    return STUDIO / folder / f"{name}.svg"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("names", nargs="*", help="icons to write (default: all)")
    parser.add_argument("--out", type=Path, help="write every icon into this folder instead")
    args = parser.parse_args()
    unknown = sorted(set(args.names) - set(ICONS))
    if unknown:
        parser.error(f"unknown icons: {', '.join(unknown)}")
    scenes = {name: fn() for name, fn in ICONS.items()}
    scales = {}
    for family in FAMILIES:
        shared = min(scenes[name].natural_scale() for name in family)
        scales.update(dict.fromkeys(family, shared))
    skipped = []
    for name in args.names or sorted(scenes):
        path = args.out / f"{name}.svg" if args.out else destination(name)
        if path is None:
            skipped.append(name)
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(scenes[name].svg(scales.get(name)))
        print(path)
    if skipped:
        print("not written (pass --out):", ", ".join(skipped))


if __name__ == "__main__":
    main()
