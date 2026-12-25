"""Small local vector stickers and speech-bubble skin for Rocky's GTK/X11 UI."""
from __future__ import annotations

import ctypes as C
import ctypes.util
import math
import sys

import cairo
import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GLib, Gtk

FX_W, FX_H = 148, 106
FX_MS = 33
FX_DURATION = 1.32
POP_TIME = 0.22
STICKER_WHITE = (0.975, 0.98, 0.955)
INK_DARK = (0.09, 0.11, 0.15)
EFFECT_FOR = {
    "percy": "water",
    "thalia": "lightning",
    "harry": "wand",
    "hermione": "sparkle",
    "ron": "ember_wand",
    "annabeth": "compass",
    "grover": "leaf",
    "athena": "owl",
}


class XRect(C.Structure):
    _fields_ = [("x", C.c_short), ("y", C.c_short),
                ("width", C.c_ushort), ("height", C.c_ushort)]


class NativeShapes:
    """Independent X11 bounding/input masks; no compositor is required."""
    def __init__(self):
        self.display = None

    def ensure(self, win):
        if self.display:
            return
        gi.require_version("GdkX11", "3.0")
        from gi.repository import GdkX11
        self.gdk_x11 = GdkX11
        self.x11 = C.CDLL(ctypes.util.find_library("X11") or "libX11.so.6")
        self.ext = C.CDLL(ctypes.util.find_library("Xext") or "libXext.so.6")
        self.x11.XOpenDisplay.argtypes = [C.c_char_p]
        self.x11.XOpenDisplay.restype = C.c_void_p
        self.x11.XSync.argtypes = [C.c_void_p, C.c_int]
        self.x11.XCloseDisplay.argtypes = [C.c_void_p]
        self.ext.XShapeQueryExtension.argtypes = [C.c_void_p, C.POINTER(C.c_int), C.POINTER(C.c_int)]
        self.ext.XShapeCombineRectangles.argtypes = [
            C.c_void_p, C.c_ulong, C.c_int, C.c_int, C.c_int, C.c_void_p, C.c_int, C.c_int, C.c_int]
        self.ext.XShapeCombineRectangles.restype = None
        self.display = self.x11.XOpenDisplay(None)
        if not self.display:
            raise RuntimeError("Cannot open X display for Rocky effects")
        event, error = C.c_int(), C.c_int()
        if not self.ext.XShapeQueryExtension(self.display, C.byref(event), C.byref(error)):
            self.close()
            raise RuntimeError("XShape is not supported")
        win.ensure_native()
        win.get_display().sync()

    def apply(self, win, surface, click_through):
        self.ensure(win)
        xid = self.gdk_x11.X11Window.get_xid(win)
        rows = alpha_rects(surface)
        if rows:
            runs = (XRect * len(rows))(*(XRect(*rect) for rect in rows))
            self.ext.XShapeCombineRectangles(self.display, xid, 0, 0, 0, runs, len(rows), 0, 0)
            self.ext.XShapeCombineRectangles(
                self.display, xid, 2, 0, 0, None if click_through else runs,
                0 if click_through else len(rows), 0, 0)
        else:
            # Fully faded frame: mask both bounding and input to empty region.
            self.ext.XShapeCombineRectangles(self.display, xid, 0, 0, 0, None, 0, 0, 0)
            self.ext.XShapeCombineRectangles(self.display, xid, 2, 0, 0, None, 0, 0, 0)
        self.x11.XSync(self.display, 0)

    def close(self):
        if self.display:
            self.x11.XCloseDisplay(self.display)
            self.display = None


def alpha_rects(surface, threshold=108):
    """Coalesce vertically identical scanline runs of opaque pixels."""
    surface.flush()
    w, h, stride = surface.get_width(), surface.get_height(), surface.get_stride()
    a = memoryview(surface.get_data())
    alpha = 3 if sys.byteorder == "little" else 0
    result, active = [], {}
    for y in range(h):
        x, this_row = 0, {}
        while x < w:
            if a[y*stride+x*4+alpha] < threshold:
                x += 1
                continue
            left = x
            x += 1
            while x < w and a[y*stride+x*4+alpha] >= threshold:
                x += 1
            run = (left, x-left)
            top, height = active.pop(run, (y, 0))
            this_row[run] = (top, height+1)
        result.extend((left, top, width, height)
                      for (left, width), (top, height) in active.items())
        active = this_row
    result.extend((left, top, width, height)
                  for (left, width), (top, height) in active.items())
    return result


def transparent_window(win):
    win.set_app_paintable(True)
    screen = win.get_screen()
    visual = screen.get_rgba_visual()
    if screen.is_composited() and visual:
        win.set_visual(visual)
    provider = Gtk.CssProvider()
    provider.load_from_data(b"window.rocky-vector { background-color: transparent; border: 0; }")
    context = win.get_style_context()
    context.add_class("rocky-vector")
    context.add_provider(provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 1)


def flatten_surface(w, h, render):
    image = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
    ctx = cairo.Context(image)
    render(ctx)
    return image


def strip(ctx, image):
    ctx.save()
    ctx.set_operator(cairo.OPERATOR_SOURCE)
    ctx.set_source_surface(image, 0, 0)
    ctx.paint()
    ctx.restore()


def ease_out_cubic(t):
    t = max(0., min(1., t))
    return 1. - (1. - t) ** 3


def ease_out_back(t):
    t = max(0., min(1., t))
    c1 = 1.70158
    c3 = c1 + 1
    return 1 + c3 * (t - 1) ** 3 + c1 * (t - 1) ** 2


def outlines(ctx, fill, alpha, border=6, ink=True):
    ctx.set_line_join(cairo.LINE_JOIN_ROUND)
    ctx.set_line_cap(cairo.LINE_CAP_ROUND)
    if ink:
        ctx.set_source_rgba(*INK_DARK, alpha * 0.85)
        ctx.set_line_width(border + 2.2)
        ctx.stroke_preserve()
    ctx.set_source_rgba(*STICKER_WHITE, alpha)
    ctx.set_line_width(border)
    ctx.stroke_preserve()
    ctx.set_source_rgba(*fill, alpha)
    ctx.fill()


def star(ctx, x, y, r, color, alpha, rot=0.0):
    if r <= 0.4 or alpha <= 0.02:
        return
    ctx.save()
    ctx.translate(x, y)
    ctx.rotate(rot)
    ctx.move_to(0, -r)
    for xx, yy in ((r*.28, -r*.29), (r, 0), (r*.27, r*.28),
                   (0, r), (-r*.26, r*.28), (-r, 0), (-r*.27, -r*.28)):
        ctx.line_to(xx, yy)
    ctx.close_path()
    outlines(ctx, color, alpha, 2.2, ink=False)
    ctx.restore()


def wave_sticker(ctx, t, a):
    e = ease_out_cubic(t)
    ctx.save()
    ctx.translate(-20 + 30*e, 59 - 10*math.sin(t*math.pi))
    ctx.rotate(-.14 + .26*e)
    ctx.move_to(12, 20)
    ctx.curve_to(29, 17, 35, -9, 60, -19)
    ctx.curve_to(82, -30, 106, -15, 94, 0)
    ctx.curve_to(90, 4, 82, 7, 79, 0)
    ctx.curve_to(87, 0, 86, -6, 79, -8)
    ctx.curve_to(65, -12, 59, 4, 70, 13)
    ctx.curve_to(83, 24, 96, 15, 110, 16)
    ctx.curve_to(102, 28, 85, 27, 68, 29)
    ctx.curve_to(44, 30, 24, 30, 12, 20)
    ctx.close_path()
    outlines(ctx, (.08, .63, .76), a, 5.5)
    ctx.set_source_rgba(.68, .96, .98, a)
    ctx.set_line_width(2.7)
    ctx.move_to(30, 18)
    ctx.curve_to(44, 11, 43, -3, 61, -11)
    ctx.curve_to(71, -17, 88, -19, 94, -10)
    ctx.stroke()
    ctx.set_source_rgba(1, 1, 1, a * .85)
    ctx.set_line_width(1.6)
    ctx.move_to(46, 22)
    ctx.curve_to(62, 18, 80, 23, 98, 19)
    ctx.stroke()
    ctx.restore()
    for i, (x, y, d) in enumerate(((88, 28, 4.0), (104, 24, 3.4), (114, 38, 2.8), (74, 18, 2.5))):
        px = x + (16 + i*4)*e
        py = y - 14*t + 5*math.sin(t*math.pi*1.3 + i)
        ctx.arc(px, py, d*(0.8 + 0.35*math.sin(t*math.pi)), 0, math.tau)
        outlines(ctx, (.30, .82, .92), a, 2.0, ink=False)


def lightning_sticker(ctx, t, a):
    e = ease_out_cubic(t)
    jitter = math.sin(t * math.pi * 6) * (1.0 - t) * 2.2
    ctx.save()
    ctx.translate(22 + 12*e + jitter, -8 + 10*e)
    points = (
        (66, 14), (37, 53), (56, 53), (29, 87), (62, 70), (67, 83), (83, 55),
        (69, 57), (85, 35), (66, 37), (78, 15),
    )
    ctx.move_to(*points[0])
    for point in points[1:]:
        ctx.line_to(*point)
    ctx.close_path()
    outlines(ctx, (1.0, .81, .24), a, 5.2)
    ctx.set_source_rgba(.35, .72, 1.0, a * 0.72)
    ctx.set_line_width(2.0)
    ctx.move_to(68, 22)
    ctx.line_to(51, 46)
    ctx.line_to(64, 46)
    ctx.line_to(46, 70)
    ctx.stroke()
    ctx.restore()
    for i in range(4):
        phase = (t + i * 0.14) % 1.0
        scale = 0.65 + 0.55 * math.sin(math.pi * min(1., phase))
        star(ctx, 26 + i*25 + 24*e, (52, 18, 66, 34)[i], 3.4 * scale,
             (.98, .74, .22) if i % 2 == 0 else (.55, .86, 1.0), a * .9, rot=t*1.8 + i)


def _draw_wand_arc(ctx, t, a, arc_color, star_color):
    e = ease_out_cubic(t)
    ctx.save()
    ctx.translate(4 + 14*e, 8 - 3*math.sin(t*math.pi))
    ctx.move_to(14, 64)
    ctx.curve_to(30, 30, 77, 18, 106, 35)
    ctx.curve_to(120, 45, 109, 66, 88, 65)
    ctx.curve_to(74, 63, 82, 48, 90, 46)
    ctx.curve_to(94, 44, 100, 51, 96, 54)
    ctx.curve_to(108, 52, 102, 40, 91, 38)
    ctx.curve_to(69, 32, 34, 46, 14, 64)
    ctx.close_path()
    outlines(ctx, arc_color, a, 4.8)
    ctx.restore()
    for i, (bx, by) in enumerate(((30, 30), (54, 58), (82, 22), (108, 62), (120, 30), (66, 32))):
        scale = 0.55 + 0.55 * math.sin(math.pi * min(1., t*1.1 + i*.11))
        star(ctx, bx + 14*e, by + 4*math.sin(t*4 + i), (3.1 + (i % 3)*1.1)*scale,
             star_color, a * (0.72 + 0.28*scale), rot=t*2.4 + i)


def wand_sticker(ctx, t, a):
    _draw_wand_arc(ctx, t, a, (.94, .68, .22), (1.0, .86, .42))


def ember_wand_sticker(ctx, t, a):
    _draw_wand_arc(ctx, t, a, (.94, .44, .22), (1.0, .74, .34))


def sparkle_sticker(ctx, t, a):
    e = ease_out_cubic(t)
    cx, cy = 74, 53
    # Orbiting library stars for Hermione
    for i in range(6):
        ang = i * (math.tau / 6) + e * 1.4
        rad = 14 + 28 * e + (i % 2) * 8
        px = cx + math.cos(ang) * rad
        py = cy + math.sin(ang) * rad * 0.68
        r = (6.8 - i * 0.5) * (0.72 + 0.36 * math.sin(t * math.pi + i))
        col = (.73, .58, .96) if i % 2 == 0 else (.98, .82, .38)
        star(ctx, px, py, r, col, a, rot=t * 2.5 + i)
    star(ctx, cx, cy, 11.5 * (0.8 + 0.25 * math.sin(t * math.pi)), (.84, .74, 1.0), a, rot=-t * 1.5)


def compass_sticker(ctx, t, a):
    e = ease_out_cubic(t)
    cx, cy = 74, 53
    ctx.save()
    ctx.translate(cx, cy)
    ctx.rotate((1. - e) * -0.55)
    # Minimal Athena/Annabeth compass rose
    ctx.arc(0, 0, 26 * (0.7 + 0.3 * e), 0, math.tau)
    ctx.set_source_rgba(*INK_DARK, a * 0.8)
    ctx.set_line_width(7.0)
    ctx.stroke_preserve()
    ctx.set_source_rgba(*STICKER_WHITE, a)
    ctx.set_line_width(4.8)
    ctx.stroke_preserve()
    ctx.set_source_rgba(.25, .64, .70, a)
    ctx.set_line_width(2.2)
    ctx.stroke()
    ctx.restore()
    star(ctx, cx, cy, 24 * (0.65 + 0.35 * e), (.97, .74, .28), a, rot=(1. - e) * 0.4)
    star(ctx, cx - 34, cy - 18 + 6*e, 5.2, (.97, .82, .42), a * 0.9, rot=t * 2)
    star(ctx, cx + 36, cy + 16 - 6*e, 4.6, (.44, .84, .88), a * 0.9, rot=-t * 2)


def leaf_sticker(ctx, t, a):
    e = ease_out_cubic(t)
    leaves = ((42, 34, -0.45, (.40, .74, .42)), (82, 26, 0.35, (.56, .82, .38)), (64, 62, -0.2, (.32, .66, .42)))
    for i, (bx, by, rot, color) in enumerate(leaves):
        ctx.save()
        px = bx + 20 * e + 8 * math.sin(t * math.pi * 1.6 + i)
        py = by + 16 * t - 8 * math.sin(t * math.pi + i * 0.8)
        ctx.translate(px, py)
        ctx.rotate(rot + 0.45 * math.sin(t * math.pi * 1.5 + i))
        ctx.move_to(-14, 0)
        ctx.curve_to(-5, -13, 10, -10, 17, 0)
        ctx.curve_to(10, 10, -5, 13, -14, 0)
        ctx.close_path()
        outlines(ctx, color, a, 3.8)
        ctx.set_source_rgba(.85, .96, .76, a)
        ctx.set_line_width(1.4)
        ctx.move_to(-10, 0)
        ctx.line_to(11, 0)
        ctx.stroke()
        ctx.restore()


def owl_sticker(ctx, t, a):
    e = ease_out_cubic(t)
    cx, cy = 74, 53
    # Calm silver-blue wisdom halo for Athena
    for i, r in enumerate((18, 30)):
        ctx.new_sub_path()
        ctx.arc(cx, cy, r * (0.72 + 0.28 * e), 0, math.tau)
        ctx.set_source_rgba(*INK_DARK, a * (0.55 - i * 0.2))
        ctx.set_line_width(5.2 - i)
        ctx.stroke_preserve()
        ctx.set_source_rgba(*((.62, .80, .98) if i == 0 else (.95, .86, .52)), a * (0.9 - i * 0.25))
        ctx.set_line_width(2.4)
        ctx.stroke()
    star(ctx, cx, cy, 13 * (0.78 + 0.24 * math.sin(t * math.pi)), (.76, .89, 1.0), a, rot=t * 0.6)
    for ang in (0.6, 2.2, 3.8, 5.2):
        px = cx + math.cos(ang + e * 0.4) * 34
        py = cy + math.sin(ang + e * 0.4) * 24
        star(ctx, px, py, 4.2, (.98, .88, .54), a * 0.85, rot=t * 1.4)


PAINTERS = {
    "water": wave_sticker,
    "lightning": lightning_sticker,
    "wand": wand_sticker,
    "ember_wand": ember_wand_sticker,
    "sparkle": sparkle_sticker,
    "compass": compass_sticker,
    "leaf": leaf_sticker,
    "owl": owl_sticker,
}


def effect_frame(effect, t):
    t = max(0., min(1., t))
    fade_in = ease_out_cubic(t / 0.14) if t < 0.14 else 1.0
    fade_out = ease_out_cubic((1. - t) / 0.24) if t > 0.76 else 1.0
    a = min(1., fade_in, fade_out)
    painter = PAINTERS.get(effect, wand_sticker)
    return flatten_surface(FX_W, FX_H, lambda c: painter(c, t, a))


def overlap(a, b):
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    return ax < bx+bw and bx < ax+aw and ay < by+bh and by < ay+ah


def effect_position(anchor, bounds, obstacles):
    x, y = anchor
    bx, by, bw, bh = bounds
    if bw < FX_W or bh < FX_H:
        return None
    near = [(x+19, y-FX_H-4), (x+19, y+124), (x+110, y+1), (x-FX_W-9, y+1)]
    for xx, yy, ww, hh in obstacles:
        near.extend(((x+19, yy-FX_H-6), (x+19, yy+hh+6), (xx-FX_W-6, y+1), (xx+ww+6, y+1)))
    for xx, yy in near:
        xx = max(bx, min(xx, bx+bw-FX_W))
        yy = max(by, min(yy, by+bh-FX_H))
        rect = (xx, yy, FX_W, FX_H)
        if not any(overlap(rect, other) for other in obstacles):
            return xx, yy
    return None


class StickerEffect:
    """One optional, noninteractive visual beside (never inside) the speech UI."""
    def __init__(self, anchor_window, effect, avoid=(), guard=lambda: True):
        self.anchor, self.effect, self.avoid, self.guard = anchor_window, effect, avoid, guard
        self.win = Gtk.Window(type=Gtk.WindowType.POPUP)
        self.win.set_type_hint(Gdk.WindowTypeHint.NOTIFICATION)
        self.win.set_keep_above(True)
        self.win.set_accept_focus(False)
        self.win.set_focus_on_map(False)
        self.win.set_decorated(False)
        self.win.set_resizable(False)
        self.win.set_skip_taskbar_hint(True)
        transparent_window(self.win)
        self.win.set_default_size(FX_W, FX_H)
        self.area = Gtk.DrawingArea()
        self.area.set_size_request(FX_W, FX_H)
        self.area.connect("draw", self.draw)
        self.win.add(self.area)
        self.shape = NativeShapes()
        self.win.connect("destroy", self.destroyed)
        self.frame = effect_frame(effect, .08)
        self.source = 0

    def position(self):
        x, y = self.anchor.get_position()
        display = self.anchor.get_display()
        mon = display.get_monitor_at_point(x+42, y+43) or display.get_primary_monitor()
        if not mon:
            return False
        a = mon.get_workarea()
        avoid = [(x, y, 108, 122)]
        for window in self.avoid:
            if window and window.get_visible():
                px, py = window.get_position()
                w, h = window.get_size()
                avoid.append((px, py, w, h))
        xy = effect_position((x, y), (a.x, a.y, a.width, a.height), avoid)
        if not xy:
            return False
        self.win.move(*xy)
        return True

    def start(self):
        if not self.guard() or not self.position():
            self.close()
            return None
        try:
            self.win.realize()
            self.shape.apply(self.win.get_window(), self.frame, True)
        except (RuntimeError, OSError, TypeError, ValueError):
            # If neither shaped nor compositor transparency is accessible, don't show a rectangle.
            self.close()
            return None
        self.started = GLib.get_monotonic_time() / 1e6 - .08
        self.win.show_all()
        self.source = GLib.timeout_add(FX_MS, self.tick)
        return self

    def tick(self):
        t = (GLib.get_monotonic_time() / 1e6 - self.started) / FX_DURATION
        if t >= 1 or not self.guard() or not self.position():
            self.source = 0
            self.close()
            return False
        self.frame = effect_frame(self.effect, t)
        self.shape.apply(self.win.get_window(), self.frame, True)
        self.area.queue_draw()
        return True

    def draw(self, _, ctx):
        strip(ctx, self.frame)
        return True

    def destroyed(self, *_):
        if self.source:
            GLib.source_remove(self.source)
            self.source = 0
        self.shape.close()
        self.win = None

    def close(self):
        if self.win:
            self.win.destroy()


# Both mounted and quiet bubbles use the same small content inset.
BUBBLE_X, BUBBLE_Y = 18, 10


def bubble_frame(w, h, tail_right):
    def paint(c):
        if not tail_right:
            c.translate(w, 0)
            c.scale(-1, 1)
        x0, y0, x1, y1 = 2, 2, w-12, h-3
        k = min(18, (x1-x0)/2, (y1-y0)/2-7)
        cy = h/2
        # Soft comic drop lip
        c.save()
        c.translate(1.5, 2.0)
        c.new_sub_path()
        c.arc(x1-k, y0+k, k, -math.pi/2, 0)
        c.line_to(x1, cy-6)
        c.curve_to(x1+2, cy-4, w-5, cy-4, w-3, cy-6)
        c.curve_to(w-4, cy, x1+3, cy+5, x1, cy+6)
        c.arc(x1-k, y1-k, k, 0, math.pi/2)
        c.arc(x0+k, y1-k, k, math.pi/2, math.pi)
        c.arc(x0+k, y0+k, k, math.pi, 3*math.pi/2)
        c.close_path()
        c.set_source_rgba(0.08, 0.10, 0.14, 0.85)
        c.fill()
        c.restore()

        # Main crisp white capsule
        c.new_sub_path()
        c.arc(x1-k, y0+k, k, -math.pi/2, 0)
        c.line_to(x1, cy-6)
        c.curve_to(x1+2, cy-4, w-5, cy-4, w-2, cy-6)
        c.curve_to(w-4, cy, x1+3, cy+5, x1, cy+6)
        c.arc(x1-k, y1-k, k, 0, math.pi/2)
        c.arc(x0+k, y1-k, k, math.pi/2, math.pi)
        c.arc(x0+k, y0+k, k, math.pi, 3*math.pi/2)
        c.close_path()
        c.set_source_rgb(0.995, 0.995, 0.985)
        c.fill_preserve()
        c.set_line_join(cairo.LINE_JOIN_ROUND)
        c.set_line_width(2)
        c.set_source_rgb(0.08, 0.10, 0.14)
        c.stroke()
    return flatten_surface(w, h, paint)


def comic_style(widget, role):
    styles = {
        "ink": "label {color:#11131a; font-family: Sans; font-weight:600; font-size:9.8pt;}",
        "accent": "label {color:#a03d22; font-family: Sans; font-size:8pt; font-weight:900; letter-spacing:0.8px;}",
        "pill": ("button {border:1px solid #161b24;border-radius:999px;padding:1px 7px;"
                 "min-height:19px;min-width:12px;color:#11131a;background:#ffffff;box-shadow:none;"
                 "font-family:Sans;font-size:8.8pt;font-weight:700;} button:hover {background:#eef2f7;}"
                 "button label {color:#11131a;}"),
    }
    provider = Gtk.CssProvider()
    provider.load_from_data(styles[role].encode())
    widget.get_style_context().add_provider(provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)


class SpeechSkin:
    def __init__(self, win, content, animate=True):
        self.win, self.content = win, content
        self.tail_right = False
        self.shape = NativeShapes()
        self.key = None
        self.surface = None
        self.pos = None
        self.pop_source = 0
        self.animate = animate
        transparent_window(win)
        wrapper = Gtk.Overlay()
        self.canvas = Gtk.DrawingArea()
        self.canvas.connect("draw", self.draw)
        wrapper.add(self.canvas)
        content.set_margin_start(BUBBLE_X)
        content.set_margin_end(BUBBLE_X)
        content.set_margin_top(BUBBLE_Y)
        content.set_margin_bottom(BUBBLE_Y)
        content.set_valign(Gtk.Align.CENTER)
        wrapper.add_overlay(content)
        if hasattr(wrapper, "set_measure_overlay"):
            wrapper.set_measure_overlay(content, True)
        else:
            self._preferred_size(wrapper, content)
        win.add(wrapper)
        win.connect("destroy", self.destroyed)
        win.connect("size-allocate", self.resize)
        win.connect("realize", lambda *_: self.resize(win, win.get_allocation()))
        self.start = GLib.get_monotonic_time()/1e6

    @staticmethod
    def _preferred_size(wrapper, content):
        content.show_all()
        minimum, natural = content.get_preferred_width()
        width = max(minimum, min(320, natural), 112)
        _, height = content.get_preferred_height_for_width(width)
        wrapper.set_size_request(width, max(height, 40))

    def set_tail(self, tail_right):
        if tail_right != self.tail_right:
            self.tail_right = tail_right
            self.resize(self.win, self.win.get_allocation())
            self.canvas.queue_draw()

    def resize(self, win, rect):
        key = (max(20, rect.width), max(36, rect.height), self.tail_right)
        if key == self.key:
            return
        native = win.get_window()
        if not native or rect.width < 21 or rect.height < 37:
            return
        self.key = key
        self.surface = bubble_frame(*key)
        try:
            self.shape.apply(native, self.surface, False)
        except (RuntimeError, OSError, TypeError, ValueError):
            pass

    def beside(self, anchor, x, y):
        display = anchor.get_display()
        aw, ah = anchor.get_size()
        mon = display.get_monitor_at_point(x+aw//2, y+ah//2) or display.get_primary_monitor()
        if not mon:
            return
        b = mon.get_workarea()
        w, h = self.win.get_size()
        _, natural = self.content.get_parent().get_preferred_size()
        w, h = max(w, natural.width), max(h, natural.height)
        left = x-b.x > w+3 or b.x+b.width-(x+aw) < w
        xp = x-w-2 if left else x+aw+2
        yp = y+ah//2-int(h*.48)
        self.set_tail(left)
        self.place(max(b.x, min(b.x+b.width-w, xp)), max(b.y, min(b.y+b.height-h, yp)))

    def place(self, x, y):
        self.pos = (x, y)
        if self.animate and self.pop() and self.pop_source == 0:
            self.pop_source = GLib.timeout_add(20, self.pop)
        elif not self.animate:
            self.win.move(x, y)

    def pop(self):
        if not self.pos:
            return False
        x, y = self.pos
        t = min(1., (GLib.get_monotonic_time()/1e6 - self.start) / POP_TIME)
        # Springy horizontal slide out from Rocky with a slight settle.
        offset_x = int(round(12 * (1. - ease_out_back(t))))
        offset_y = int(round(4 * (1. - ease_out_cubic(t))))
        self.win.move(x + (offset_x if self.tail_right else -offset_x), y + offset_y)
        if t >= 1:
            self.win.move(x, y)
            self.pop_source = 0
            return False
        return True

    def draw(self, widget, ctx):
        if self.surface:
            strip(ctx, self.surface)
        return True

    def destroyed(self, *_):
        if self.pop_source:
            GLib.source_remove(self.pop_source)
            self.pop_source = 0
        self.shape.close()


def launch_effect(character, anchor, avoid=(), guard=lambda: True):
    if character not in EFFECT_FOR or not anchor or not guard():
        return None
    return StickerEffect(anchor, EFFECT_FOR[character], avoid, guard).start()
