"""Dot Bridge: prepare context for Dot (manual send) and parse replies back into Rocky."""
from __future__ import annotations

from datetime import datetime, timedelta
import re

DEFAULT_DOT_URL = "https://chatgpt.com"

PROMPT_TEMPLATES = {
    "Plan my next 30 minutes": (
        "Help me plan the next 30 minutes in 3 short, realistic steps. "
        "Keep each step small enough to start right away."
    ),
    "Break this into small steps": (
        "Break this down into a short numbered checklist of small, concrete steps. "
        "Start with one step I can finish in 2 minutes."
    ),
    "I'm stuck — help me restart": (
        "I'm feeling stuck getting started. Give me one tiny first move and a quick tip to restart without overthinking."
    ),
    "Sort out my notes": (
        "Organize these notes into a short list of actions and anything that can wait until later."
    ),
    "Review my schedule": (
        "Look at what I have planned today and suggest the simplest order to tackle it, including one short break."
    ),
    "Custom question": "",
}


def build_dot_prompt(template_name: str, question: str, context_parts: list[str]) -> str:
    lead = PROMPT_TEMPLATES.get(template_name, "").strip()
    q = (question or "").strip()
    sections = []
    if lead:
        sections.append(lead)
    if q:
        sections.append(q)
    ctx = [p.strip() for p in context_parts if p and p.strip()]
    if ctx:
        sections.append("Context:\n" + "\n".join(ctx))
    return "\n\n".join(sections)[:3500]


def parse_dot_reply(text: str, base_dt: datetime | None = None) -> dict:
    """Locally extract checklist steps, reminders, and schedule slots from Dot's reply."""
    raw = (text or "").strip()
    if not raw:
        return {"steps": [], "reminders": [], "slots": [], "summary": ""}
    ref = base_dt or datetime.now()
    steps: list[str] = []
    reminders: list[tuple[float, str]] = []
    slots: list[str] = []

    bullet_re = re.compile(r"^\s*(?:[-*•]\s+|\d{1,2}[.)]\s+|\[[ xX]\]\s+)(.+?)\s*$")
    rem_in_re = re.compile(r"(?:remind(?:\s+me)?\s+)?in\s+(\d{1,3})\s*(m|min|mins|minutes?|h|hr|hrs|hours?)[:\s-]+(.+)", re.I)
    rem_at_re = re.compile(r"^(?:remind(?:\s+me)?\s+(?:at\s+)?)?(\d{1,2}:\d{2})\s*[:\-–—]\s*(.+)$", re.I)
    slot_re = re.compile(r"^\s*(?:(?:daily|mon|tue|wed|thu|fri|sat|sun|weekdays?|weekends?|[\w,/-]+)\s+)?\d{1,2}:\d{2}\s*(?:am|pm)?\s*(?:-|–|—|to)\s*\d{1,2}:\d{2}\s*(?:am|pm)?\s+.+$", re.I)

    for line in raw.splitlines():
        clean = line.strip()
        if not clean:
            continue
        m_bullet = bullet_re.match(clean)
        body = m_bullet.group(1).strip() if m_bullet else clean

        if slot_re.match(body):
            slots.append(body[:200])
            continue

        m_in = rem_in_re.search(body)
        if m_in:
            val = int(m_in.group(1))
            delta = timedelta(hours=val) if m_in.group(2)[0].lower() == "h" else timedelta(minutes=val)
            note = m_in.group(3).strip()[:180]
            if note:
                reminders.append(((ref + delta).timestamp(), note))
                continue

        m_at = rem_at_re.match(body)
        if m_at:
            h, mn = (int(x) for x in m_at.group(1).split(":"))
            if 0 <= h <= 23 and 0 <= mn <= 59:
                cand = ref.replace(hour=h, minute=mn, second=0, microsecond=0)
                if cand <= ref:
                    cand += timedelta(days=1)
                reminders.append((cand.timestamp(), m_at.group(2).strip()[:180]))
                continue

        if m_bullet and len(body) <= 200:
            steps.append(body)

    # Fallback summary line for bubble display
    non_empty = [ln.strip() for ln in raw.splitlines() if ln.strip()]
    summary = " ".join(non_empty[:2])[:220]
    return {
        "steps": list(dict.fromkeys(steps))[:12],
        "reminders": reminders[:10],
        "slots": slots[:10],
        "summary": summary,
    }


def open_dot_bridge(owner) -> None:
    """Two-tab beginner-friendly bridge: Ask Dot (copy prompt) + Use Dot's Reply (import locally)."""
    from gi.repository import Gdk, Gio, GLib, Gtk
    from rocky_timetable import parse_timetable_text

    if getattr(owner, "dialog", None):
        owner.dialog.present()
        return

    GLib.idle_add(lambda: (owner.action_station(), False)[1])
    d = owner.dialog = Gtk.Dialog(title="Rocky · Dot Bridge", transient_for=owner.window)
    d.set_position(Gtk.WindowPosition.CENTER)
    d.set_default_size(600, 470)
    d.add_button("Close", Gtk.ResponseType.CLOSE)

    root = d.get_content_area()
    root.set_border_width(10)
    root.set_spacing(8)

    intro = Gtk.Label(
        label="Rocky never sends anything automatically. Copy a smart prompt to Dot, then paste Dot's answer back to load steps, reminders, or time blocks.",
        xalign=0, wrap=True,
    )
    root.pack_start(intro, False, False, 0)

    tabs = Gtk.Notebook()
    root.pack_start(tabs, True, True, 0)

    # --- TAB 1: Ask Dot ---
    ask_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=7)
    ask_box.set_border_width(10)
    tabs.append_page(ask_box, Gtk.Label(label="1. Ask Dot"))

    tpl_combo = Gtk.ComboBoxText()
    for name in PROMPT_TEMPLATES:
        tpl_combo.append_text(name)
    tpl_combo.set_active(0)
    ask_box.pack_start(tpl_combo, False, False, 0)

    q_entry = Gtk.Entry(placeholder_text="Add a quick question or note (optional)…", max_length=1500)
    ask_box.pack_start(q_entry, False, False, 0)

    ctx_row = Gtk.FlowBox()
    ctx_row.set_selection_mode(Gtk.SelectionMode.NONE)
    ctx_row.set_max_children_per_line(4)
    chk_task = Gtk.CheckButton(label="Current task")
    chk_task.set_active(bool(owner.active_task()))
    chk_time = Gtk.CheckButton(label="Current time & timer")
    chk_time.set_active(True)
    chk_notes = Gtk.CheckButton(label="Parked notes")
    chk_notes.set_active(False)
    chk_plan = Gtk.CheckButton(label="Today's plan")
    chk_plan.set_active(bool(getattr(owner, "plugin_dot_context_fn", None)))
    for c in (chk_task, chk_time, chk_notes, chk_plan):
        ctx_row.add(c)
    ask_box.pack_start(ctx_row, False, False, 0)

    p_scroll = Gtk.ScrolledWindow()
    p_scroll.set_min_content_height(155)
    p_view = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR)
    p_buf = p_view.get_buffer()
    p_scroll.add(p_view)
    ask_box.pack_start(p_scroll, True, True, 0)

    ask_btns = Gtk.Box(spacing=6)
    copy_btn = Gtk.Button(label="Copy prompt")
    open_btn = Gtk.Button(label="Open Dot in browser")
    ask_status = Gtk.Label(xalign=0, wrap=True)
    ask_btns.pack_start(copy_btn, False, False, 0)
    ask_btns.pack_start(open_btn, False, False, 0)
    ask_btns.pack_start(ask_status, True, True, 0)
    ask_box.pack_start(ask_btns, False, False, 0)

    def collect_context():
        parts = []
        if chk_task.get_active() and owner.active_task():
            parts.append("Current task: " + owner.active_task())
        if chk_time.get_active():
            parts.append("Current local time: " + datetime.now().strftime("%H:%M (%a %d %b)"))
            snap = owner.badge_snapshot()
            if snap:
                parts.append("Active timer: " + snap[0])
        if chk_notes.get_active() and owner.parking:
            parts.append("Parked notes: " + "; ".join(owner.parking[-8:]))
        if chk_plan.get_active():
            fn = getattr(owner, "plugin_dot_context_fn", None)
            if callable(fn):
                extra = fn()
                if extra:
                    parts.append(str(extra))
            cur_blk, nxt_blk = owner.timetable.current_and_next()
            if cur_blk:
                parts.append(f"Current slot: {cur_blk['subject']}")
            elif nxt_blk:
                parts.append(f"Next slot: {nxt_blk['subject']}")
        return parts

    def rebuild_prompt(*_):
        p_buf.set_text(build_dot_prompt(tpl_combo.get_active_text(), q_entry.get_text(), collect_context()))

    for w in (tpl_combo,):
        w.connect("changed", rebuild_prompt)
    q_entry.connect("changed", rebuild_prompt)
    for c in (chk_task, chk_time, chk_notes, chk_plan):
        c.connect("toggled", rebuild_prompt)
    rebuild_prompt()

    def do_copy(*_):
        txt = p_buf.get_text(*p_buf.get_bounds(), True).strip()
        if txt:
            clip = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
            clip.set_text(txt, -1)
            clip.store()
            ask_status.set_text("Copied! Paste it into Dot.")

    def do_open(*_):
        url = (getattr(owner, "dot_url", "") or DEFAULT_DOT_URL).strip()
        if not url.startswith(("https://", "http://")):
            url = DEFAULT_DOT_URL
        try:
            Gio.AppInfo.launch_default_for_uri(url, None)
            ask_status.set_text("Opened in your browser.")
        except Exception:
            ask_status.set_text("Couldn't open browser. Copy the prompt instead.")

    copy_btn.connect("clicked", do_copy)
    open_btn.connect("clicked", do_open)

    # --- TAB 2: Use Dot's Reply ---
    use_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=7)
    use_box.set_border_width(10)
    tabs.append_page(use_box, Gtk.Label(label="2. Bring reply back"))

    top_row = Gtk.Box(spacing=6)
    top_row.pack_start(Gtk.Label(label="Paste Dot's reply below — Rocky will spot steps, reminders, or time slots:", xalign=0, wrap=True), True, True, 0)
    paste_btn = Gtk.Button(label="Paste clipboard")
    top_row.pack_end(paste_btn, False, False, 0)
    use_box.pack_start(top_row, False, False, 0)

    r_scroll = Gtk.ScrolledWindow()
    r_scroll.set_min_content_height(135)
    r_view = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR)
    r_buf = r_view.get_buffer()
    r_scroll.add(r_view)
    use_box.pack_start(r_scroll, True, True, 0)

    preview_lbl = Gtk.Label(label="Nothing pasted yet.", xalign=0, wrap=True)
    use_box.pack_start(preview_lbl, False, False, 0)

    apply_row = Gtk.FlowBox()
    apply_row.set_selection_mode(Gtk.SelectionMode.NONE)
    apply_row.set_max_children_per_line(3)
    btn_steps = Gtk.Button(label="Use first step")
    btn_park = Gtk.Button(label="Save steps to Notes")
    btn_rem = Gtk.Button(label="Add reminders")
    btn_slots = Gtk.Button(label="Add time slots")
    btn_pin = Gtk.Button(label="Pop up as tip")
    for b in (btn_steps, btn_park, btn_rem, btn_slots, btn_pin):
        b.set_sensitive(False)
        apply_row.add(b)
    use_box.pack_start(apply_row, False, False, 0)

    use_status = Gtk.Label(xalign=0, wrap=True)
    use_box.pack_start(use_status, False, False, 0)
    parsed_state = [{"steps": [], "reminders": [], "slots": [], "summary": ""}]

    def update_preview(*_):
        txt = r_buf.get_text(*r_buf.get_bounds(), True)
        res = parse_dot_reply(txt)
        parsed_state[0] = res
        parts = []
        if res["steps"]:
            parts.append(f"{len(res['steps'])} step(s)")
        if res["reminders"]:
            parts.append(f"{len(res['reminders'])} reminder(s)")
        if res["slots"]:
            parts.append(f"{len(res['slots'])} time slot(s)")
        if parts:
            preview_lbl.set_text("Found: " + ", ".join(parts) + ".")
        elif res["summary"]:
            preview_lbl.set_text("No list detected — you can still pop it up as a tip.")
        else:
            preview_lbl.set_text("Nothing pasted yet.")
        btn_steps.set_sensitive(bool(res["steps"]))
        btn_park.set_sensitive(bool(res["steps"]))
        btn_rem.set_sensitive(bool(res["reminders"]))
        btn_slots.set_sensitive(bool(res["slots"]))
        btn_pin.set_sensitive(bool(res["summary"]))

    r_buf.connect("changed", update_preview)

    def do_paste(*_):
        clip = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
        val = clip.wait_for_text()
        if val:
            r_buf.set_text(val[:6000])
            update_preview()
        else:
            use_status.set_text("Clipboard is empty.")

    def apply_first(*_):
        steps = parsed_state[0]["steps"]
        if not steps:
            return
        owner.focus_task = steps[0]
        if owner.study.state.active:
            owner.study.state.step = steps[0]
        use_status.set_text(f"Next step set: {steps[0]}")
        owner.say_hi()

    def apply_park(*_):
        steps = parsed_state[0]["steps"]
        for s in steps:
            owner.add_parked(s)
        use_status.set_text(f"Saved {len(steps)} step(s) into Notes / Parking lot.")

    def apply_rem(*_):
        rems = parsed_state[0]["reminders"]
        for when, note in rems:
            owner.reminders.append((when, note, False))
        owner.reminders.sort(key=lambda item: item[0])
        if rems and not owner.reminder_source:
            owner.reminder_source = GLib.timeout_add_seconds(5, owner.tick_reminders)
        use_status.set_text(f"Added {len(rems)} reminder(s).")

    def apply_slots(*_):
        blocks = parse_timetable_text("\n".join(parsed_state[0]["slots"]))
        if blocks:
            existing_ids = {b["id"] for b in owner.timetable.blocks}
            added = [b for b in blocks if b["id"] not in existing_ids]
            owner.timetable.blocks.extend(added)
            owner.timetable.save()
            use_status.set_text(f"Added {len(added)} daily time slot(s).")
        else:
            use_status.set_text("Couldn't convert those lines into time slots.")

    def apply_pin(*_):
        msg = parsed_state[0]["summary"]
        if msg:
            owner.reveal_for_alert()
            owner.scenes.bubble("Dot Tip", msg, duration=18)
            use_status.set_text("Popped up on Rocky!")

    paste_btn.connect("clicked", do_paste)
    btn_steps.connect("clicked", apply_first)
    btn_park.connect("clicked", apply_park)
    btn_rem.connect("clicked", apply_rem)
    btn_slots.connect("clicked", apply_slots)
    btn_pin.connect("clicked", apply_pin)

    def on_response(_d, _resp):
        owner.dialog = None
        d.destroy()
        owner.restore_perch()

    d.connect("response", on_response)
    d.show_all()
