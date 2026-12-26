"""In-memory, user-armed study sessions and an explicit draft handoff."""
import re

DOT = "https://chatgpt.com"
OWN_CLASSES = {"rocky", "rocky.py", "rocky desktop", "rockydesktop", "local.rocky.rockydesktop"}

def classes(value):
    return {s.strip().casefold() for s in re.split(r"[,;\n]", value)
            if s.strip() and len(s.strip()) <= 100}

def window_app(run, include_id=False):
    """Query active WM_CLASS and window state only. No titles, clipboard or content."""
    found = re.search(r"0x[0-9a-f]+", run("xprop", "-root", "_NET_ACTIVE_WINDOW"), re.I)
    if not found or not int(found[0], 16):
        return ("", False, None) if include_id else ("", False)
    raw = run("xprop", "-id", found[0], "WM_CLASS", "_NET_WM_STATE", "_NET_WM_WINDOW_TYPE")
    full = "_NET_WM_STATE_FULLSCREEN" in raw
    if any(tag in raw for tag in ("_NET_WM_WINDOW_TYPE_DESKTOP", "_NET_WM_WINDOW_TYPE_DOCK")):
        return ("", full, None) if include_id else ("", full)
    wm_class = next((s for s in raw.splitlines() if s.startswith("WM_CLASS(")), "")
    vals = re.findall(r'"([^"\r\n]*)"', wm_class)
    app = vals[-1].strip().casefold() if vals else ""
    if app in OWN_CLASSES or len(app) > 100:
        app = ""
    return (app, full, found[0]) if include_id else (app, full)

TIME = re.compile(r"\s+(?:for\s+)?(\d{1,3})\s*(?:minutes?|mins?|m)\s*[.!]?\s*$", re.I)
VERB = re.compile(r"^(study|read|review|revise|solve|practice|write|draft|watch|learn|work on|work through|code|debug)\s+", re.I)
NOISE = set("a an and at by for from in is of on the to with my notes new untitled document file lesson topic chapter homework class project study reading work review practice exercise pdf writer viewer kate mousepad libreoffice editor zathura evince atril okular journal text".split())

def topics(text):
    return frozenset(w for w in re.findall(r"[^\W_]+", text.casefold())
                     if len(w) >= 2 and not w.isdecimal() and w not in NOISE)

def parse_goal(text):
    text = text.strip()[:240]
    m = TIME.search(text)
    mins = min(180, max(1, int(m[1]))) if m else None
    goal = text[:m.start()].strip() if m else text
    v = VERB.match(goal)
    return (v[1].capitalize() if v else "Work on",
            goal[v.end():] if v else goal, mins)

# Conservative support list: no browser, messaging, mail, password, or private modes.
# App-class matching is not yet reliable enough to distinguish private browser tabs.
TITLE_APPS = {"evince", "atril", "okular", "zathura", "xreader", "mousepad", "kate", "geany"}
PRIVATE_TITLE = re.compile(r"\b(private|incognito|password|wallet|credentials|secret|login|sign.in)\b|https?://", re.I)

def title_signal(run, window_id, goal_words):
    """Compute a local signal only; never return a title or create title history."""
    if not window_id or not goal_words:
        return None
    raw = run("xprop", "-id", window_id, "_NET_WM_NAME")
    m = re.match(r'_NET_WM_NAME\([^)]*\)\s*=\s*"(.*)"\s*$', raw, re.S)
    if not m or PRIVATE_TITLE.search(m[1]):
        return None
    words = topics(m[1][:240])
    if not words:
        return None
    if any(a == b or (len(a) >= 5 and len(b) >= 5 and a.rstrip("s") == b.rstrip("s"))
           for a in goal_words for b in words):
        return "match"
    return "unclear" if len(words) >= 2 else None


def draft_text(task, question, include):
    parts = []
    if include and task.strip():
        parts.append("My goal: " + task.strip()[:240])
    if question.strip():
        parts.append(question.strip()[:3000])
    return "\n\n".join(parts)

def first_action(task):
    """Offer one small start based only on the user's own wording."""
    t = task.casefold()
    if re.search(r"\b(read|chapter|review|revise)\b", t):
        return "Open the relevant page and read just the first heading."
    if re.search(r"\b(solve|problems?|practice|pyqs?|calculat\w*)\b", t):
        return "Open one question and write down what it gives you."
    if re.search(r"\b(write|draft|report|essay|slides)\b", t):
        return "Open the file and write one rough line."
    if re.search(r"\b(code|debug|plot|python|script)\b", t):
        return "Open the relevant file and pick one small thing to run or check."
    return "Open what you need and pick one action you can do in a minute."


class Session:
    def __init__(self):
        self.stop()

    def stop(self):
        self.active = self.paused = self.on_break = False
        self.mode = self.task = self.current = self.step = self.parked = ""
        self.apps = set()
        self.pending = None
        self.title_opt = False
        self.title_next = self.title_start = self.title_count = self.title_cooldown = 0
        self.title_window = None
        self.goal_words = frozenset()
        self._rocky_said = self.athena = self.athena_shown = False
        self.offtask = self.elapsed = self.last = self.resume_at = 0
        self.drift_after = self.planned = self.class_every = 0
        self.drift_count = self.drift_not_before = self.next_check = self.overrun_at = 0
        self.detour_until = self.detour_total = 0
        self.overrun_missed = False
        self.bookmark = ""
        self.stop_for = ""
        self.build_warn10 = False
        self.build_warn2 = False
        self.wrap_extensions = 0
        self.over_checks = 0

    def begin(self, mode, task, apps, drift_after, planned, now, step="", class_every=900, athena=False, title_opt=False, stop_for=""):
        if mode not in {"Study", "Build", "Class"} or (mode == "Study" and not apps):
            raise ValueError("Add at least one on-task app for Study.")
        self.stop()
        self.active = True
        self.mode, self.task, self.step = mode, task.strip()[:240], step.strip()[:240]
        self.stop_for = stop_for.strip()[:120]
        self.apps = set(apps) if mode == "Study" else set()
        self.athena = bool(athena and mode in {"Study", "Build"})
        self.title_opt = bool(title_opt and mode == "Study")
        _, topic, _ = parse_goal(self.task)
        self.goal_words = topics(topic)
        if len(self.goal_words) < 2 and not any(len(w)>=7 for w in self.goal_words):
            self.goal_words = frozenset()
        self.drift_after = max(120, min(900, int(drift_after)))
        self.planned = max(60, min(14400, int(planned)))
        self.class_every = max(300, min(3600, int(class_every)))
        self.next_check = now + (self.class_every if mode == "Class" else (30 if mode == "Study" and self.task and not self.step else 720))
        self.overrun_at = self.planned
        self.last = now

    def drift_threshold(self):
        # Gentle escalating cadence instead of giving up after 2 nudges.
        if self.drift_count == 0:
            return self.drift_after
        if self.drift_count == 1:
            return min(900, self.drift_after * 2)
        return min(1200, self.drift_after * 3)

    def start_detour(self, now, seconds=300):
        self.detour_total = max(60, int(seconds))
        self.detour_until = now + self.detour_total
        self.offtask = 0
        self.pending = None

    def progress_info(self, now):
        """Return (label, fraction_remaining, is_overrun, status_text) or None."""
        if not self.active:
            return None
        if self.paused:
            if self.mode == "Class":
                rem = max(0, int(round(self.class_every)))
                return (f"PAUSE {rem//60:02d}:{rem%60:02d}", 1.0, False, f"Paused · Class timer")
            rem = max(0.0, self.planned - self.elapsed)
            frac = max(0.0, min(1.0, rem / max(1, self.planned)))
            sec = int(rem)
            return (f"PAUSE {sec//60:02d}:{sec%60:02d}", frac, False, f"Paused · {self.task or self.mode}")
        if self.detour_until and now < self.detour_until:
            left = max(0, int(round(self.detour_until - now)))
            frac = max(0.0, min(1.0, (self.detour_until - now) / max(1, self.detour_total)))
            return (f"DET {left//60:02d}:{left%60:02d}", frac, left <= 30, f"Detour timer · returning to {self.task or 'study'}")
        if self.mode == "Class":
            left = max(0, int(round(self.next_check - now)))
            frac = max(0.0, min(1.0, left / max(1, self.class_every)))
            return (f"CLS {left//60:02d}:{left%60:02d}", frac, False, "Class quiet timer")
        if self.on_break:
            return ("BREAK", 1.0, False, "Break · spot saved")
        rem = self.planned - self.elapsed
        prefix = "BLD" if self.mode == "Build" else "STD"
        if rem < 0:
            over = int(abs(rem))
            label_mode = "Build over cap" if self.mode == "Build" else "Over topic budget"
            return (f"+{over//60:02d}:{over%60:02d}", 0.0, True, f"{label_mode} · {self.task or self.mode}")
        frac = max(0.0, min(1.0, rem / max(1, self.planned)))
        sec = int(max(0, rem))
        return (f"{prefix} {sec//60:02d}:{sec%60:02d}", frac, False, f"{self.mode} · {self.task or 'Focus session'}")

    def title_check(self, now, app, window_id, hush, run):
        if (hush or not self.active or self.paused or self.on_break or self.mode != "Study"
            or not self.title_opt or not self.goal_words or not window_id
            or app not in self.apps or app not in TITLE_APPS):
            self.title_window = None
            self.title_count = 0
            return
        if window_id != self.title_window:
            self.title_window = window_id
            self.title_count = 0
        if self.pending or now < max(self.title_next,self.title_cooldown):
            return
        self.title_next = now+30
        verdict = title_signal(run,window_id,self.goal_words)
        if verdict != "unclear":
            self.title_count = 0
        else:
            if not self.title_count:
                self.title_start = now
            self.title_count += 1

    def sample(self, now, app, hush=False):
        if not self.active or self.paused or self.on_break:
            return None
        dt = min(3.0, max(0, now - self.last))
        self.last = now
        self.elapsed += dt
        self.current = app if self.mode == "Study" and not hush else ""
        if hush:
            self.offtask = 0
            if self.mode == "Class" and now >= self.next_check:
                self.next_check = now + self.class_every
            return None
        if self.mode == "Study":
            if not app or app in self.apps:
                self.offtask = 0
                if app in self.apps and not self.pending:
                    self.drift_count = 0
            elif not self.pending:
                self.offtask += dt
        if self.pending:
            return None
        kind = None
        if self.detour_until and now >= self.detour_until:
            self.detour_until = 0
            self.detour_total = 0
            self.offtask = 0
            kind = "detour_done"
        elif self.detour_until and now < self.detour_until:
            self.offtask = 0
            return None
        elif self.mode == "Class":
            if now >= self.next_check:
                kind = "class_check"
        elif self.mode == "Build":
            rem = self.planned - self.elapsed
            if self.elapsed >= self.overrun_at:
                kind = "build_stop"
            elif self.planned >= 15 * 60 and not self.build_warn10 and 2 * 60 < rem <= 10 * 60:
                self.build_warn10 = True
                kind = "build_warn10"
            elif self.planned >= 5 * 60 and not self.build_warn2 and 0 < rem <= 2 * 60:
                self.build_warn2 = True
                kind = "build_warn2"
        elif self.elapsed >= self.overrun_at:
            kind = "overrun"
        elif self.title_count >= 5 and now-self.title_start >= 120 and now >= self.title_cooldown:
            kind = "topic_unclear"
        elif self.offtask >= self.drift_threshold() and now >= self.drift_not_before:
            kind = "drift"
            self.drift_count += 1
            self.offtask = 0
        elif now >= self.next_check:
            kind = "first_step" if self.task and not self.step else "intention"
        if kind:
            self.pending = kind, self.current
        return kind

    def respond(self, action, now):
        if not self.pending:
            return
        kind, app = self.pending
        self.pending = None
        if action == "detour":
            self.start_detour(now, 300)
            return
        if action == "park":
            self.next_check = now + 720
        if kind == "drift":
            self.offtask = 0
            self.drift_not_before = now + (300 if action == "snooze" else 0)
            if action == "allow" and app:
                self.apps.add(app)
        elif kind == "detour_done":
            self.offtask = 0
            if action == "snooze":
                self.start_detour(now, 300)
            elif action == "allow" and app:
                self.apps.add(app)
        elif kind == "topic_unclear":
            self.title_count = 0
            self.title_cooldown = now + 600
            self.next_check = now + 720
        elif kind in {"build_warn10", "build_warn2"}:
            pass
        elif kind == "build_stop":
            if action == "wrap5":
                self.wrap_extensions += 1
                self.overrun_missed = False
                self.overrun_at = self.elapsed + 300
            elif action == "stand60":
                self.overrun_missed = False
                self.overrun_at = self.elapsed + 60
            elif action == "timeout":
                # Don't disappear for 15–20m during deep focus; re-surface every 5m.
                self.over_checks += 1
                self.overrun_missed = True
                self.overrun_at = self.elapsed + 300
            else:
                self.over_checks += 1
                self.overrun_missed = True
                self.overrun_at = self.elapsed + 300
        elif kind == "overrun":
            if action == "timeout":
                # Don't pretend the user approved +10m; mark overrun and gently check again in 5m.
                self.overrun_missed = True
                self.overrun_at = self.elapsed + 300
            else:
                self.overrun_missed = False
                self.overrun_at = self.elapsed + 600
                if action == "break":
                    self.on_break = True
        elif kind == "class_check":
            self.next_check = now + (300 if action == "snooze" else self.class_every)
        else:
            self.next_check = now + (300 if action == "snooze" else 720)
            if kind == "first_step" and action == "use_step":
                self.step = first_action(self.task)
        if action == "pause":
            self.pause(True, now)

    def pause(self, paused, now):
        self.paused = paused
        self.last = now
        self.offtask = 0
        self.pending = None

    def resume_break(self, now):
        self.on_break = False
        self.last = now
        self.offtask = 0
        self.drift_count = 0
        self.next_check = max(self.next_check, now + 120)

class Study:
    def __init__(self, owner, runner):
        self.owner, self.run = owner, runner
        self.state = Session()
        self.source = 0
        self.nudge = None
        self.setup = self.handoff = None

    @property
    def classroom(self):
        return self.state.active and self.state.mode == "Class"

    def close_nudge(self):
        if self.nudge is not None:
            w, self.nudge = self.nudge, None
            w.destroy()

    def stop(self, *_):
        from gi.repository import GLib
        self.close_nudge()
        self.state.stop()
        if self.source:
            GLib.source_remove(self.source)
            self.source = 0
        if hasattr(self.owner, "update_badge"):
            self.owner.update_badge()

    def start_quick(self, task, step="", minutes=5, apps=None, mode="Study", stop_for=""):
        """Start a low-friction Study or Build session."""
        from gi.repository import GLib
        o, s = self.owner, self.state
        chosen_apps = set(apps) if apps else set(getattr(o, "default_study_apps", ()))
        if mode == "Study" and not chosen_apps:
            app = window_app(self.run)[0]
            chosen_apps = {app} if app else {"manual"}
        s.begin(mode, task, chosen_apps, 180, max(1, int(minutes)) * 60, o.now(), step=step, athena=True, stop_for=stop_for)
        o.focus_task = s.task
        if not self.source:
            self.source = GLib.timeout_add_seconds(1, self.tick)
        if hasattr(o, "record_win"):
            o.record_win("start", 0)
        o.update_badge()
        self.event("task_start")
        return True

    def event(self, kind):
        callback = getattr(self.owner.scenes, "focus_event", None)
        if callback and not self.classroom:
            callback(kind)

    def tick(self):
        o = self.owner
        if self.state.paused or self.state.on_break:
            return True
        app, full, window_id = ("", False, None) if self.classroom else window_app(self.run, include_id=True)
        if self.state.mode == "Build" and self.state.elapsed > 0 and not self.state.paused:
            if hasattr(o, "add_build_seconds"):
                o.add_build_seconds(1.0)
        hush = (
            (full and getattr(o, "fullscreen_mode", "edge") == "hide")
            or getattr(o, "is_hidden", o.hidden_for_fullscreen)
            or bool(o.dialog or o.menu_open or self.setup or self.handoff)
        )
        now = o.now()
        if hush or (self.nudge and (now >= self.nudge_until
                                    or (self.state.pending and self.state.pending[0] in {"drift", "detour_done"}
                                        and app and app in self.state.apps))):
            self.close_nudge()
            self.state.respond("timeout" if not hush and now >= getattr(self, "nudge_until", 0) else "skip", now)
        if self.nudge and getattr(self, "nudge_skin", None):
            self.nudge_skin.beside(o.window, *o.window.get_position())
        self.state.title_check(now, app, window_id, hush, self.run)
        kind = self.state.sample(now, app, hush)
        if hasattr(o, "update_badge"):
            o.update_badge()
        if kind:
            self.show_nudge(kind)
            self.event(kind)
        return True

    def show_nudge(self, kind):
        from gi.repository import Gdk, Gtk
        from rocky_fx import SpeechSkin, comic_style
        o, s = self.owner, self.state
        if hasattr(o, "reveal_for_alert") and not self.classroom:
            o.reveal_for_alert()
        w = self.nudge = Gtk.Window(type=Gtk.WindowType.POPUP)
        w.set_accept_focus(False)
        w.set_focus_on_map(False)
        w.set_keep_above(True)
        w.set_type_hint(Gdk.WindowTypeHint.NOTIFICATION)
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
        now_hhmm = ""
        try:
            from datetime import datetime
            now_hhmm = datetime.now().strftime("%H:%M")
        except Exception:
            pass
        note_fn = getattr(o, "plugin_time_note_fn", None)
        next_plan = note_fn() if callable(note_fn) else ""
        if not next_plan and hasattr(o, "timetable"):
            cur_blk, nxt_blk = o.timetable.current_and_next()
            pick = cur_blk or nxt_blk
            if pick:
                next_plan = f"Up next: {pick['subject']}"
        stop_reason = s.stop_for or next_plan or "something that matters to you later"
        elapsed_m = int(s.elapsed // 60)
        on_time_bonus = s.over_checks == 0 and s.wrap_extensions == 0
        if s.over_checks >= 1:
            build_stop_text = (
                f"It's {now_hhmm} · {elapsed_m}m built ({int(max(1, (s.elapsed - s.planned)//60))}m past your cap).\n"
                f"Waiting for you: {stop_reason}.\n"
                "Stand up for 60 seconds and drink water — it breaks the trance so you can decide with fresh eyes."
            )
        else:
            bonus_txt = " (+2 bonus if you stop on time!)" if on_time_bonus else " (+1 win for saving cleanly)"
            build_stop_text = (
                f"It's {now_hhmm} — {elapsed_m}m in.\n"
                f"You set this cap for: {stop_reason}.\n"
                f"Your idea won't disappear — jot 1 line below & step away{bonus_txt}."
            )
        labels = {
            "first_step": (first_action(s.task), [("Use this step", "use_step"), ("Choose my own", "edit"), ("Snooze", "snooze")]),
            "intention": ("What did you intend to work on?" if not s.task else "Still on “" + s.task + "”?", [("Set goal", "edit"), ("Snooze", "snooze")] if not s.task else [("On task", "skip"), ("Side track", "park"), ("Update goal", "edit"), ("Snooze", "snooze")]),
            "drift": (f"You’ve been away from your plan (~{max(1, round(s.drift_threshold()/60))}m). Quick detour or back to it?", [("Back to it", "skip"), ("5 min detour", "detour"), ("Park thought", "park"), ("Allow app", "allow")]),
            "detour_done": (f"5-min detour is up. Back to “{s.task or 'your plan'}”?", [("Back to it", "skip"), ("5 more min", "detour"), ("Park it", "park"), ("New task", "edit")]),
            "topic_unclear": ("Is this part of the plan, or a side track? Rocky can’t tell from the title.", [("5 min detour", "detour"), ("Stay 10 min", "continue"), ("Park it", "park"), ("Update goal", "edit")]),
            "overrun": (f"Topic budget: {s.planned//60} min. Elapsed: {s.elapsed//60:.0f} min. Still where you meant to be?", [("Continue 10 min", "continue"), ("Park side track", "park"), ("Take a break", "break"), ("Mark done", "mark_done")]),
            "build_warn10": (f"10 min left · It's {now_hhmm}. Next up: {stop_reason}.\nFinish the piece you're on — park any new ideas instead of starting them.", [("Park new idea", "park"), ("Got it", "skip")]),
            "build_warn2": (f"2 min left · Stopping for {stop_reason}.\nWrite your restart line now while it's fresh — stopping will feel 10x easier.", [("Save spot now", "bookmark"), ("Got it", "skip")]),
            "build_stop": (build_stop_text, [("Save & stop now", "save_stop"), ("Stand up 60s", "stand60"), ("5m last tweak", "wrap5"), ("Keep going (5m check)", "skip")]),
            "class_check": ("What’s the last thing you heard?", [("Following", "skip"), ("Lost the thread", "lost"), ("Snooze", "snooze")]),
            "class_lost": ("Write down the last keyword you caught. Start listening again from here.", [("Got it", "skip")]),
            "rocky_return": ("Welcome back!" + (f" Bookmark: {s.bookmark}" if s.bookmark else " You pick the next small step."), [("Got it", "skip")]),
            "break": ("Take a moment away from the screen." + (f"\nBookmark: {s.bookmark}" if s.bookmark else " Come back when you’re ready."), [("Resume", "resume"), ("Bookmark…", "bookmark"), ("End session", "end")]),
        }
        text, choices = labels[kind]
        copy = getattr(o.scenes, "focus_copy", None)
        line = copy(kind) if copy and not self.classroom else None
        if line:
            text = f"{line[1]}\n\n{text}"
        lbl = Gtk.Label(label=text, xalign=0, wrap=True, max_width_chars=32 if self.classroom else 34)
        comic_style(lbl, "ink")
        outer.pack_start(lbl, False, False, 0)
        for i in range(0, len(choices), 2):
            row = Gtk.Box(spacing=5)
            outer.pack_start(row, False, False, 0)
            for name, action in choices[i:i+2]:
                b = Gtk.Button(label=name)
                comic_style(b,"pill")
                def react(_b, a=action):
                    self.close_nudge()
                    now = o.now()
                    s.respond(a, now)
                    if a == "edit":
                        self.open_setup()
                    elif a == "park":
                        self.park_side_track()
                    elif a == "break":
                        self.show_nudge("break")
                        self.event("break_started")
                    elif a == "bookmark":
                        self.save_bookmark()
                    elif a == "save_stop":
                        on_time = (s.over_checks == 0 and s.wrap_extensions == 0)
                        if hasattr(o, "record_win"):
                            # Bonus reward specifically for breaking out of deep focus on time.
                            o.record_win("complete", max(1, int(round(s.elapsed / 60))), bonus=2 if on_time else 1)
                        self.save_bookmark(stop_after=True)
                    elif a == "stand60":
                        if hasattr(o, "scenes"):
                            o.reveal_for_alert(65)
                            o.scenes.bubble("60s Reset", "Stand up, drop your shoulders, drink water.\nDecide again with fresh eyes in 1 minute.", duration=18)
                    elif a == "mark_done":
                        bid = getattr(o, "active_timetable_block", None)
                        if bid and hasattr(o, "timetable"):
                            o.timetable.mark_done(bid, max(1, int(round(s.elapsed / 60))))
                            o.active_timetable_block = None
                        cb = getattr(o, "active_plugin_on_done", None)
                        if callable(cb):
                            cb()
                            o.active_plugin_on_done = None
                        if hasattr(o, "record_win"):
                            o.record_win("complete", max(1, int(round(s.elapsed / 60))))
                        self.stop()
                    elif a == "resume":
                        s.resume_break(now)
                        if s.bookmark or not getattr(s, "_rocky_said", False):
                            s._rocky_said = True
                            self.show_nudge("rocky_return")
                    elif a == "end":
                        self.stop()
                    elif a == "lost":
                        self.show_nudge("class_lost")
                    if hasattr(o, "update_badge"):
                        o.update_badge()
                b.connect("clicked", react)
                row.pack_start(b, False, False, 0)
        self.nudge_skin = SpeechSkin(w, outer, animate=not self.classroom)
        self.nudge_until = o.now() + (30 if self.classroom else 45)
        w.show_all()
        self.nudge_skin.beside(o.window, *o.window.get_position())

    def save_bookmark(self, stop_after=False):
        from gi.repository import Gtk
        if self.classroom or self.owner.dialog or self.setup:
            if self.owner.dialog:
                self.owner.dialog.present()
            elif self.setup:
                self.setup.present()
            return
        s, o = self.state, self.owner
        d = self.setup = Gtk.Dialog(title="Save my stopping point", transient_for=o.window)
        d.add_button("Cancel", Gtk.ResponseType.CLOSE)
        d.add_button("Save & stop" if stop_after else "Save bookmark", Gtk.ResponseType.OK)
        box = d.get_content_area()
        box.set_border_width(12)
        box.set_spacing(8)
        box.add(Gtk.Label(label="One line so you can pause cleanly and pick right back up next time:", xalign=0, wrap=True))
        entry = Gtk.Entry(placeholder_text="e.g., Finished button layout; next fix hover check", max_length=200)
        entry.set_text(s.bookmark)
        entry.connect("activate", lambda *_: d.response(Gtk.ResponseType.OK))
        box.add(entry)
        def done(_, code):
            if code == Gtk.ResponseType.OK:
                note = entry.get_text().strip()
                s.bookmark = note
                if note and stop_after and hasattr(o, "add_parked"):
                    o.add_parked(f"Stopped ({s.task or s.mode}): {note}")
            self.setup = None
            d.destroy()
            if code == Gtk.ResponseType.OK and stop_after:
                self.stop()
                if hasattr(o, "scenes"):
                    o.scenes.bubble("Rocky", "Clean stop! Your stopping note is saved in Notes.", duration=9)
            elif s.on_break:
                self.show_nudge("break")
        d.connect("response", done)
        d.show_all()

    def park_side_track(self):
        from gi.repository import Gtk
        if self.classroom or self.owner.dialog or self.setup:
            if self.owner.dialog:
                self.owner.dialog.present()
            elif self.setup:
                self.setup.present()
            return
        s, o = self.state, self.owner
        d = self.setup = Gtk.Dialog(title="Park this for later", transient_for=o.window)
        d.add_button("Close", Gtk.ResponseType.CLOSE)
        d.add_button("Open lot…", Gtk.ResponseType.HELP)
        d.add_button("Park and return", Gtk.ResponseType.OK)
        box = d.get_content_area()
        box.set_border_width(12)
        box.set_spacing(8)
        entry = Gtk.Entry(placeholder_text="One line to revisit later (added to shared lot)", max_length=240)
        entry.connect("activate", lambda *_: d.response(Gtk.ResponseType.OK))
        box.add(entry)
        existing = getattr(o, "parking", [])
        if existing:
            preview = "\n".join("• " + x for x in existing[-4:])
            lot_lbl = Gtk.Label(label="Recent parked thoughts:\n" + preview, wrap=True, xalign=0)
            lot_lbl.set_max_width_chars(44)
            box.add(lot_lbl)
        label = Gtk.Label(label="Next step: " + (s.step or first_action(s.task)), wrap=True, xalign=0)
        label.set_max_width_chars(44)
        box.add(label)
        def done(_, code):
            if code == Gtk.ResponseType.OK:
                txt = entry.get_text().strip()
                if txt:
                    if hasattr(o, "add_parked"):
                        o.add_parked(txt)
                    else:
                        o.parking.append(txt)
                    s.parked = txt
            self.setup = None
            d.destroy()
            if code == Gtk.ResponseType.HELP and hasattr(o, "open_parking_lot"):
                o.open_parking_lot()
        d.connect("response", done)
        d.show_all()

    def open_task_card(self, *_):
        """Compact live control card for an active Study / Build / Class task (instant Pause/Resume)."""
        from gi.repository import GLib, Gtk
        o, s = self.owner, self.state
        if not s.active:
            self.open_setup()
            return
        if o.dialog:
            o.dialog.present()
            return
        if self.setup:
            self.setup.present()
            return
        d = o.dialog = Gtk.Dialog(title=f"Rocky · {s.mode} Task", transient_for=o.window)
        d.set_position(Gtk.WindowPosition.CENTER)
        d.set_default_size(430, 235)
        d.add_button("Close", Gtk.ResponseType.CLOSE)

        box = d.get_content_area()
        box.set_border_width(14)
        box.set_spacing(10)

        head = Gtk.Label(xalign=0, wrap=True, max_width_chars=44)
        box.pack_start(head, False, False, 0)

        step_lbl = Gtk.Label(xalign=0, wrap=True, max_width_chars=48)
        box.pack_start(step_lbl, False, False, 0)

        row = Gtk.Box(spacing=8)
        pause_btn = Gtk.Button(label="Resume" if s.paused else "Pause")
        plus5_btn = Gtk.Button(label="+5 min")
        park_btn = Gtk.Button(label="Park note")
        done_btn = Gtk.Button(label="Mark done")
        end_btn = Gtk.Button(label="End")
        edit_btn = Gtk.Button(label="Edit…")
        for b in (pause_btn, plus5_btn, park_btn, done_btn, end_btn, edit_btn):
            row.pack_start(b, False, False, 0)
        box.pack_start(row, False, False, 0)

        def refresh():
            if not s.active:
                return False
            snap = s.progress_info(o.now())
            clock_txt = snap[0] if snap else "00:00"
            state_txt = "Paused" if s.paused else ("On break" if s.on_break else "Running")
            title_esc = GLib.markup_escape_text(s.task or f"{s.mode} session")
            head.set_markup(f"<b>{s.mode}</b> · {state_txt}   <span size='x-large'><b>{GLib.markup_escape_text(clock_txt)}</b></span>\n{title_esc}")
            if s.step:
                step_lbl.set_text(f"Next step: {s.step}")
            elif s.stop_for:
                step_lbl.set_text(f"Stopping for: {s.stop_for}")
            else:
                step_lbl.set_text("")
            pause_btn.set_label("Resume" if s.paused else "Pause")
            return True

        refresh()
        timer_id = [GLib.timeout_add(500, refresh)]

        def close_card():
            if timer_id[0]:
                GLib.source_remove(timer_id[0])
                timer_id[0] = 0
            if o.dialog is d:
                o.dialog = None
            d.destroy()

        pause_btn.connect("clicked", lambda *_: (s.pause(not s.paused, o.now()), o.update_badge(), refresh()))
        plus5_btn.connect("clicked", lambda *_: (setattr(s, "planned", s.planned + 300), setattr(s, "overrun_at", max(s.overrun_at, s.elapsed) + 300), o.update_badge(), refresh()))
        park_btn.connect("clicked", lambda *_: (close_card(), self.park_side_track()))
        def finish_task(*_):
            bid = getattr(o, "active_timetable_block", None)
            if bid and hasattr(o, "timetable"):
                o.timetable.mark_done(bid, max(1, int(round(s.elapsed / 60))))
                o.active_timetable_block = None
            cb = getattr(o, "active_plugin_on_done", None)
            if callable(cb):
                cb()
                o.active_plugin_on_done = None
            if hasattr(o, "record_win"):
                o.record_win("complete", max(1, int(round(s.elapsed / 60))))
            self.stop()
            close_card()
        done_btn.connect("clicked", finish_task)
        end_btn.connect("clicked", lambda *_: (self.stop(), close_card()))
        edit_btn.connect("clicked", lambda *_: (close_card(), self.open_setup()))

        d.connect("response", lambda *_: (close_card(), o.restore_perch()))
        d.show_all()

    def open_setup(self, *_):
        from gi.repository import GLib, Gtk
        o, s = self.owner, self.state
        if o.dialog:
            o.dialog.present()
            return
        if self.setup:
            self.setup.present()
            return
        self.close_nudge()
        s.respond("skip", o.now())
        active = s.active
        app = "" if self.classroom else window_app(self.run)[0]
        d = self.setup = Gtk.Dialog(title="Focus / Build / Class", transient_for=o.window)
        d.set_default_size(460, 340)
        d.add_button("Close", Gtk.ResponseType.CLOSE)
        if active:
            d.add_button("End", Gtk.ResponseType.REJECT)
            d.add_button("Resume" if s.paused or s.on_break else "Pause", Gtk.ResponseType.APPLY)
        d.add_button("Just 5 min", 5)
        d.add_button("Apply" if active else "Start", Gtk.ResponseType.OK)
        box = d.get_content_area()
        box.set_spacing(8)
        box.set_border_width(12)
        # Offer next item from an optional customization or today's Daily Planner
        nxt_fn = getattr(o, "plugin_next_item_fn", None)
        tt = getattr(o, "timetable", None)
        if not active:
            nxt_item = nxt_fn() if callable(nxt_fn) else None
            if nxt_item:
                blk_row = Gtk.Box(spacing=6)
                lbl_txt = str(nxt_item.get("title", ""))
                blk_lbl = Gtk.Label(label=f"Up next: {lbl_txt[:68]}", xalign=0, wrap=True)
                use_blk = Gtk.Button(label="Use item")
                blk_row.pack_start(blk_lbl, True, True, 0)
                blk_row.pack_start(use_blk, False, False, 0)
                box.add(blk_row)
                def fill_item(*_):
                    task.set_text(lbl_txt[:240])
                    step.set_text(str(nxt_item.get("step", ""))[:240])
                    plan.set_value(min(180, max(1, int(nxt_item.get("minutes", 30)))))
                    o.active_plugin_on_done = nxt_item.get("on_done")
                    o.active_timetable_block = None
                use_blk.connect("clicked", fill_item)
            elif tt:
                cur_blk, nxt_blk = tt.current_and_next()
                hint_blk = cur_blk or nxt_blk
                if hint_blk:
                    blk_row = Gtk.Box(spacing=6)
                    when_tag = "Scheduled now" if cur_blk else "Next scheduled"
                    blk_lbl = Gtk.Label(label=f"{when_tag}: {hint_blk['subject']} ({hint_blk['duration']}m)", xalign=0, wrap=True)
                    use_blk = Gtk.Button(label="Use slot")
                    blk_row.pack_start(blk_lbl, True, True, 0)
                    blk_row.pack_start(use_blk, False, False, 0)
                    box.add(blk_row)
                    def fill_blk(*_):
                        task.set_text(hint_blk["subject"])
                        plan.set_value(min(180, max(1, hint_blk["duration"])))
                        o.active_timetable_block = hint_blk["id"]
                        o.active_plugin_on_done = None
                    use_blk.connect("clicked", fill_blk)
        mode = Gtk.ComboBoxText()
        for name in ("Study", "Build / Tinker", "Class"):
            mode.append_text(name)
        mode.set_active(2 if self.classroom else (1 if s.active and s.mode == "Build" else 0))
        box.add(mode)
        stack = Gtk.Stack()
        stack.set_vhomogeneous(False)
        box.add(stack)
        build_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        stack.add_named(build_box, "Build / Tinker")
        build_task = Gtk.Entry(placeholder_text="What are you building or tinkering on?", max_length=240)
        build_task.set_text(s.task if active and s.mode == "Build" else "")
        build_stop_for = Gtk.Entry(placeholder_text="Why stop? (e.g., Dinner, Sleep, Study)", max_length=120)
        build_stop_for.set_text(s.stop_for if active else "")
        build_box.add(build_task)
        build_box.add(build_stop_for)
        reason_row = Gtk.Box(spacing=4)
        for chip_lbl in ("Dinner", "Sleep", "Study", "Stretch & water"):
            cb = Gtk.Button(label=chip_lbl)
            cb.connect("clicked", lambda _w, txt=chip_lbl: build_stop_for.set_text(txt))
            reason_row.pack_start(cb, False, False, 0)
        build_box.add(reason_row)
        build_cap_row = Gtk.Box(spacing=8)
        build_cap_row.add(Gtk.Label(label="Hard cap (minutes):", xalign=0))
        build_cap = Gtk.SpinButton.new_with_range(5, 240, 5)
        build_cap.set_value(int(s.planned / 60) if active and s.mode == "Build" else 45)
        build_cap_row.add(build_cap)
        build_box.add(build_cap_row)
        today_bld = int(round(getattr(o, "build_seconds_today", 0) / 60))
        build_box.add(Gtk.Label(
            label=f"Built today: {today_bld}m. No drift alerts — gives a 10m warning, 2m bookmark prompt, 60s stand-up reset, and +2 bonus if you stop on time.",
            xalign=0, wrap=True, max_width_chars=54,
        ))
        study_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        stack.add_named(study_box, "Study")
        task = Gtk.Entry(placeholder_text="What are you working on? (optional)", max_length=240)
        task.set_text(s.task if active else o.focus_task[:240])
        step = Gtk.Entry(placeholder_text="First small step (optional)", max_length=240)
        step.set_text(s.step if active else "")
        apps = Gtk.Entry(placeholder_text="On-task app classes, separated by commas", max_length=400)
        saved_apps = ", ".join(sorted(getattr(o, "default_study_apps", set())))
        apps.set_text(", ".join(sorted(s.apps)) if s.apps else (saved_apps or app))
        for field in (task, step, apps):
            study_box.add(field)
        add = Gtk.Button(label=f"Allow {app}" if app else "No current app identified")
        add.set_sensitive(bool(app))
        add.connect("clicked", lambda *_: apps.set_text(", ".join(sorted(classes(apps.get_text()) | {app}))))
        study_box.add(add)
        def amount(parent, label, low, high, value):
            line = Gtk.Box(spacing=8)
            line.add(Gtk.Label(label=label, xalign=0))
            widget = Gtk.SpinButton.new_with_range(low, high, 1)
            widget.set_value(value)
            line.add(widget)
            parent.add(line)
            return widget
        drift = amount(study_box, "Minutes in another app before a nudge", 2, 15, s.drift_after/60 or 3)
        plan = amount(study_box, "Minutes for this goal or topic", 1, 180, s.planned/60 or 25)
        wisdom = Gtk.CheckButton(label="Let Athena appear once at the topic limit")
        wisdom.set_active(s.athena)
        study_box.add(wisdom)
        title_opt = Gtk.CheckButton(label="Compare titles in allowed document viewers and editors (optional)")
        title_opt.set_active(s.title_opt)
        study_box.add(title_opt)
        parsed = Gtk.Label(xalign=0, wrap=True, max_width_chars=54)
        study_box.add(parsed)
        def review_intent(*_, apply_time=True):
            action, topic, minutes = parse_goal(task.get_text())
            parsed.set_text(f"{action}: {topic or 'No topic set'} · {plan.get_value_as_int()} min. Edit either above.")
            if minutes is not None and apply_time and minutes != plan.get_value_as_int():
                plan.set_value(minutes)
        task.connect("changed", review_intent)
        plan.connect("value-changed", lambda *_: review_intent(apply_time=False))
        review_intent()
        class_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        stack.add_named(class_box, "Class")
        interval = amount(class_box, "Minutes between quiet check-ins", 5, 60, s.class_every/60 or 15)
        status = Gtk.Label(wrap=True, max_width_chars=52, xalign=0)
        box.add(status)
        def mode_changed(*_):
            txt = mode.get_active_text()
            stack.set_visible_child_name(txt)
            in_class = txt == "Class"
            in_build = txt == "Build / Tinker"
            if in_class:
                status.set_text("Quiet timer only. Rocky doesn’t try to infer whether you’re following class.")
            elif in_build:
                status.set_text("Build mode protects your time while creating: no drift nagging, just honest countdown + wrap-up reminders.")
            else:
                status.set_text("Rocky checks app class. Optional title hints are local, temporary, and never read browsers, mail or messages. No content or history is collected.")
        mode.connect("changed", mode_changed)
        def response(_, code):
            if code in (Gtk.ResponseType.OK, 5):
                txt = mode.get_active_text()
                selected = "Class" if txt == "Class" else ("Build" if txt == "Build / Tinker" else "Study")
                chosen_min = 5 if code == 5 else (build_cap.get_value_as_int() if selected == "Build" else plan.get_value_as_int())
                chosen_apps = classes(apps.get_text())
                if code == 5 and selected == "Study" and not chosen_apps:
                    chosen_apps = {app} if app else {"manual"}
                chosen_task = build_task.get_text() if selected == "Build" else (task.get_text() if selected == "Study" else "")
                chosen_step = "" if selected != "Study" else step.get_text()
                chosen_stop = build_stop_for.get_text() if selected == "Build" else ""
                try:
                    s.begin(selected, chosen_task,
                            chosen_apps, drift.get_value_as_int()*60,
                            chosen_min*60, o.now(), chosen_step,
                            interval.get_value_as_int()*60, wisdom.get_active(), title_opt.get_active(),
                            stop_for=chosen_stop)
                except ValueError as e:
                    status.set_text(str(e))
                    return
                if selected in {"Study", "Build"}:
                    o.focus_task = s.task
                    if hasattr(o, "record_win"):
                        o.record_win("start", 0)
                    if selected == "Study" and (chosen_apps - {"manual"}):
                        o.default_study_apps = set(chosen_apps - {"manual"})
                        if hasattr(o, "save_prefs"):
                            o.save_prefs()
                if self.classroom:
                    o.stop_rocky_cue()
                    o.scenes.close()
                    o.withdraw_notification("rocky-pomodoro")
                if not self.source:
                    self.source = GLib.timeout_add_seconds(1, self.tick)
            elif code == Gtk.ResponseType.REJECT:
                self.stop()
            elif code == Gtk.ResponseType.APPLY:
                if s.on_break:
                    s.resume_break(o.now())
                else:
                    s.pause(not s.paused, o.now())
            self.setup = None
            d.destroy()
            if hasattr(o, "update_badge"):
                o.update_badge()
            if code == Gtk.ResponseType.HELP and hasattr(o, "open_parking_lot"):
                o.open_parking_lot()
            elif code == Gtk.ResponseType.HELP:
                self.park_side_track()
            if code in (Gtk.ResponseType.OK, 5) and s.task:
                self.event("task_start")
        d.connect("response", response)
        d.show_all()
        mode_changed()

    def ask_dot(self, *_):
        from rocky_dot import open_dot_bridge
        open_dot_bridge(self.owner)
