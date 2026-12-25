"""Usable points & personal rewards shop for Rocky (local-only)."""
from __future__ import annotations

DEFAULT_REWARDS = [
    {"id": "break15", "label": "15-min guilt-free break", "cost": 1, "action": "break15"},
    {"id": "build15", "label": "+15m Build / Tinker time", "cost": 2, "action": "build15"},
    {"id": "cameo", "label": "Summon a character cameo", "cost": 2, "action": "cameo"},
    {"id": "custom_treat", "label": "20-min fun break (YouTube / game / snack)", "cost": 3, "action": "note"},
]


def ensure_rewards_state(owner) -> None:
    if not hasattr(owner, "points_balance"):
        owner.points_balance = 0
    if not hasattr(owner, "points_spent"):
        owner.points_spent = 0
    if not hasattr(owner, "rewards_list"):
        owner.rewards_list = [dict(r) for r in DEFAULT_REWARDS]


def open_rewards_dialog(owner) -> None:
    from gi.repository import GLib, Gtk

    ensure_rewards_state(owner)
    if owner.dialog:
        owner.dialog.present()
        return

    GLib.idle_add(lambda: (owner.action_station(), False)[1])
    d = owner.dialog = Gtk.Dialog(title="Rocky · Spend Your Points", transient_for=owner.window)
    d.set_position(Gtk.WindowPosition.CENTER)
    d.set_default_size(500, 400)
    d.add_button("Close", Gtk.ResponseType.CLOSE)

    root = d.get_content_area()
    root.set_border_width(12)
    root.set_spacing(8)

    bal_lbl = Gtk.Label(xalign=0, wrap=True)
    root.pack_start(bal_lbl, False, False, 0)

    scroll = Gtk.ScrolledWindow()
    scroll.set_min_content_height(180)
    lst = Gtk.ListBox()
    lst.set_selection_mode(Gtk.SelectionMode.NONE)
    scroll.add(lst)
    root.pack_start(scroll, True, True, 0)

    status = Gtk.Label(xalign=0, wrap=True)
    root.pack_start(status, False, False, 0)

    # Add custom real-life reward row
    add_box = Gtk.Box(spacing=6)
    name_entry = Gtk.Entry(placeholder_text="Add your own treat (e.g. Movie, Chai, Gaming 30m)", max_length=100)
    cost_spin = Gtk.SpinButton.new_with_range(1, 50, 1)
    cost_spin.set_value(3)
    add_btn = Gtk.Button(label="Add")
    add_box.pack_start(name_entry, True, True, 0)
    add_box.pack_start(cost_spin, False, False, 0)
    add_box.pack_start(add_btn, False, False, 0)
    root.pack_start(add_box, False, False, 0)

    def unit_info():
        factor, label = owner.theme_score()
        return factor, label

    def refresh():
        factor, unit = unit_info()
        shown = owner.points_balance * factor
        spent = owner.points_spent * factor
        bal_lbl.set_markup(
            f"<b>Available:</b> {shown} {unit}  <small>(spent: {spent} {unit})</small>\n"
            f"<small>Earn +1 win ({factor} {unit}) by finishing a timer round, Study/Build block, or lecture.</small>"
        )
        for child in lst.get_children():
            lst.remove(child)
        for idx, item in enumerate(owner.rewards_list):
            row = Gtk.Box(spacing=8)
            row.set_border_width(5)
            cost_wins = max(1, int(item.get("cost", 1)))
            lbl = Gtk.Label(label=f"{item['label']} — {cost_wins * factor} {unit}", xalign=0, wrap=True)
            redeem = Gtk.Button(label="Redeem")
            redeem.set_sensitive(owner.points_balance >= cost_wins)
            redeem.connect("clicked", lambda _w, it=item: do_redeem(it))
            row.pack_start(lbl, True, True, 0)
            row.pack_start(redeem, False, False, 0)
            if item.get("action") == "note":
                rm = Gtk.Button(label="×")
                rm.connect("clicked", lambda _w, i=idx: (owner.rewards_list.pop(i), owner.save_prefs(), refresh()))
                row.pack_start(rm, False, False, 0)
            lst.add(row)
        lst.show_all()

    def do_redeem(item):
        cost = max(1, int(item.get("cost", 1)))
        if owner.points_balance < cost:
            return
        owner.points_balance -= cost
        owner.points_spent += cost
        owner.save_prefs()
        act = item.get("action", "note")
        if act == "break15":
            owner.pomo.phase = "long"
            owner.pomo.status = "running"
            owner.pomo.remaining = 15 * 60
            owner.pomo.deadline = owner.now() + 15 * 60
            if not owner.focus_source:
                owner.focus_source = GLib.timeout_add(400, owner.tick_focus)
            owner.update_badge(True)
            status.set_text("Redeemed! 15-min guilt-free break started.")
        elif act == "build15":
            if owner.study.state.active and owner.study.state.mode == "Build":
                owner.study.state.planned += 15 * 60
                owner.study.state.overrun_at = owner.study.state.planned
                owner.study.state.overrun_missed = False
                owner.update_badge()
                status.set_text("Redeemed! Added +15m to your active Build session.")
            else:
                owner.study.start_quick("Free Build time", "", 15, mode="Build")
                status.set_text("Redeemed! Started a 15-min Build session.")
        elif act == "cameo":
            keys = list(owner.scenes.cameos)
            pick = keys[owner.points_spent % len(keys)] if keys else None
            if pick:
                owner.scenes.preview(pick)
            status.set_text("Redeemed! Incoming cameo.")
        else:
            owner.scenes.bubble("Reward!", f"Enjoy: {item['label']}", duration=10)
            status.set_text(f"Redeemed: {item['label']}. Go enjoy it guilt-free!")
        refresh()

    def do_add(*_):
        txt = name_entry.get_text().strip()
        if not txt:
            return
        owner.rewards_list.append({
            "id": f"custom_{len(owner.rewards_list)}_{abs(hash(txt)) % 9999}",
            "label": txt,
            "cost": cost_spin.get_value_as_int(),
            "action": "note",
        })
        name_entry.set_text("")
        owner.save_prefs()
        refresh()

    name_entry.connect("activate", do_add)
    add_btn.connect("clicked", do_add)
    refresh()

    def on_response(_d, _resp):
        owner.dialog = None
        d.destroy()
        owner.restore_perch()

    d.connect("response", on_response)
    d.show_all()
