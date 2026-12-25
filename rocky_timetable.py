"""Local-only daily planner, flexible importer, and gentle block nudges."""
from __future__ import annotations

import csv
from datetime import date, datetime, timedelta
import io
import json
import os
from pathlib import Path
import re

CONFIG_DIR = Path.home() / ".config" / "rocky-desktop"
TIMETABLE_FILE = CONFIG_DIR / "timetable.json"

DAY_NAMES = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
DAY_MAP = {
    "mon": 0, "monday": 0,
    "tue": 1, "tues": 1, "tuesday": 1,
    "wed": 2, "wednesday": 2,
    "thu": 3, "thur": 3, "thurs": 3, "thursday": 3,
    "fri": 4, "friday": 4,
    "sat": 5, "saturday": 5,
    "sun": 6, "sunday": 6,
}

SAMPLE_TIMETABLE = """# Paste or edit your daily schedule (CSV, Markdown table, or plain lines).
# Format examples:
#   Daily 09:00-10:30 Deep Focus Block
#   Mon,Wed,Fri 11:00-11:45 Practice & Exercises
#   Tue,Thu 16:00-17:30 Review & Notes
#   Sun 10:00-12:00 Weekly Recap
Daily 09:00-10:30 Deep Focus Block
Daily 11:00-11:45 Practice & Exercises
Mon-Fri 16:00-16:45 Quick Review
"""


def _write_private_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    data = json.dumps(payload, indent=2, ensure_ascii=False)
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(data)
    except Exception:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        raise
    os.replace(tmp, path)


def parse_days(spec: str) -> list[int]:
    """Parse day tokens like 'Daily', 'Mon-Fri', 'Mon,Wed,Fri', 'Weekends'."""
    s = (spec or "").strip().casefold()
    if not s or s in {"daily", "all", "everyday", "every day", "*"}:
        return list(range(7))
    if s in {"weekday", "weekdays", "mon-fri"}:
        return [0, 1, 2, 3, 4]
    if s in {"weekend", "weekends", "sat-sun", "sat,sun"}:
        return [5, 6]
    found: set[int] = set()
    for part in re.split(r"[,;/&\s]+", s):
        if not part:
            continue
        if "-" in part:
            pieces = part.split("-", 1)
            a = DAY_MAP.get(pieces[0].strip())
            b = DAY_MAP.get(pieces[1].strip())
            if a is not None and b is not None:
                if a <= b:
                    found.update(range(a, b + 1))
                else:
                    found.update(range(a, 7))
                    found.update(range(0, b + 1))
                continue
        if part in DAY_MAP:
            found.add(DAY_MAP[part])
    return sorted(found) if found else []


def _to_minutes(hhmm: str) -> int | None:
    m = re.match(r"^\s*(\d{1,2}):(\d{2})\s*(am|pm)?\s*$", hhmm, re.I)
    if not m:
        return None
    h, mn = int(m[1]), int(m[2])
    ampm = (m[3] or "").lower()
    if ampm == "pm" and h < 12:
        h += 12
    elif ampm == "am" and h == 12:
        h = 0
    if not (0 <= h <= 23 and 0 <= mn <= 59):
        return None
    return h * 60 + mn


def format_minutes(total: int) -> str:
    total = max(0, min(23 * 60 + 59, int(total)))
    return f"{total // 60:02d}:{total % 60:02d}"


def _make_block(days: list[int], start: int, end: int, subject: str, note: str = "") -> dict | None:
    subject = re.sub(r"\s+", " ", subject).strip()[:160]
    if not subject or start is None or end is None:
        return None
    if end <= start:
        return None
    dur = end - start
    if dur < 5 or dur > 360:
        return None
    return {
        "id": f"{'-'.join(str(d) for d in days)}_{start:04d}_{end:04d}_{re.sub(r'[^a-z0-9]+', '', subject.lower())[:16]}",
        "days": sorted(set(days)) or list(range(7)),
        "start": start,
        "end": end,
        "subject": subject,
        "note": re.sub(r"\s+", " ", note).strip()[:200],
    }


TIME_RANGE = re.compile(
    r"(\d{1,2}:\d{2}\s*(?:am|pm)?)\s*(?:-|–|—|to)\s*(\d{1,2}:\d{2}\s*(?:am|pm)?)",
    re.I,
)


def parse_timetable_text(text: str) -> list[dict]:
    """Parse JSON, CSV/TSV, Markdown table, or freeform lines into schedule blocks."""
    raw = (text or "").strip()
    if not raw:
        return []
    # JSON list or object with "blocks"
    if raw[0] in "[{":
        try:
            obj = json.loads(raw)
            items = obj.get("blocks", []) if isinstance(obj, dict) else obj
            if isinstance(items, list):
                out = []
                for it in items:
                    if not isinstance(it, dict):
                        continue
                    days = it.get("days")
                    if isinstance(days, str):
                        days = parse_days(days)
                    elif not isinstance(days, list):
                        days = parse_days(str(it.get("day", "Daily")))
                    s = it.get("start")
                    e = it.get("end")
                    sm = s if isinstance(s, int) else _to_minutes(str(s))
                    em = e if isinstance(e, int) else _to_minutes(str(e))
                    blk = _make_block(days or list(range(7)), sm, em, str(it.get("subject", "")), str(it.get("note", "")))
                    if blk:
                        out.append(blk)
                return sorted(out, key=lambda b: (b["start"], b["subject"]))
        except (json.JSONDecodeError, TypeError, ValueError):
            pass

    lines = [ln.strip() for ln in raw.splitlines() if ln.strip() and not ln.strip().startswith("#")]
    blocks: list[dict] = []

    # Markdown table detection
    if any(ln.startswith("|") and ln.endswith("|") for ln in lines):
        for ln in lines:
            if not ln.startswith("|"):
                continue
            cells = [c.strip() for c in ln.strip("|").split("|")]
            if all(re.match(r"^:?-{2,}:?$", c) for c in cells if c):
                continue
            if len(cells) >= 3:
                low = " ".join(cells).casefold()
                if "subject" in low and ("time" in low or "start" in low):
                    continue
                row_text = " ".join(cells)
                tm = TIME_RANGE.search(row_text)
                if tm:
                    sm, em = _to_minutes(tm[1]), _to_minutes(tm[2])
                    days = parse_days(cells[0]) or list(range(7))
                    rest = [c for c in cells if not TIME_RANGE.search(c) and (parse_days(c) == [] or c == cells[-1])]
                    if cells[0] and parse_days(cells[0]) and rest and rest[0] == cells[0]:
                        rest = rest[1:]
                    subj = rest[0] if rest else ""
                    note = rest[1] if len(rest) > 1 else ""
                    blk = _make_block(days, sm, em, subj, note)
                    if blk:
                        blocks.append(blk)
                    continue
                if len(cells) >= 4:
                    sm, em = _to_minutes(cells[1]), _to_minutes(cells[2])
                    if sm is not None and em is not None:
                        days = parse_days(cells[0]) or list(range(7))
                        note = cells[4] if len(cells) > 4 else ""
                        blk = _make_block(days, sm, em, cells[3], note)
                        if blk:
                            blocks.append(blk)
        if blocks:
            return sorted(blocks, key=lambda b: (b["start"], b["subject"]))

    # CSV / TSV check (require tabular structure rather than comma-separated day names like Mon,Wed,Fri)
    def _looks_tabular(ln: str) -> bool:
        if "\t" in ln:
            return True
        if "," not in ln:
            return False
        tm = TIME_RANGE.search(ln)
        if tm:
            before = ln[:tm.start()].strip()
            after = ln[tm.end():].strip()
            # "Mon,Wed,Fri 11:00-11:45 Subject" has commas only in the day list.
            if "," not in after and parse_days(before):
                return False
        return True

    if any(_looks_tabular(ln) for ln in lines[:3]):
        delim = "\t" if any("\t" in ln for ln in lines[:3]) else ","
        reader = csv.reader(io.StringIO("\n".join(lines)), delimiter=delim)
        for row in reader:
            cells = [c.strip() for c in row]
            if not any(cells):
                continue
            low = " ".join(cells).casefold()
            if ("subject" in low or "topic" in low) and ("start" in low or "time" in low):
                continue
            if len(cells) >= 4:
                sm, em = _to_minutes(cells[1]), _to_minutes(cells[2])
                if sm is not None and em is not None:
                    days = parse_days(cells[0]) or list(range(7))
                    note = cells[4] if len(cells) > 4 else ""
                    blk = _make_block(days, sm, em, cells[3], note)
                    if blk:
                        blocks.append(blk)
                    continue
            if len(cells) >= 2:
                joined = " ".join(cells)
                tm = TIME_RANGE.search(joined)
                if tm:
                    sm, em = _to_minutes(tm[1]), _to_minutes(tm[2])
                    days = parse_days(cells[0]) or list(range(7))
                    subject_cells = [c for i, c in enumerate(cells)
                                     if not TIME_RANGE.search(c) and not (i == 0 and parse_days(c))]
                    if subject_cells:
                        blk = _make_block(days, sm, em, subject_cells[0], " · ".join(subject_cells[1:]))
                        if blk:
                            blocks.append(blk)
        if blocks:
            return sorted(blocks, key=lambda b: (b["start"], b["subject"]))

    # Freeform line parsing: "[Days] HH:MM-HH:MM Subject [| note]"
    current_days = list(range(7))
    for ln in lines:
        ln = re.sub(r"^[-*•]\s+", "", ln).strip()
        # Standalone day header line, e.g. "Monday:" or "Weekdays"
        hdr = ln.rstrip(":")
        tm = TIME_RANGE.search(ln)
        if not tm:
            parsed_hdr = parse_days(hdr)
            if parsed_hdr:
                current_days = parsed_hdr
            continue
        before = ln[:tm.start()].strip(" ,:-–—|")
        after = ln[tm.end():].strip(" ,:-–—|")
        days = parse_days(before) if before else current_days
        if not days:
            days = current_days
            after = (before + " " + after).strip() if after else before
        note = ""
        if "|" in after:
            after, note = (x.strip() for x in after.split("|", 1))
        sm, em = _to_minutes(tm[1]), _to_minutes(tm[2])
        blk = _make_block(days, sm, em, after, note)
        if blk:
            blocks.append(blk)

    # Deduplicate by id while preserving order
    seen = set()
    unique = []
    for b in sorted(blocks, key=lambda item: (item["start"], item["subject"])):
        if b["id"] not in seen:
            seen.add(b["id"])
            unique.append(b)
    return unique


def suggested_first_step(subject: str) -> str:
    low = subject.casefold()
    if any(k in low for k in ("pyq", "question", "problem", "practice", "numerical")):
        return f"Open 1 question from {subject} and read what it gives you."
    if any(k in low for k in ("mock", "test")):
        return f"Open {subject}, clear your desk, and start question 1."
    if any(k in low for k in ("revise", "revision", "formula", "flashcard", "recap")):
        return f"Pick 1 page/formula from {subject} and write it from memory."
    if any(k in low for k in ("video", "lecture", "watch")):
        return f"Open the {subject} lecture at 1.0x and jot down the heading."
    return f"Open your {subject} notes and read just the first heading."


class Timetable:
    """In-memory + optional local-file NET timetable with shift/catch-up support."""

    def __init__(self, path: Path = TIMETABLE_FILE):
        self.path = path
        self.blocks: list[dict] = []
        self.exam_date: str = ""  # YYYY-MM-DD
        self.nudges_enabled: bool = False
        self.today_iso: str = date.today().isoformat()
        self.done_ids: set[str] = set()
        self.skipped_ids: set[str] = set()
        self.nudged_ids: set[str] = set()
        self.shift_minutes: int = 0
        self.completed_minutes_today: int = 0
        self.load()

    def _roll_day(self, today: date | None = None) -> None:
        iso = (today or date.today()).isoformat()
        if iso != self.today_iso:
            self.today_iso = iso
            self.done_ids.clear()
            self.skipped_ids.clear()
            self.nudged_ids.clear()
            self.shift_minutes = 0
            self.completed_minutes_today = 0

    def load(self) -> None:
        if not self.path.is_file():
            return
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return
        if not isinstance(data, dict):
            return
        raw_blocks = data.get("blocks", [])
        if isinstance(raw_blocks, list):
            self.blocks = [b for b in raw_blocks if isinstance(b, dict) and "start" in b and "end" in b and "subject" in b]
        self.exam_date = str(data.get("exam_date", ""))[:10]
        self.nudges_enabled = bool(data.get("nudges_enabled", False))
        saved_day = str(data.get("today_iso", ""))
        today_iso = date.today().isoformat()
        if saved_day == today_iso:
            self.today_iso = saved_day
            self.done_ids = set(data.get("done_ids", []))
            self.skipped_ids = set(data.get("skipped_ids", []))
            self.nudged_ids = set(data.get("nudged_ids", []))
            self.shift_minutes = int(data.get("shift_minutes", 0) or 0)
            self.completed_minutes_today = int(data.get("completed_minutes_today", 0) or 0)
        else:
            self.today_iso = today_iso

    def save(self) -> None:
        try:
            _write_private_json(
                self.path,
                {
                    "blocks": self.blocks,
                    "exam_date": self.exam_date,
                    "nudges_enabled": self.nudges_enabled,
                    "today_iso": self.today_iso,
                    "done_ids": sorted(self.done_ids),
                    "skipped_ids": sorted(self.skipped_ids),
                    "nudged_ids": sorted(self.nudged_ids),
                    "shift_minutes": self.shift_minutes,
                    "completed_minutes_today": self.completed_minutes_today,
                },
            )
        except OSError:
            pass

    def clear_saved(self) -> None:
        self.blocks = []
        self.exam_date = ""
        self.nudges_enabled = False
        self.done_ids.clear()
        self.skipped_ids.clear()
        self.nudged_ids.clear()
        self.shift_minutes = 0
        self.completed_minutes_today = 0
        try:
            self.path.unlink(missing_ok=True)
        except OSError:
            pass

    def days_to_exam(self, today: date | None = None) -> int | None:
        if not self.exam_date:
            return None
        try:
            target = datetime.strptime(self.exam_date, "%Y-%m-%d").date()
        except ValueError:
            return None
        return (target - (today or date.today())).days

    def today_blocks(self, now_dt: datetime | None = None) -> list[dict]:
        dt = now_dt or datetime.now()
        self._roll_day(dt.date())
        wd = dt.weekday()
        out = []
        for b in self.blocks:
            days = b.get("days") or list(range(7))
            if wd not in days:
                continue
            bid = b["id"]
            shifted_start = b["start"] + (0 if bid in self.done_ids or bid in self.skipped_ids else self.shift_minutes)
            shifted_end = b["end"] + (0 if bid in self.done_ids or bid in self.skipped_ids else self.shift_minutes)
            out.append({
                **b,
                "eff_start": max(0, min(23 * 60 + 59, shifted_start)),
                "eff_end": max(1, min(24 * 60, shifted_end)),
                "duration": max(5, b["end"] - b["start"]),
                "status": "done" if bid in self.done_ids else ("skipped" if bid in self.skipped_ids else "open"),
            })
        return sorted(out, key=lambda item: (item["eff_start"], item["subject"]))

    def shift_remaining(self, minutes: int, now_dt: datetime | None = None) -> None:
        self._roll_day((now_dt or datetime.now()).date())
        self.shift_minutes = max(0, min(360, self.shift_minutes + int(minutes)))
        self.save()

    def mark_done(self, block_id: str, duration_min: int = 0) -> None:
        self._roll_day()
        if block_id not in self.done_ids:
            self.done_ids.add(block_id)
            self.skipped_ids.discard(block_id)
            if duration_min > 0:
                self.completed_minutes_today += int(duration_min)
            self.save()

    def mark_skipped(self, block_id: str) -> None:
        self._roll_day()
        self.skipped_ids.add(block_id)
        self.done_ids.discard(block_id)
        self.save()

    def current_and_next(self, now_dt: datetime | None = None) -> tuple[dict | None, dict | None]:
        dt = now_dt or datetime.now()
        now_min = dt.hour * 60 + dt.minute
        today = self.today_blocks(dt)
        open_blocks = [b for b in today if b["status"] == "open"]
        current = next((b for b in open_blocks if b["eff_start"] <= now_min < b["eff_end"]), None)
        if current:
            nxt = next((b for b in open_blocks if b["eff_start"] >= current["eff_end"] and b["id"] != current["id"]), None)
            return current, nxt
        nxt = next((b for b in open_blocks if b["eff_start"] >= now_min), None)
        return None, nxt

    def check_due_nudge(self, now_dt: datetime | None = None) -> dict | None:
        if not self.nudges_enabled:
            return None
        dt = now_dt or datetime.now()
        now_min = dt.hour * 60 + dt.minute
        for b in self.today_blocks(dt):
            if b["status"] != "open" or b["id"] in self.nudged_ids:
                continue
            if b["eff_start"] <= now_min <= b["eff_start"] + 10:
                self.nudged_ids.add(b["id"])
                self.save()
                return b
        return None

    def export_text(self) -> str:
        lines = []
        for b in self.blocks:
            days = b.get("days") or list(range(7))
            if days == list(range(7)):
                dlabel = "Daily"
            elif days == [0, 1, 2, 3, 4]:
                dlabel = "Mon-Fri"
            elif days == [5, 6]:
                dlabel = "Sat,Sun"
            else:
                dlabel = ",".join(DAY_NAMES[d] for d in days if 0 <= d < 7)
            line = f"{dlabel} {format_minutes(b['start'])}-{format_minutes(b['end'])} {b['subject']}"
            if b.get("note"):
                line += f" | {b['note']}"
            lines.append(line)
        return "\n".join(lines)


def open_timetable_dialog(owner, tab_name: str | None = None) -> None:
    """Open Rocky's generic Daily Planner (plus any tabs added by user customizations)."""
    from gi.repository import GLib, Gtk

    tt: Timetable = owner.timetable
    if owner.dialog:
        owner.dialog.present()
        return
    GLib.idle_add(lambda: (owner.action_station(), False)[1])
    d = owner.dialog = Gtk.Dialog(title="Rocky · Daily Planner", transient_for=owner.window)
    d.set_position(Gtk.WindowPosition.CENTER)
    d.set_default_size(680, 520)
    d.add_button("Close", Gtk.ResponseType.CLOSE)

    content = d.get_content_area()
    content.set_border_width(10)
    content.set_spacing(8)

    header = Gtk.Label(xalign=0, wrap=True)
    content.pack_start(header, False, False, 0)

    tabs = Gtk.Notebook()
    content.pack_start(tabs, True, True, 0)

    def update_header():
        parts = ["<b>Daily Planner</b>"]
        days_left = tt.days_to_exam()
        if days_left is not None:
            if days_left > 0:
                parts.append(f"{days_left} days to target date ({tt.exam_date})")
            elif days_left == 0:
                parts.append("Target date is today")
        if tt.completed_minutes_today:
            parts.append(f"{tt.completed_minutes_today}m logged today")
        if tt.shift_minutes:
            parts.append(f"shifted +{tt.shift_minutes}m")
        header.set_markup("  ·  ".join(parts))

    # --- Optional user customization tabs appear first when installed ---
    tab_indices: dict[str, int] = {}
    for label, builder in getattr(owner, "plugin_planner_tabs", []):
        try:
            widget = builder(d, owner)
            if widget is not None:
                tab_indices[label] = tabs.append_page(widget, Gtk.Label(label=label))
        except Exception:
            pass

    # --- Core generic tab: Today & Daily Slots ---
    daily_tab = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    daily_tab.set_border_width(10)
    tab_indices["Daily Slots"] = tabs.append_page(daily_tab, Gtk.Label(label="Daily Slots"))

    quick_row = Gtk.Box(spacing=6)
    shift15 = Gtk.Button(label="Running late: +15m")
    shift30 = Gtk.Button(label="+30m")
    reset_shift = Gtk.Button(label="Reset shift")
    nudges_chk = Gtk.CheckButton(label="Remind when a slot starts")
    nudges_chk.set_active(tt.nudges_enabled)
    quick_row.pack_start(shift15, False, False, 0)
    quick_row.pack_start(shift30, False, False, 0)
    quick_row.pack_start(reset_shift, False, False, 0)
    quick_row.pack_end(nudges_chk, False, False, 0)
    daily_tab.pack_start(quick_row, False, False, 0)

    scroll = Gtk.ScrolledWindow()
    scroll.set_min_content_height(180)
    lst = Gtk.ListBox()
    lst.set_selection_mode(Gtk.SelectionMode.NONE)
    scroll.add(lst)
    daily_tab.pack_start(scroll, True, True, 0)

    def start_block(blk, override_min=None):
        dur = override_min or blk["duration"]
        step = suggested_first_step(blk["subject"])
        owner.focus_task = blk["subject"]
        owner.active_timetable_block = blk["id"]
        owner.active_plugin_on_done = None
        owner.dialog = None
        d.destroy()
        owner.study.start_quick(blk["subject"], step, dur)

    def refresh_daily():
        update_header()
        for child in lst.get_children():
            lst.remove(child)
        now_dt = datetime.now()
        now_min = now_dt.hour * 60 + now_dt.minute
        blocks = tt.today_blocks(now_dt)
        if not blocks:
            lst.add(Gtk.Label(
                label="No daily slots added yet. Open the “Edit / Import” tab to add your schedule.",
                xalign=0, wrap=True,
            ))
        else:
            for b in blocks:
                row = Gtk.Box(spacing=8)
                row.set_border_width(5)
                when = f"{format_minutes(b['eff_start'])}–{format_minutes(b['eff_end'])}"
                tag = "● NOW  " if (b["status"] == "open" and b["eff_start"] <= now_min < b["eff_end"]) else ""
                lbl = Gtk.Label(xalign=0, wrap=True)
                sub = GLib.markup_escape_text(b["subject"])
                note_txt = f"\n<small>{GLib.markup_escape_text(b['note'])}</small>" if b.get("note") else ""
                if b["status"] == "done":
                    lbl.set_markup(f"<s>{when} · {sub} ({b['duration']}m)</s>{note_txt}")
                elif b["status"] == "skipped":
                    lbl.set_markup(f"<span alpha='60%'>{when} · {sub} ({b['duration']}m)</span>{note_txt}")
                else:
                    lbl.set_markup(f"<b>{tag}{when}</b> · {sub} ({b['duration']}m){note_txt}")
                row.pack_start(lbl, True, True, 0)
                if b["status"] == "open":
                    b5 = Gtk.Button(label="5m")
                    b5.connect("clicked", lambda _w, blk=b: start_block(blk, 5))
                    go = Gtk.Button(label="Start")
                    go.connect("clicked", lambda _w, blk=b: start_block(blk, None))
                    done = Gtk.Button(label="Done")
                    done.connect("clicked", lambda _w, bid=b["id"], dur=b["duration"]: (tt.mark_done(bid, dur), refresh_daily()))
                    skip = Gtk.Button(label="Skip")
                    skip.connect("clicked", lambda _w, bid=b["id"]: (tt.mark_skipped(bid), refresh_daily()))
                    for btn in (b5, go, done, skip):
                        row.pack_start(btn, False, False, 0)
                lst.add(row)
        lst.show_all()

    shift15.connect("clicked", lambda *_: (tt.shift_remaining(15), refresh_daily()))
    shift30.connect("clicked", lambda *_: (tt.shift_remaining(30), refresh_daily()))
    reset_shift.connect("clicked", lambda *_: (setattr(tt, "shift_minutes", 0), tt.save(), refresh_daily()))
    nudges_chk.connect("toggled", lambda w: (setattr(tt, "nudges_enabled", w.get_active()), tt.save()))

    # --- Generic Edit / Import tab ---
    edit_tab = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    edit_tab.set_border_width(10)
    tab_indices["Edit / Import"] = tabs.append_page(edit_tab, Gtk.Label(label="Edit / Import"))

    date_row = Gtk.Box(spacing=8)
    date_row.pack_start(Gtk.Label(label="Target date (optional, YYYY-MM-DD):", xalign=0), False, False, 0)
    exam_entry = Gtk.Entry(placeholder_text="2027-06-15", max_length=10)
    exam_entry.set_text(tt.exam_date)
    date_row.pack_start(exam_entry, False, False, 0)
    edit_tab.pack_start(date_row, False, False, 0)

    tip = Gtk.Label(
        label="Paste CSV, Markdown table, JSON, or lines like “Mon-Fri 09:00-10:30 Focus Block”. Everything stays local on your computer.",
        xalign=0, wrap=True,
    )
    edit_tab.pack_start(tip, False, False, 0)

    tscroll = Gtk.ScrolledWindow()
    tscroll.set_min_content_height(150)
    view = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR)
    buf = view.get_buffer()
    buf.set_text(tt.export_text() or SAMPLE_TIMETABLE)
    tscroll.add(view)
    edit_tab.pack_start(tscroll, True, True, 0)

    btn_row = Gtk.Box(spacing=6)
    open_btn = Gtk.Button(label="Open file…")
    sample_btn = Gtk.Button(label="Load sample")
    clear_btn = Gtk.Button(label="Clear slots")
    save_btn = Gtk.Button(label="Save schedule")
    btn_row.pack_start(open_btn, False, False, 0)
    btn_row.pack_start(sample_btn, False, False, 0)
    btn_row.pack_start(clear_btn, False, False, 0)
    btn_row.pack_end(save_btn, False, False, 0)
    edit_tab.pack_start(btn_row, False, False, 0)

    status = Gtk.Label(xalign=0, wrap=True)
    edit_tab.pack_start(status, False, False, 0)

    def load_file(*_):
        fc = Gtk.FileChooserDialog(title="Open schedule file", parent=d, action=Gtk.FileChooserAction.OPEN)
        fc.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Open", Gtk.ResponseType.OK)
        if fc.run() == Gtk.ResponseType.OK:
            try:
                text = Path(fc.get_filename()).read_text(encoding="utf-8", errors="replace")[:50000]
                buf.set_text(text)
                status.set_text(f"Loaded {len(parse_timetable_text(text))} slot(s). Click “Save schedule”.")
            except OSError as exc:
                status.set_text(f"Could not read file: {exc}")
        fc.destroy()

    def save_plan(*_):
        parsed = parse_timetable_text(buf.get_text(*buf.get_bounds(), True))
        edate = exam_entry.get_text().strip()
        if edate:
            try:
                datetime.strptime(edate, "%Y-%m-%d")
            except ValueError:
                status.set_text("Target date should be YYYY-MM-DD (or leave blank).")
                return
        if not parsed:
            status.set_text("Couldn't find any time slots. Try: Daily 09:00-10:30 Focus Block")
            return
        tt.blocks = parsed
        tt.exam_date = edate
        tt.save()
        status.set_text(f"Saved {len(parsed)} daily slot(s) locally.")
        refresh_daily()
        tabs.set_current_page(tab_indices["Daily Slots"])

    open_btn.connect("clicked", load_file)
    sample_btn.connect("clicked", lambda *_: (buf.set_text(SAMPLE_TIMETABLE), status.set_text("Sample loaded.")))
    clear_btn.connect("clicked", lambda *_: (tt.clear_saved(), buf.set_text(""), exam_entry.set_text(""), refresh_daily(), status.set_text("Daily slots cleared.")))
    save_btn.connect("clicked", save_plan)

    def on_response(_d, _resp):
        owner.dialog = None
        d.destroy()
        owner.restore_perch()

    d.connect("response", on_response)
    refresh_daily()
    d.show_all()
    if tab_name and tab_name in tab_indices:
        tabs.set_current_page(tab_indices[tab_name])
