"""Local Rocky scenes and explicit focus checkpoints. No screen or idle inference."""
import json
import shutil
import subprocess
from pathlib import Path

ASSETS = Path(__file__).with_name("scene-assets")
CAMEO_KEYS = frozenset(("percy", "thalia", "annabeth", "grover", "harry", "hermione", "ron"))
AVATAR_MS = 5000

# Deliberate session events, not a rotation or a hover lottery.
WORLD_MOMENTS = {
    "Camp Half-Blood": {
        "plan": ("annabeth", "Every quest needs a first landmark. Make this step the whole plan for now."),
        "refocus": ("percy", "Back to the current. Forget the whole quest: what can you do in the next minute?"),
        "hyperfocus": ("grover", "Save your place before you push on. A sip of water or one stretch is a good checkpoint."),
        "rest": ("grover", "Take the trail break. The next step can wait here until you’re ready."),
        "return": ("thalia", "Break’s over. No thunderstorm needed. Take one clean step when you’re ready."),
    },
    "Hogwarts Library": {
        "plan": ("hermione", "Open to the exact page or question. A small answer beats a perfect plan."),
        "refocus": ("harry", "One small spell at a time. Start with the line you were about to write."),
        "hyperfocus": ("ron", "Put in a bookmark. A proper break sounds better than staring at the same page."),
        "rest": ("ron", "Close the book for a bit. Grab a snack or look away from the screen."),
        "return": ("harry", "Back to the line you marked. Read it once and see what comes next."),
    },
}

def context_cast(theme, moment):
    return WORLD_MOMENTS.get(theme, {}).get(moment)

class FocusClock:
    def __init__(self):
        self.clear()

    def clear(self):
        self.task = ""
        self.check = self.limit = self.started = self.next = self.hard = 0
        self.ready = False

    def begin(self, task, period, limit, now):
        task = task.strip()[:160]
        if not task:
            return False
        self.task, self.check, self.limit, self.started = task, max(5, min(45, period)) * 60, max(15, min(180, limit)) * 60, now
        self.next, self.hard = now + self.check, now + self.limit
        self.ready = False
        return True

    def due(self, now):
        if not self.task or self.ready:
            return None
        return "hyperfocus" if now >= self.hard else "refocus" if now >= self.next else None

    def continue_(self, now, kind, snooze=False):
        self.ready = False
        if snooze:
            self.next = now + 300
            if kind == "hyperfocus":
                self.hard = self.next
        else:
            self.next = now + self.check
            if kind == "hyperfocus":
                # Short re-check after hyperfocus instead of resetting a full extra block.
                self.hard = now + min(self.limit, max(15 * 60, self.check))

    def progress_info(self, now):
        """Return (label, fraction_remaining, is_overrun, status_text) or None."""
        if not self.task or self.limit <= 0:
            return None
        left = self.hard - now
        if left < 0:
            over = int(abs(left))
            return (f"+{over//60:02d}:{over%60:02d}", 0.0, True, f"Checkpoint overrun · {self.task}")
        frac = max(0.0, min(1.0, left / self.limit))
        rem = int(max(0, left))
        return (f"FC {rem//60:02d}:{rem%60:02d}", frac, False, f"Focus checkpoint · {self.task}")

def style(widget):
    from gi.repository import Gtk
    provider = Gtk.CssProvider()
    provider.load_from_data(b"""
    window { background-color:#172237; border:2px solid #6ca7ae; border-radius:13px; }
    label { color:#f0f5f4; }
    button { background-image:none; background-color:#2b4660; color:#fff; border-radius:8px; }
    """)
    widget.get_style_context().add_provider(provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

def portrait_pixbuf(key, cameo, size=66):
    """Read an explicitly configured local sticker region, or the original icon."""
    from gi.repository import GdkPixbuf
    src = cameo.get("portrait")
    if not src:
        return GdkPixbuf.Pixbuf.new_from_file_at_scale(str(ASSETS / (key + ".svg")), size, size, True)
    path, rect = src["file"], src["rect"]
    if path not in {"picked-stickers.png", "matching-stickers.png", "Athena.png"}:
        raise ValueError("Unrecognized sticker atlas")
    pix = GdkPixbuf.Pixbuf.new_from_file(str(ASSETS / path))
    x, y, w, h = rect
    if min(x, y) < 0 or min(w, h) < 1 or x+w > pix.get_width() or y+h > pix.get_height():
        raise ValueError("Sticker region is outside atlas")
    scale = size / max(w, h)
    sw, sh = max(1, round(w * scale)), max(1, round(h * scale))
    tile = pix.new_subpixbuf(x, y, w, h).scale_simple(sw, sh, GdkPixbuf.InterpType.BILINEAR)
    result = GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, True, 8, size, size)
    result.fill(0)
    tile.copy_area(0, 0, sw, sh, result, (size-sw)//2, (size-sh)//2)
    return result

class Scenes:
    def __init__(self, owner):
        self.owner = owner
        self.playful = True
        self.sound = False
        self.window = None
        self.skin = self.fx = self.study_avatar_window = None
        self.avatar_source = self.dismiss_source = self.release_source = 0
        self.pending_context = None
        self.clock = FocusClock()
        self.saved_task = ""
        if not hasattr(owner, "parking"):
            owner.parking = []
        self.last_hover_sound = -10**6
        self.cameos = json.loads((ASSETS / "cameos.json").read_text(encoding="utf-8"))
        self.sequence = list(self.cameos)

    @property
    def scratch(self):
        return self.owner.parking

    @scratch.setter
    def scratch(self, items):
        self.owner.parking = list(items)

    def allowed(self, allow_classroom=False):
        return (self.owner.window is not None and not getattr(self.owner, "is_hidden", self.owner.hidden_for_fullscreen)
                and (allow_classroom or not bool(getattr(getattr(self.owner, "study", None), "classroom", False))))

    def cancel_source(self, name):
        from gi.repository import GLib
        source = getattr(self, name)
        if source:
            setattr(self, name, 0)
            GLib.source_remove(source)

    def restore_avatar(self):
        self.cancel_source("avatar_source")
        self.study_avatar_window = None
        self.owner.set_cameo_avatar()
        if self.fx:
            fx, self.fx = self.fx, None
            fx.close()

    def close(self):
        self.cancel_source("dismiss_source")
        self.cancel_source("release_source")
        self.restore_avatar()
        if self.window is not None:
            win, self.window = self.window, None
            self.skin = None
            win.destroy()

    def destroyed(self, win):
        if self.window is win:
            self.window = self.skin = None
            self.cancel_source("dismiss_source")
            self.restore_avatar()

    def expire_avatar(self, win):
        if self.window is win:
            self.avatar_source = 0
            self.restore_avatar()
        return False

    def expire_bubble(self, win):
        if self.window is win:
            self.dismiss_source = 0
            self.close()
        return False

    def noise(self, cue):
        from gi.repository import GLib
        if not self.sound or not self.allowed() or bool(getattr(getattr(self.owner, "study", None), "classroom", False)):
            return
        player = shutil.which("paplay") or shutil.which("pw-play")
        asset = ASSETS / cue
        if not player or not asset.is_file():
            return
        self.owner.stop_rocky_cue()
        try:
            p = self.owner.sound_process = subprocess.Popen([player, str(asset)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError:
            return
        GLib.timeout_add_seconds(1, self.owner.reap_cue, p)

    def set_playful(self, item):
        self.playful = item.get_active()
        if not self.playful:
            self.pending_context = None
            self.close()

    def set_sound(self, item):
        self.sound = item.get_active()
        if not self.sound:
            self.owner.stop_rocky_cue()

    def menu_items(self, menu, include_extras=True):
        from gi.repository import Gtk
        def action(name, fn, container=menu):
            item = Gtk.MenuItem(label=name)
            item.connect("activate", fn)
            container.append(item)
        def toggle(name, active, fn):
            item = Gtk.CheckMenuItem(label=name)
            item.set_active(active)
            item.connect("toggled", fn)
            menu.append(item)
        characters = Gtk.MenuItem(label="Preview a cameo")
        sub = Gtk.Menu()
        characters.set_submenu(sub)
        for key, data in self.cameos.items():
            action(data["name"], lambda *_args, k=key: self.preview(k), sub)
        menu.append(characters)
        if include_extras:
            action("Ask Rocky for timer status", self.status)
            action("Set a focus checkpoint…", self.open_focus)
        toggle("Playful cameos & animated bubbles", self.playful, self.set_playful)
        toggle("Rocky sound effects (not Pomodoro)", self.sound, self.set_sound)

    def preview(self, key):
        from gi.repository import GLib
        GLib.idle_add(lambda: (self.character(key, "hello"), False)[1])

    def hover(self, now):
        if not self.allowed():
            return
        if self.sound and now - self.last_hover_sound >= 25 and not self.window:
            self.last_hover_sound = now
            self.noise("world-sounds/rocky.wav")

    def study_athena(self, event):
        study = getattr(self.owner, "study", None)
        state = getattr(study, "state", None)
        return bool(event == "overrun" and state and state.active
                    and state.mode == "Study" and state.athena and not state.athena_shown
                    and self.owner.theme_name != "Classic" and "athena" in self.cameos)

    def focus_copy(self, event):
        """One line of theme-specific copy for the existing Study action card."""
        moments = {"task_start":"plan", "first_step":"plan", "drift":"refocus",
                   "overrun":"hyperfocus", "break_started":"rest"}
        moment = moments.get(event)
        if not moment or not self.playful or not self.allowed():
            return None
        if self.study_athena(event):
            return "Athena", "Is this part of the plan, or a new quest? Park it, or give it ten more minutes."
        key_line = context_cast(self.owner.theme_name,moment)
        if not key_line:
            return None
        key,line = key_line
        return self.cameos[key]["name"], line

    def focus_event(self,event):
        """Dress a deliberate Study event without replacing its controls."""
        from gi.repository import GLib
        if not self.focus_copy(event):
            return False
        moments = {"task_start":"plan", "first_step":"plan", "drift":"refocus",
                   "overrun":"hyperfocus", "break_started":"rest"}
        use_athena = self.study_athena(event)
        key = "athena" if use_athena else context_cast(self.owner.theme_name,moments[event])[0]
        study = getattr(self.owner,"study",None)
        win = getattr(study,"nudge",None)
        if win is None or not win.get_visible():
            return self.context(moments[event])
        # Study's existing actionable card is the only dialogue; the effect
        # stays outside it, and its optional cue/pose are scoped to this card.
        if self.window:
            return False
        self.restore_avatar()
        self.study_avatar_window = win
        self._show_cameo_avatar(key,win,(win,))
        if use_athena:
            study.state.athena_shown = True
        else:
            self.noise("world-sounds/" + key + ".wav")
        def restore(*_):
            if self.study_avatar_window is win and self.window is None:
                self.restore_avatar()
        win.connect("destroy",restore)
        return True

    def _show_cameo_avatar(self,key,win,avoid=()):
        from gi.repository import GLib
        cached = self.owner.cameo_surfaces.get(key)
        pix = cached[0] if cached else portrait_pixbuf(key,self.cameos[key],size=100)
        self.owner.set_cameo_avatar(key,pix)
        def finish():
            self.avatar_source = 0
            if self.window is win or self.study_avatar_window is win:
                self.restore_avatar()
            return False
        self.avatar_source = GLib.timeout_add(AVATAR_MS,finish)
        if self.playful:
            from rocky_fx import launch_effect
            self.fx = launch_effect(
                key,self.owner.window,avoid,
                guard=lambda: self.allowed() and self.playful
                              and (self.window is win or self.study_avatar_window is win))

    def context(self, moment, details=(), actions=(), duration=12):
        selection = context_cast(getattr(self.owner, "theme_name", ""), moment)
        if not selection or not self.playful or not self.allowed() or bool(getattr(getattr(self.owner, "study", None), "classroom", False)):
            return False
        key, line = selection
        data = self.cameos[key]
        message = "\n".join((line, *(item for item in details if item)))
        if self.owner.dialog or self.owner.menu_open or self.window:
            # One deferred notice only, and not after the moment has passed.
            self.pending_context = (self.owner.now() + 14, self.owner.theme_name, key, message, actions, duration)
            return True
        self.pending_context = None
        return self.bubble(data["name"], message, key, data["effect"], actions, "world-sounds/" + key + ".wav", duration)

    def timer_start(self, phase):
        p = self.owner.pomo
        if phase != "focus":
            self.pending_context = None
            return False
        task = self.owner.focus_task.strip() or self.clock.task
        details = ("Next step: " + task if task else "", f"Focus round {p.round} of 4 is running.")
        return self.context("plan", details, (("Open timer", self.owner.open_focus),))

    def timer_end(self, ended):
        p = self.owner.pomo
        phase, seconds = p.phase, p.seconds_left(self.owner.now())
        label = f"The {seconds // 60}-min break is ready." if ended == "focus" else f"Focus round {p.round} is ready."
        task = self.owner.focus_task.strip() or self.clock.task
        detail = ("Save your place: " if ended == "focus" else "Next step: ") + task if task else ""
        def start(*_):
            if p.phase == phase and p.status == "ready":
                self.owner.toggle_timer()
        actions = (("Start break" if ended == "focus" else "Start focus", start), ("Open timer", self.owner.open_focus))
        return self.context("rest" if ended == "focus" else "return", (label, detail), actions)

    def character(self, key, occasion, detail="", actions=(), with_sound=True):
        data = self.cameos[key]
        line = data[occasion][0]
        if detail:
            line += "\n" + detail
        if not self.playful and occasion != "hello":
            return self.bubble("Rocky", detail or line, actions=actions, duration=30)
        sound = "world-sounds/" + key + ".wav" if key in CAMEO_KEYS else data["sound"]
        return self.bubble(data["name"], line, key, data["effect"], actions, sound if with_sound else None, 30 if actions else 8)

    def status(self, *_):
        from gi.repository import GLib
        def show():
            self.bubble("Rocky", self.owner.focus_label() if self.owner.badge_on else "No Pomodoro is running. Want to start one?", actions=(("Open timer", self.owner.open_focus),), cue="world-sounds/rocky.wav", duration=12)
            return False
        GLib.idle_add(show)

    def bubble(self, title, message, key=None, effect=None, actions=(), cue=None, duration=8, allow_classroom=False):
        from gi.repository import Gdk, GdkPixbuf, GLib, Gtk, Pango
        if not self.allowed(allow_classroom=allow_classroom):
            return False
        if hasattr(self.owner, "reveal_for_alert"):
            self.owner.reveal_for_alert(seconds=max(12, duration), immediate=True)
        self.close()
        win = self.window = Gtk.Window(type=Gtk.WindowType.TOPLEVEL)
        win.connect("destroy", self.destroyed)
        win.set_decorated(False)
        win.set_skip_taskbar_hint(True)
        win.set_skip_pager_hint(True)
        win.set_type_hint(Gdk.WindowTypeHint.UTILITY)
        win.set_accept_focus(False)
        win.set_focus_on_map(False)
        win.set_keep_above(True)
        win.set_resizable(False)
        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        from rocky_fx import SpeechSkin, comic_style
        row = Gtk.Box(spacing=4)
        if not key:
            row.pack_start(Gtk.Image.new_from_pixbuf(self.owner.frames["idle"][0].scale_simple(35, 38, GdkPixbuf.InterpType.BILINEAR)), False, False, 0)
        wording = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        if title and title != "Rocky":
            speaker = Gtk.Label(label=title.upper(), xalign=0)
            comic_style(speaker, "accent")
            wording.pack_start(speaker, False, False, 0)
        for line in (message,):
            label = Gtk.Label(label=line, xalign=0)
            label.set_line_wrap(True)
            label.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
            label.set_max_width_chars(25)
            comic_style(label, 'ink')
            wording.pack_start(label, False, False, 0)
        row.pack_start(wording, True, True, 0)
        root.pack_start(row, True, True, 0)
        bar = Gtk.Box(spacing=4)
        for name, fn in (*actions, ("×", lambda: None)):
            b = Gtk.Button(label=name)
            comic_style(b, 'pill')
            bar.pack_start(b, False, False, 0)
            b.connect("clicked", lambda _b, cb=fn: (self.close(), cb()))
        bar.set_halign(Gtk.Align.CENTER)
        root.pack_end(bar, False, False, 0)
        self.skin = SpeechSkin(win,root,animate=self.playful)
        win.show_all()
        self.position_bubble(*self.owner.window.get_position())
        if key:
            self._show_cameo_avatar(key,win,(win,))
        if cue:
            self.noise(cue if key else "world-sounds/rocky.wav")
        self.dismiss_source = GLib.timeout_add_seconds(duration, self.expire_bubble, win)
        return True

    def position_bubble(self, x, y):
        win = self.window
        if win is None:
            return
        if self.skin:
            self.skin.beside(self.owner.window,x,y)

    def maintain(self):
        if not self.allowed():
            self.pending_context = None
            self.close()
            return True
        if self.window or self.owner.dialog or self.owner.menu_open:
            return True
        now = self.owner.now()
        if self.pending_context:
            pending, self.pending_context = self.pending_context, None
            deadline, theme, key, message, actions, duration = pending
            if deadline > now and theme == self.owner.theme_name and self.playful:
                data = self.cameos[key]
                self.bubble(data["name"], message, key, data["effect"], actions, "world-sounds/" + key + ".wav", duration)
                return True
        kind = self.clock.due(now)
        if kind is None:
            return True
        # No surprise pop-ups: the user had to explicitly arm a local interval.
        self.clock.ready = True
        task, started = self.clock.task, self.clock.started
        def release_after():
            self.release_source = 0
            if self.clock.started == started and self.clock.task == task and self.clock.ready:
                self.clock.continue_(self.owner.now(), kind)
            return False
        from gi.repository import GLib
        def pick(snooze=False):
            self.cancel_source("release_source")
            self.clock.continue_(self.owner.now(), kind, snooze)
            if hasattr(self.owner, "update_badge"):
                self.owner.update_badge()
        controls = (("Keep going", lambda: pick(False)),
                    ("5 more", lambda: pick(True)),
                    ("Break", self.break_focus))
        text = ("Still on: " if kind == "refocus" else "Pause point for: ") + task
        if not self.context(kind, (text,), controls, 30):
            copy = "Pick up with one small action." if kind == "refocus" else "Save your spot before you take a short break."
            self.bubble("Rocky", copy + "\n" + text, actions=controls, duration=30)
        self.cancel_source("release_source")
        self.release_source = GLib.timeout_add_seconds(32, release_after)
        return True

    def break_focus(self):
        self.cancel_source("release_source")
        self.saved_task = self.clock.task
        self.clock.clear()
        if hasattr(self.owner, "update_badge"):
            self.owner.update_badge()
        actions = (("Return to task", self.open_focus),)
        if not self.context("rest", ("Spot saved: " + self.saved_task,), actions, 16):
            self.bubble("Rocky", "Spot saved for this run. Look away from the screen or take a stretch when you’re ready.", actions=actions, duration=16)

    def open_focus(self, *_):
        from gi.repository import Gtk
        if not self.allowed() or self.owner.dialog:
            return
        d = Gtk.Dialog(title="Rocky · Focus card", transient_for=self.owner.window, flags=Gtk.DialogFlags.DESTROY_WITH_PARENT)
        self.owner.dialog = d
        d.add_button("Close", Gtk.ResponseType.CLOSE)
        d.add_button("Stop check-ins", Gtk.ResponseType.REJECT)
        d.add_button("Start check-ins", Gtk.ResponseType.APPLY)
        box = d.get_content_area()
        box.set_spacing(8)
        box.set_border_width(12)
        status = Gtk.Label(label="On: " + self.clock.task if self.clock.task else "Pick a small next action. Nothing is tracked until you start.", xalign=0)
        status.set_line_wrap(True)
        box.pack_start(status, False, False, 0)
        entry = Gtk.Entry()
        entry.set_placeholder_text("One small next action")
        entry.set_text(self.clock.task or self.saved_task)
        entry.set_max_length(160)
        box.pack_start(entry, False, False, 0)
        def amount(label, minimum, maximum, value):
            line = Gtk.Box(spacing=9)
            line.pack_start(Gtk.Label(label=label, xalign=0), True, True, 0)
            spin = Gtk.SpinButton.new_with_range(minimum, maximum, 5)
            spin.set_value(value)
            line.pack_start(spin, False, False, 0)
            box.pack_start(line, False, False, 0)
            return spin
        ref = amount("Check I’m on task every (minutes)", 5, 45, self.clock.check//60 or 15)
        hyper = amount("Offer a break after (minutes)", 15, 180, self.clock.limit//60 or 50)
        scratch = Gtk.Entry()
        scratch.set_placeholder_text("Park a thought for later (shared parking lot)")
        scratch.set_max_length(220)
        box.pack_start(scratch, False, False, 0)
        park_btns = Gtk.Box(spacing=6)
        park_button = Gtk.Button(label="Park thought")
        manage_lot = Gtk.Button(label="Open parking lot…")
        park_btns.pack_start(park_button, True, True, 0)
        park_btns.pack_start(manage_lot, False, False, 0)
        box.pack_start(park_btns, False, False, 0)
        saved = Gtk.Label(xalign=0)
        saved.set_line_wrap(True)
        saved.set_max_width_chars(58)
        def render_lot():
            items = self.scratch
            if not items:
                saved.set_text("No parked thoughts yet.")
            else:
                extra = f"\n(+{len(items)-6} more in Parking lot…)" if len(items) > 6 else ""
                saved.set_text("\n".join("• " + s for s in items[-6:]) + extra)
        render_lot()
        scratch.connect("activate", lambda _: park())
        park_button.connect("clicked", lambda _: park())
        box.pack_start(saved, False, False, 0)
        def park():
            text = scratch.get_text().strip()
            if text:
                if hasattr(self.owner, "add_parked"):
                    self.owner.add_parked(text)
                else:
                    self.scratch.append(text)
                render_lot()
                scratch.set_text("")
        def open_lot(*_):
            d.destroy()
            self.owner.dialog = None
            if hasattr(self.owner, "open_parking_lot"):
                self.owner.open_parking_lot()
        manage_lot.connect("clicked", open_lot)
        def response(_, reply):
            if reply == Gtk.ResponseType.APPLY:
                if not self.clock.begin(entry.get_text(), ref.get_value_as_int(), hyper.get_value_as_int(), self.owner.now()):
                    status.set_text("Pick a next action first.")
                    return
                self.saved_task = self.clock.task
                self.owner.focus_task = self.clock.task
            elif reply == Gtk.ResponseType.REJECT:
                self.saved_task = self.clock.task or self.saved_task
                self.clock.clear()
            d.destroy()
            self.owner.dialog = None
            if hasattr(self.owner, "update_badge"):
                self.owner.update_badge()
            if reply == Gtk.ResponseType.APPLY:
                if not self.context("plan", ("Next step: " + self.clock.task,), (("Focus card", self.open_focus),)):
                    self.bubble("Rocky", "Let’s start with: " + self.clock.task, cue="swish.wav")
        d.connect("response", response)
        d.show_all()

