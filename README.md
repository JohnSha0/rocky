# Rocky Desktop

A lightweight, local-only desktop companion for Linux/X11 (XFCE/Xubuntu) that helps you stay aware of time, start tasks gently, avoid getting lost in long stretches, and keep notes without leaving your screen.

---

## Why Rocky?
* **Time slips by quietly.** Rocky keeps a small visual timer pill (with a color-shifting progress bar) visible on your desktop and offers gentle periodic clock popups across workspaces.
* **Starting feels heavy.** Quick **5-minute start** buttons lower the barrier to opening a task, and **Build / Tinker** mode helps you wrap up cleanly with a 10m warning, 2m bookmark prompt, 60s stand-up reset, and bonus points for stopping on time.
* **Most productivity apps invade your privacy.** Rocky stays strictly local: no screenshots, no keylogging, no browsing history, no cloud accounts, and no automatic message sending.

---

## Key Features
* **Shaped X11 Sprite (no compositor required):** Uses the X11 Shape extension so Rocky floats cleanly on uncomposited XFCE/X11 desktops with click-through transparency.
* **Quiet Right-Edge Standby:** Tucks mostly off the right edge of your screen when idle (only a small peek tab visible). Hover to wake it, or let it slide out for alerts and popups.
* **Follows Across Workspaces & Fullscreen Options:** Stays reachable when you switch workspaces, and lets you choose fullscreen behavior (*Stay tucked on right edge*, *Always stay visible*, or *Hide completely*).
* **Playful Free-Roam Mode:** Drag and drop Rocky anywhere on screen to let it roam near window edges — hover to shoo it aside, or right-click **Tuck to right edge (Standby)** anytime.
* **Three Focus Modes (`Focus / Build / Class…`):**
  * **Study:** Checks only the active window's `WM_CLASS` against apps you pick. Includes gentle escalating drift check-ins and a **`5 min detour`** timer instead of permanent allowlisting.
  * **Build / Tinker:** For coding/making sessions with no drift nagging — gives honest countdowns, wrap-up prompts, a 60-second stand-up reset, and a **+2 stopping bonus** when you save a stopping line and step away on time.
  * **Class:** Quiet timer only, silent by default.
* **Pomodoro, Points & Rewards Shop:** Earn theme-matched points (`drachmas`, `house points`, or `sessions`) for finishing rounds and tasks, then redeem them in **Spend points…** for 15-min breaks, `+15m` Build time, cameo celebrations, or your own custom rewards.
* **Ask Dot for Help (Manual Bridge):** Build a ready-to-copy prompt with opt-in local context, paste it into your own ChatGPT/Dot link, then paste the reply back so Rocky can extract steps, reminders, and daily schedule slots locally.
* **Daily Planner, Notes & Forgiving Reminders:** Import CSV/TSV/Markdown/JSON/plain-text schedules with `+15m`/`+30m` catch-up shifting, keep a shared Notes / Parking lot, and set reminders with quick chips (`+10m`, `+30m`, `+1h`, `18:30`, or `YYYY-MM-DD HH:MM`).
* **Local Customization Loader:** Optional personal add-ons live in `~/.config/rocky-desktop/custom/*.py` (completely outside the shared repo) and load automatically if they expose `register(app)`.
* **Character Cameos & Original Sounds:** 8 themed vector effects rendered smoothly in Cairo, with optional locally generated audio cues.

---

## How to Run (Linux / X11)

### Requirements
* Linux with X11 (tested on Xubuntu/XFCE)
* Python 3 with GTK 3 / PyGObject / Cairo bindings (`python3-gi`, `python3-gi-cairo`, `gir1.2-gtk-3.0`)
* `xprop` and `xdotool` (for window handle & geometry queries)
* Optional: `paplay` or `pw-play` (for sound effects)

### Start Rocky
```bash
/usr/bin/python3 rocky.py
```

### Run Checks
```bash
/usr/bin/python3 rocky.py --self-test
/usr/bin/python3 test_motion.py
/usr/bin/python3 test_features.py
/usr/bin/python3 rocky.py --verify-shape
```

### Quick Guide
* **Hover right edge:** Wake Rocky from quiet standby.
* **Click timer pill:** Jump straight to the active timer or focus session.
* **Drag Rocky anywhere:** Switch into playful free-roam mode.
* **Right-click Rocky:** Open Timer, Quick 5-min start, Build cap, Time now, Ask Dot, Planner, Notes, Reminders, Rewards, and **Settings & Customize…**.

---

## Privacy & Local Storage
* Rocky reads only the active window handle, `WM_CLASS`, and X11 state/type properties to position itself and run optional app-class hints (it checks a window title only if you explicitly enable title hints for supported document viewers/editors — never browsers, mail, or messaging apps).
* Nothing is uploaded or sent automatically.
* Settings, notes, and schedules are stored only if you enable local saving (under `~/.config/rocky-desktop/` with `0600` permissions).
* Customizations live outside this repository in `~/.config/rocky-desktop/custom/`, keeping the base app clean and shareable.
