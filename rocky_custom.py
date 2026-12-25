"""Safe loader for optional local customizations in ~/.config/rocky-desktop/custom/."""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

CUSTOM_DIR = Path.home() / ".config" / "rocky-desktop" / "custom"


def discover_custom(custom_dir: Path = CUSTOM_DIR) -> list[dict]:
    """Return metadata dicts for available local customization files."""
    if not custom_dir.is_dir():
        return []
    found = []
    for path in sorted(custom_dir.glob("*.py")):
        if path.name.startswith("_"):
            continue
        found.append({
            "id": path.stem,
            "name": path.stem.replace("_", " ").title(),
            "path": path,
            "description": "",
        })
    return found


def load_custom_plugins(app, disabled: set[str] | None = None, custom_dir: Path = CUSTOM_DIR) -> list[dict]:
    """Load enabled local customizations. Errors never crash the base app."""
    disabled = set(disabled or ())
    loaded: list[dict] = []
    app.plugin_menu_items = []
    app.plugin_planner_tabs = []
    app.plugin_next_item_fn = None
    app.plugin_dot_context_fn = None
    app.plugin_time_note_fn = None
    app.active_plugin_on_done = None
    app.plugins_info = []

    if not custom_dir.is_dir():
        return loaded

    for entry in discover_custom(custom_dir):
        pid = entry["id"]
        info = {**entry, "enabled": pid not in disabled, "loaded": False, "error": ""}
        if pid in disabled:
            app.plugins_info.append(info)
            continue
        try:
            spec = importlib.util.spec_from_file_location(f"rocky_custom_{pid}", str(entry["path"]))
            if not spec or not spec.loader:
                continue
            mod = importlib.util.module_from_spec(spec)
            sys.modules[spec.name] = mod
            spec.loader.exec_module(mod)
            meta = getattr(mod, "PLUGIN_META", {}) or {}
            info["name"] = str(meta.get("name") or info["name"])
            info["description"] = str(meta.get("description") or "")
            reg = getattr(mod, "register", None)
            if callable(reg):
                reg(app)
            info["loaded"] = True
            loaded.append(info)
        except Exception as exc:
            info["error"] = str(exc)[:180]
        app.plugins_info.append(info)
    return loaded
