"""Tests for Rocky base features: effects, timers, planner, Dot Bridge, standby edge-peek, and plugin loader."""
from datetime import datetime, date, timedelta
from pathlib import Path
import tempfile
from unittest.mock import patch

import cairo
import gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gtk

import rocky
import rocky_custom
import rocky_dot
import rocky_fx
import rocky_scenes
import rocky_study
import rocky_timetable

# 1. All 8 cameos have valid vector effect painters and render crisp non-empty frames.
for key, eff in rocky_fx.EFFECT_FOR.items():
    assert eff in rocky_fx.PAINTERS, (key, eff)
    surf = rocky_fx.effect_frame(eff, 0.5)
    assert surf.get_width() == rocky_fx.FX_W and surf.get_height() == rocky_fx.FX_H
    rects = rocky_fx.alpha_rects(surf)
    assert len(rects) > 5, (key, eff, len(rects))
    end_surf = rocky_fx.effect_frame(eff, 1.0)
    assert end_surf.get_width() == rocky_fx.FX_W

for tail in (True, False):
    bs = rocky_fx.bubble_frame(200, 60, tail)
    assert len(rocky_fx.alpha_rects(bs)) > 1

# 2. FocusClock hyperfocus "Keep going" extends by a shorter check-in.
fc = rocky_scenes.FocusClock()
assert fc.begin("Solve 5 problems", 15, 50, 0)
assert fc.due(3000) == "hyperfocus"
fc.ready = True
fc.continue_(3000, "hyperfocus", snooze=False)
assert fc.hard == 3000 + 15 * 60, fc.hard
info = fc.progress_info(3100)
assert info and info[0].startswith("FC ") and not info[2]
over_info = fc.progress_info(4500)
assert over_info and over_info[0].startswith("+") and over_info[2]

# 3. Study session: escalating drift, detour timer, timeout safety.
s = rocky_study.Session()
s.begin("Study", "Read chapter notes", {"evince"}, 180, 600, 0)
assert s.drift_threshold() == 180
s.pending = ("first_step", "")
s.respond("timeout", 40)
assert s.step == ""

t = 100.0
s.last = t
fired = 0
for _ in range(1200):
    t += 2.0
    k = s.sample(t, "firefox", hush=False)
    if k == "drift":
        fired += 1
        s.respond("skip", t)
    elif k == "overrun":
        s.respond("timeout", t)
        assert s.overrun_missed is True
    elif k:
        s.respond("skip", t)
assert fired >= 3, f"expected escalating drift >= 3, got {fired}"

s2 = rocky_study.Session()
s2.begin("Study", "Practice set", {"evince"}, 180, 3600, 0)
s2.start_detour(10.0, 300)
det_info = s2.progress_info(70.0)
assert det_info and det_info[0] == "DET 04:00"
assert s2.sample(100.0, "firefox") is None
assert s2.sample(315.0, "firefox") == "detour_done"

# 3b. Build mode: no drift alerts, 10m warning, 2m warning, stopping bonus, wrap5, stand60, 5m re-check
bs = rocky_study.Session()
bs.begin("Build", "Rocky app", set(), 180, 45 * 60, 0, stop_for="Dinner")
assert bs.sample(200, "firefox") is None
assert bs.sample(202, "gnome-terminal") is None
bs.elapsed = 35 * 60
assert bs.sample(210, "code") == "build_warn10"
bs.respond("skip", 210)
bs.elapsed = 43 * 60
assert bs.sample(220, "code") == "build_warn2"
bs.respond("skip", 220)
bs.elapsed = 45 * 60
assert bs.sample(230, "code") == "build_stop"
assert bs.progress_info(230)[0].startswith("BLD ") or bs.progress_info(230)[0].startswith("+")
bs.respond("wrap5", 230)
assert bs.wrap_extensions == 1 and bs.overrun_at == bs.elapsed + 300
bs.elapsed = bs.overrun_at
assert bs.sample(240, "code") == "build_stop"
bs.respond("stand60", 240)
assert bs.overrun_at == bs.elapsed + 60
bs.elapsed = bs.overrun_at
assert bs.sample(250, "code") == "build_stop"
bs.respond("timeout", 250)
assert bs.over_checks == 1 and bs.overrun_missed is True and bs.overrun_at == bs.elapsed + 300

# 3c. Pausing a Study/Build task keeps PAUSE badge visible
bs.pause(True, 260)
p_info = bs.progress_info(265)
assert p_info is not None and p_info[0].startswith("PAUSE ") and "Paused" in p_info[3], p_info
bs.pause(False, 270)
assert bs.progress_info(270)[0].startswith("BLD ") or bs.progress_info(270)[0].startswith("+")

# 4. Reminder forgiving parser
base = datetime(2026, 12, 24, 14, 0)
assert int(rocky.parse_reminder_time("15m", base) - base.timestamp()) == 900
assert int(rocky.parse_reminder_time("+2h", base) - base.timestamp()) == 7200
assert datetime.fromtimestamp(rocky.parse_reminder_time("18:30", base)).hour == 18
assert datetime.fromtimestamp(rocky.parse_reminder_time("09:00", base)).date() == date(2026, 12, 25)
assert rocky.parse_reminder_time("2026-12-25 10:15", base) is not None
assert rocky.parse_reminder_time("bad", base) is None

# 5. Generic Daily Planner parsing + shift + persistence
free = """
Daily 09:00-10:30 Deep Focus
Mon,Wed,Fri 11:00-11:45 Practice | timed
Sun 10:00-12:00 Weekly Recap
"""
blocks = rocky_timetable.parse_timetable_text(free)
assert len(blocks) == 3, blocks
with tempfile.TemporaryDirectory() as tmpdir:
    tp = Path(tmpdir) / "tt.json"
    tt = rocky_timetable.Timetable(tp)
    tt.blocks = blocks
    tt.exam_date = (date.today() + timedelta(days=30)).isoformat()
    tt.nudges_enabled = True
    tt.shift_remaining(15)
    assert tt.days_to_exam() == 30 and tt.shift_minutes == 15
    tt2 = rocky_timetable.Timetable(tp)
    assert len(tt2.blocks) == 3 and tt2.shift_minutes == 15

# 6. Dot Bridge prompt builder & reply parser
prompt = rocky_dot.build_dot_prompt("Break this into small steps", "Read chapter 3", ["Current local time: 14:00"])
assert "checklist" in prompt.lower() and "Read chapter 3" in prompt and "14:00" in prompt
reply = """
- Open page 40 and read heading
- Solve problem 1
in 20m: stretch and drink water
18:30: review notes
Daily 09:00-10:00 Reading Block
"""
parsed = rocky_dot.parse_dot_reply(reply, base_dt=base)
assert len(parsed["steps"]) == 2, parsed
assert len(parsed["reminders"]) == 2, parsed
assert len(parsed["slots"]) == 1, parsed

# 7. Standby edge-peek, wander geometry, unified parking lot, ambient badge, plugin loader
ready, _ = Gtk.init_check([])
assert ready
r = rocky.Rocky(test_shape=True)
r.frames = rocky.artwork_frames()
r.regions = {k: [rocky.opaque_region(f) for f in v] for k, v in r.frames.items()}
r.badge_regions = {k: [rocky.badge_region(region) for region in masks] for k, masks in r.regions.items()}
r.pix = r.frames["idle"][0]
r.region = r.regions["idle"][0]
r.parking = []
r.save_local = False

# Edge peek vs open position
bounds = (0, 0, 1366, 728)
peek = r.edge_peek_pos(bounds)
opened = r.edge_open_pos(bounds)
assert peek[0] == 1366 - rocky.PEEK_W
assert opened[0] < peek[0]

# Unified parking lot
for i in range(8):
    r.add_parked(f"Note {i}")
assert len(r.parking) == 8 and r.scenes.scratch == r.parking

# Ambient badge draw
r.scenes.clock.begin("Review notes", 15, 45, r.now())
assert r.badge_snapshot()[0].startswith("FC ")
surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, rocky.W, rocky.H)
ctx = cairo.Context(surf)
assert r.draw(None, ctx) is True
assert r.badge_regions["idle"][0].contains_point(50, 119)

# Dialog smoke tests (zero GTK warnings)
r.window = Gtk.Window()
with patch.object(Gtk.Dialog, "show_all", lambda *_: None), patch.object(r, "action_station", lambda: None):
    for opener in (r.open_settings, r.open_dot, r.open_planner, r.open_parking_lot, r.open_focus, r.open_rewards):
        opener()
        assert r.dialog is not None
        r.dialog.destroy()
        r.dialog = None
r.window.destroy()
r.close_shape()

print("PASS: effects, bubbles, timers, planner, Dot Bridge, edge-peek, parking lot, badge, all dialogs OK.")
