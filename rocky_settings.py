"""Beginner-friendly Settings & Customization dialog for Rocky."""
from __future__ import annotations

from pathlib import Path


def open_settings_dialog(owner) -> None:
    from gi.repository import Gio, GLib, Gtk
    from rocky_custom import CUSTOM_DIR
    from rocky_dot import DEFAULT_DOT_URL

    if owner.dialog:
        owner.dialog.present()
        return

    GLib.idle_add(lambda: (owner.action_station(), False)[1])
    d = owner.dialog = Gtk.Dialog(title="Rocky · Settings & Customize", transient_for=owner.window)
    d.set_position(Gtk.WindowPosition.CENTER)
    d.set_default_size(560, 460)
    d.add_button("Done", Gtk.ResponseType.CLOSE)

    root = d.get_content_area()
    root.set_border_width(10)
    root.set_spacing(8)

    tabs = Gtk.Notebook()
    root.pack_start(tabs, True, True, 0)

    def persist():
        owner.save_prefs()
        owner.apply_workspace_mode()
        owner.update_badge()

    # --- TAB 1: Look & Behavior ---
    look = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    look.set_border_width(12)
    tabs.append_page(look, Gtk.Label(label="Look & Behavior"))

    row_t = Gtk.Box(spacing=8)
    row_t.pack_start(Gtk.Label(label="Theme:", xalign=0), False, False, 0)
    theme_combo = Gtk.ComboBoxText()
    themes = list(owner.themes_list())
    for name in themes:
        theme_combo.append_text(name)
    theme_combo.set_active(themes.index(owner.theme_name) if owner.theme_name in themes else 0)
    theme_combo.connect("changed", lambda w: (setattr(owner, "theme_name", w.get_active_text()), persist()))
    row_t.pack_start(theme_combo, False, False, 0)
    look.pack_start(row_t, False, False, 0)

    chk_edge = Gtk.CheckButton(label="Tuck quietly to the right edge when idle (Standby mode)")
    chk_edge.set_active(owner.standby_edge)
    chk_edge.connect("toggled", lambda w: (setattr(owner, "standby_edge", w.get_active()), owner.set_free_roam(not w.get_active()), persist()))
    look.pack_start(chk_edge, False, False, 0)

    tuck_row = Gtk.Box(spacing=8)
    tuck_row.pack_start(Gtk.Label(label="Auto-tuck after being idle for (seconds):", xalign=0), False, False, 0)
    tuck_spin = Gtk.SpinButton.new_with_range(5, 120, 5)
    tuck_spin.set_value(owner.auto_tuck_sec)
    tuck_spin.connect("value-changed", lambda w: (setattr(owner, "auto_tuck_sec", w.get_value_as_int()), persist()))
    tuck_row.pack_start(tuck_spin, False, False, 0)
    look.pack_start(tuck_row, False, False, 0)

    chk_ws = Gtk.CheckButton(label="Follow me across workspaces (so alerts always reach me)")
    chk_ws.set_active(owner.follow_workspaces)
    chk_ws.connect("toggled", lambda w: (setattr(owner, "follow_workspaces", w.get_active()), persist()))
    look.pack_start(chk_ws, False, False, 0)

    fs_row = Gtk.Box(spacing=8)
    fs_row.pack_start(Gtk.Label(label="When an app is fullscreen:", xalign=0), False, False, 0)
    fs_combo = Gtk.ComboBoxText()
    fs_opts = [("Stay tucked on right edge", "edge"), ("Always stay visible", "show"), ("Hide completely", "hide")]
    fs_idx = 0
    for idx, (lbl, key) in enumerate(fs_opts):
        fs_combo.append_text(lbl)
        if owner.fullscreen_mode == key:
            fs_idx = idx
    fs_combo.set_active(fs_idx)
    fs_combo.connect("changed", lambda w: (setattr(owner, "fullscreen_mode", fs_opts[max(0, w.get_active())][1]), persist()))
    fs_row.pack_start(fs_combo, False, False, 0)
    look.pack_start(fs_row, False, False, 0)

    chk_wander = Gtk.CheckButton(label="When dragged free, playfully wander near my active window")
    chk_wander.set_active(owner.wander_enabled)
    chk_wander.connect("toggled", lambda w: (setattr(owner, "wander_enabled", w.get_active()), persist()))
    look.pack_start(chk_wander, False, False, 0)

    chk_calm = Gtk.CheckButton(label="Stay calm during active focus (don't wave on alt-tab)")
    chk_calm.set_active(owner.calm_focus)
    chk_calm.connect("toggled", lambda w: (setattr(owner, "calm_focus", w.get_active()), persist()))
    look.pack_start(chk_calm, False, False, 0)

    chk_motion = Gtk.CheckButton(label="Pause all walking/waving animations")
    chk_motion.set_active(owner.paused_motion)
    chk_motion.connect("toggled", lambda w: (setattr(owner, "paused_motion", w.get_active()), owner.pose("idle"), persist()))
    look.pack_start(chk_motion, False, False, 0)

    chk_playful = Gtk.CheckButton(label="Show character cameos & animated bubbles")
    chk_playful.set_active(owner.scenes.playful)
    chk_playful.connect("toggled", lambda w: owner.scenes.set_playful(w))
    look.pack_start(chk_playful, False, False, 0)

    # --- TAB 2: Time & Alerts ---
    alerts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    alerts.set_border_width(12)
    tabs.append_page(alerts, Gtk.Label(label="Time & Alerts"))

    pop_row = Gtk.Box(spacing=8)
    pop_row.pack_start(Gtk.Label(label="Clock popup every:", xalign=0), False, False, 0)
    pop_combo = Gtk.ComboBoxText()
    pop_opts = [("Off", 0), ("15 min", 15), ("30 min", 30), ("45 min", 45), ("60 min", 60)]
    active_idx = 0
    for idx, (lbl, mins) in enumerate(pop_opts):
        pop_combo.append_text(lbl)
        if owner.time_popup_min == mins:
            active_idx = idx
    pop_combo.set_active(active_idx)
    def set_pop(w):
        i = w.get_active()
        if 0 <= i < len(pop_opts):
            owner.time_popup_min = pop_opts[i][1]
            owner.reset_time_popup_clock()
            persist()
    pop_combo.connect("changed", set_pop)
    pop_row.pack_start(pop_combo, False, False, 0)
    alerts.pack_start(pop_row, False, False, 0)

    chk_notify = Gtk.CheckButton(label="Desktop notifications when a timer finishes")
    chk_notify.set_active(owner.notify_phase)
    chk_notify.connect("toggled", lambda w: (setattr(owner, "notify_phase", w.get_active()), persist()))
    alerts.pack_start(chk_notify, False, False, 0)

    chk_pomo_snd = Gtk.CheckButton(label="Timer sounds (start, halfway & finish)")
    chk_pomo_snd.set_active(owner.chime_phase)
    chk_pomo_snd.connect("toggled", lambda w: (owner.set_sound(w), persist()))
    alerts.pack_start(chk_pomo_snd, False, False, 0)

    chk_half = Gtk.CheckButton(label="Gentle halfway chime during focus blocks")
    chk_half.set_active(owner.halfway_chime)
    chk_half.connect("toggled", lambda w: (setattr(owner, "halfway_chime", w.get_active()), persist()))
    alerts.pack_start(chk_half, False, False, 0)

    chk_rocky_snd = Gtk.CheckButton(label="Rocky / cameo sound effects")
    chk_rocky_snd.set_active(owner.scenes.sound)
    chk_rocky_snd.connect("toggled", lambda w: owner.scenes.set_sound(w))
    alerts.pack_start(chk_rocky_snd, False, False, 0)

    grid = Gtk.Grid(column_spacing=10, row_spacing=4)
    grid.set_margin_top(8)
    spins = {}
    for col, (phase, title) in enumerate((("focus", "Focus (min)"), ("short", "Short break"), ("long", "Long break"))):
        grid.attach(Gtk.Label(label=title, xalign=0), col, 0, 1, 1)
        sp = Gtk.SpinButton.new_with_range(1, 120, 1)
        sp.set_value(owner.pomo.lengths[phase] // 60)
        grid.attach(sp, col, 1, 1, 1)
        spins[phase] = sp
    apply_len = Gtk.Button(label="Save lengths")
    def save_lens(*_):
        owner.pomo.set_lengths(
            spins["focus"].get_value_as_int(),
            spins["short"].get_value_as_int(),
            spins["long"].get_value_as_int(),
        )
        persist()
    apply_len.connect("clicked", save_lens)
    grid.attach(apply_len, 3, 1, 1, 1)
    alerts.pack_start(grid, False, False, 0)

    # --- TAB 3: Dot & Customizations ---
    extra = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    extra.set_border_width(12)
    tabs.append_page(extra, Gtk.Label(label="Dot & Extras"))

    dot_lbl = Gtk.Label(label="Your Dot / ChatGPT URL (opened only when you click “Open Dot”):", xalign=0, wrap=True)
    extra.pack_start(dot_lbl, False, False, 0)
    dot_entry = Gtk.Entry(placeholder_text=DEFAULT_DOT_URL, max_length=300)
    dot_entry.set_text(getattr(owner, "dot_url", "") or "")
    dot_entry.connect("changed", lambda w: (setattr(owner, "dot_url", w.get_text().strip()), persist()))
    extra.pack_start(dot_entry, False, False, 0)

    chk_save = Gtk.CheckButton(label="Remember my settings & notes on this computer")
    chk_save.set_active(owner.save_local)
    chk_save.connect("toggled", owner.toggle_save_local)
    extra.pack_start(chk_save, False, False, 0)

    priv = Gtk.Label(
        label="Privacy: Everything stays on your computer. Rocky never takes screenshots, reads browsing history, or sends messages automatically.",
        xalign=0, wrap=True,
    )
    extra.pack_start(priv, False, False, 0)

    plug_hdr = Gtk.Label(xalign=0)
    plug_hdr.set_markup("<b>Personal customizations</b> (stored outside the shared app folder):")
    plug_hdr.set_margin_top(6)
    extra.pack_start(plug_hdr, False, False, 0)

    plug_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
    infos = getattr(owner, "plugins_info", [])
    if not infos:
        plug_box.pack_start(Gtk.Label(label="No customizations installed. Add optional .py files in ~/.config/rocky-desktop/custom/.", xalign=0, wrap=True), False, False, 0)
    else:
        for info in infos:
            pid = info["id"]
            cb = Gtk.CheckButton(label=f"{info['name']}" + (f" — {info['description']}" if info["description"] else ""))
            cb.set_active(pid not in owner.disabled_plugins)
            def toggle_plug(w, plug_id=pid):
                if w.get_active():
                    owner.disabled_plugins.discard(plug_id)
                else:
                    owner.disabled_plugins.add(plug_id)
                owner.reload_plugins()
                persist()
            cb.connect("toggled", toggle_plug)
            plug_box.pack_start(cb, False, False, 0)
            if info.get("error"):
                plug_box.pack_start(Gtk.Label(label=f"  Error: {info['error']}", xalign=0, wrap=True), False, False, 0)
    extra.pack_start(plug_box, False, False, 0)

    open_dir = Gtk.Button(label="Open customizations folder")
    def open_custom_dir(*_):
        CUSTOM_DIR.mkdir(parents=True, exist_ok=True)
        try:
            Gio.AppInfo.launch_default_for_uri(CUSTOM_DIR.as_uri(), None)
        except Exception:
            pass
    open_dir.connect("clicked", open_custom_dir)
    extra.pack_start(open_dir, False, False, 0)

    # --- TAB 4: Quick Guide ---
    guide = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    guide.set_border_width(12)
    tabs.append_page(guide, Gtk.Label(label="Quick Guide"))
    tips = [
        ("Hover the right edge", "Rocky hides quietly there on standby and slides out when you hover or an alert arrives."),
        ("Drag Rocky anywhere", "Drops Rocky into playful free-roam mode. It can stroll near windows to keep you aware of time — hover to shoo it away."),
        ("Right-click Rocky", "Open Timer, Time now, Dot Bridge, Focus session, Daily planner, Reminders, Notes, or Settings."),
        ("Click the timer pill", "Jumps straight to your active timer or focus session."),
        ("Tuck to right edge", "Use the right-click menu anytime to send Rocky back to quiet standby."),
    ]
    for title, desc in tips:
        lbl = Gtk.Label(xalign=0, wrap=True)
        lbl.set_markup(f"<b>{GLib.markup_escape_text(title)}:</b> {GLib.markup_escape_text(desc)}")
        guide.pack_start(lbl, False, False, 0)

    def on_response(_d, _resp):
        owner.dialog = None
        d.destroy()
        owner.restore_perch()

    d.connect("response", on_response)
    d.show_all()
