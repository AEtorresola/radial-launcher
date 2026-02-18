#!/usr/bin/env python3
"""
Radial Menu Launcher - A vim-style radial quick launcher for Linux.
Works on Wayland compositors including COSMIC.

Usage:
    python radial_launcher.py [--config CONFIG_PATH]
    python radial_launcher.py --validate
"""

import argparse
import math
import subprocess
import json
import sys
from pathlib import Path
from dataclasses import dataclass
from typing import Optional

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
from gi.repository import Gtk, Gdk, GLib


DIRECTION_ANGLES = {
    "h": 180,
    "j": 270,
    "k": 90,
    "l": 0,
    "kh": 135,
    "kl": 45,
    "jh": 225,
    "jl": 315,
}

CONFLICT_COMBOS = [
    frozenset(["h", "l"]),
    frozenset(["j", "k"]),
]


@dataclass
class MenuItem:
    label: str
    command: str
    icon: str = "applications-other"
    submenu: Optional[dict] = None
    run_in_terminal: bool = False


class KeyState:
    def __init__(self):
        self.pressed_keys = []
        self.conflict_detected = False
        self.first_release_time: Optional[float] = None
        self.last_combo: Optional[str] = None

    def press(self, key: str):
        if key not in self.pressed_keys:
            self.pressed_keys.append(key)
        self.first_release_time = None
        self.last_combo = None
        self._check_conflict()

    def release(self, key: str):
        if key in self.pressed_keys:
            if self.first_release_time is None:
                import time

                self.first_release_time = time.monotonic()
            if self.last_combo is None:
                if len(self.pressed_keys) == 2:
                    self.last_combo = self.get_combo()
                elif len(self.pressed_keys) == 1:
                    self.last_combo = self.pressed_keys[0]
            self.pressed_keys.remove(key)

    def is_all_released(self) -> bool:
        return len(self.pressed_keys) == 0

    def can_execute(self) -> bool:
        import time

        if self.first_release_time is None:
            return False
        if not self.is_all_released():
            return False
        return time.monotonic() - self.first_release_time < 0.15

    def get_combo(self) -> Optional[str]:
        if len(self.pressed_keys) == 1:
            return self.pressed_keys[0]
        elif len(self.pressed_keys) == 2:
            keys_set = frozenset(self.pressed_keys)
            combo_map = {
                frozenset({"l", "k"}): "kl",
                frozenset({"l", "j"}): "jl",
                frozenset({"h", "k"}): "kh",
                frozenset({"h", "j"}): "jh",
            }
            return combo_map.get(keys_set)
        return None

    def _check_conflict(self):
        keys_set = frozenset(self.pressed_keys)
        for conflict in CONFLICT_COMBOS:
            if conflict.issubset(keys_set):
                self.conflict_detected = True
                return
        if len(self.pressed_keys) > 2:
            self.conflict_detected = True

    def reset(self):
        self.pressed_keys.clear()
        self.conflict_detected = False
        self.first_release_time = None


DEFAULT_CONFIG = {
    "terminal": "alacritty",
    "items": {
        "k": {"label": "Firefox", "command": "firefox", "icon": "web-browser"},
        "j": {"label": "Obsidian", "command": "obsidian", "icon": "document-edit"},
        "l": {"label": "Files", "command": "dolphin", "icon": "folder"},
        "kl": {
            "label": "Classes",
            "command": "dolphin ~/classes/2025",
            "icon": "folder",
        },
        "jl": {
            "label": "Htop",
            "command": "htop",
            "icon": "utilities-terminal",
            "run_in_terminal": True,
        },
        "h": {"label": "Projects", "command": "dolphin ~/projects", "icon": "folder"},
        "kh": {
            "label": "Terminal",
            "command": "",
            "icon": "utilities-terminal",
            "run_in_terminal": True,
        },
        "jh": {
            "label": "YT History",
            "command": "firefox --new-tab https://www.youtube.com/feed/history",
            "icon": "web-browser",
        },
    },
    "appearance": {
        "radius": 150,
        "item_size": 80,
        "opacity": 0.95,
    },
}


class RadialButton(Gtk.Button):
    def __init__(
        self, item: MenuItem, key: str, angle: float, radius: float, size: float
    ):
        super().__init__()
        self.item = item
        self.key = key
        self.angle = angle
        self.radius = radius
        self.size = size

        self.set_size_request(int(size), int(size))

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        box.set_halign(Gtk.Align.CENTER)
        box.set_valign(Gtk.Align.CENTER)

        icon = Gtk.Image.new_from_icon_name(item.icon)
        icon.set_pixel_size(32)
        box.append(icon)

        label = Gtk.Label(label=item.label)
        label.add_css_class("caption")
        box.append(label)

        key_label = Gtk.Label(label=f"[{key}]")
        key_label.add_css_class("caption-heading")
        key_label.add_css_class("dimmed")
        box.append(key_label)

        self.set_child(box)
        self.add_css_class("circular")
        self.add_css_class("radial-button")

        self.connect("clicked", self._on_clicked)

    def _on_clicked(self, _button):
        self.activate()

    def calculate_position(self, center_x: float, center_y: float) -> tuple:
        rad = math.radians(self.angle)
        x = center_x + self.radius * math.cos(rad)
        y = center_y - self.radius * math.sin(rad)
        return (x - self.size / 2, y - self.size / 2)

    def set_highlighted(self, highlighted: bool):
        if highlighted:
            self.add_css_class("suggested-action")
        else:
            self.remove_css_class("suggested-action")


class RadialMenuWindow(Gtk.ApplicationWindow):
    def __init__(self, app, config: dict, parent_item: MenuItem = None, level: int = 0):
        super().__init__(application=app)
        self.config = config
        self.parent_item = parent_item
        self.level = level
        self.buttons: dict[str, RadialButton] = {}
        self.key_state = KeyState()
        self.current_highlight: Optional[str] = None
        self.terminal = config.get(
            "terminal", DEFAULT_CONFIG.get("terminal", "alacritty")
        )

        appearance = config.get("appearance", DEFAULT_CONFIG["appearance"])
        self.radius = appearance.get("radius", 150)
        self.item_size = appearance.get("item_size", 80)
        opacity = appearance.get("opacity", 0.95)

        self.set_decorated(False)
        self.set_resizable(False)
        self.add_css_class("osd")
        self.add_css_class("radial-menu")

        key_controller = Gtk.EventControllerKey()
        key_controller.connect("key-pressed", self._on_key_pressed)
        key_controller.connect("key-released", self._on_key_released)
        key_controller.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        self.add_controller(key_controller)

        focus_controller = Gtk.EventControllerFocus()
        focus_controller.connect("leave", self._on_focus_leave)
        self.add_controller(focus_controller)

        self._build_ui()
        self.set_opacity(opacity)

    def _build_ui(self):
        items = self.config.get("items", DEFAULT_CONFIG["items"])

        self.overlay = Gtk.Overlay()
        self.set_child(self.overlay)

        self.fixed = Gtk.Fixed()
        self.overlay.set_child(self.fixed)

        size = int((self.radius + self.item_size) * 2 + 40)
        self.set_default_size(size, size)

        center_x = size / 2
        center_y = size / 2

        for key, item_data in items.items():
            if key in DIRECTION_ANGLES:
                item = MenuItem(
                    label=item_data.get("label", key.upper()),
                    command=item_data.get("command", ""),
                    icon=item_data.get("icon", "application-x-executable"),
                    submenu=item_data.get("submenu"),
                    run_in_terminal=item_data.get("run_in_terminal", False),
                )

                button = RadialButton(
                    item=item,
                    key=key,
                    angle=DIRECTION_ANGLES[key],
                    radius=self.radius,
                    size=self.item_size,
                )

                button.connect("activate", self._on_button_activated)
                self.buttons[key] = button

                x, y = button.calculate_position(center_x, center_y)
                self.fixed.put(button, int(x), int(y))

        if self.parent_item:
            center_label = Gtk.Label(label=self.parent_item.label)
            center_label.add_css_class("title-4")
            self.fixed.put(center_label, int(center_x - 50), int(center_y - 10))

    def _on_key_pressed(self, controller, keyval, keycode, state):
        key = Gdk.keyval_name(keyval).lower()

        if keyval == Gdk.KEY_Escape:
            self._close_all()
            return True

        if key in ["h", "j", "k", "l"]:
            self.key_state.press(key)
            self._update_highlight()
            return True

        return False

    def _on_key_released(self, controller, keyval, keycode, state):
        key = Gdk.keyval_name(keyval).lower()

        if key in ["h", "j", "k", "l"]:
            was_held = key in self.key_state.pressed_keys
            self.key_state.release(key)

            if was_held and self.key_state.is_all_released():
                if self.key_state.can_execute():
                    combo = self.key_state.last_combo
                    if combo and combo in self.buttons:
                        self.buttons[combo].emit("clicked")

            self._clear_highlight()

    def _update_highlight(self):
        self._clear_highlight()

        if self.key_state.conflict_detected:
            return

        combo = self.key_state.get_combo()
        if combo and combo in self.buttons:
            self.buttons[combo].set_highlighted(True)
            self.current_highlight = combo
        elif len(self.key_state.pressed_keys) == 1:
            key = self.key_state.pressed_keys[0]
            if key in self.buttons:
                self.buttons[key].set_highlighted(True)
                self.current_highlight = key

    def _clear_highlight(self):
        if self.current_highlight and self.current_highlight in self.buttons:
            self.buttons[self.current_highlight].set_highlighted(False)
        self.current_highlight = None

    def _resolve_activation(self):
        if self.key_state.conflict_detected:
            return

        combo = self.key_state.get_combo()
        if combo and combo in self.buttons:
            button = self.buttons[combo]
            button.emit("clicked")
        elif len(self.key_state.pressed_keys) == 1:
            key = self.key_state.pressed_keys[0]
            if key in self.buttons:
                button = self.buttons[key]
                button.emit("clicked")

    def _on_button_activated(self, button: RadialButton):
        item = button.item

        if item.submenu:
            submenu_config = {
                "items": item.submenu,
                "appearance": self.config.get(
                    "appearance", DEFAULT_CONFIG["appearance"]
                ),
            }
            self.hide()
            submenu_window = RadialMenuWindow(
                self.get_application(),
                submenu_config,
                parent_item=item,
                level=self.level + 1,
            )
            submenu_window.present()
        else:
            self._launch_command(item.command, item.run_in_terminal)

    def _launch_command(self, command: str, run_in_terminal: bool = False):
        if not command:
            command = self.terminal

        try:
            if run_in_terminal:
                full_command = f"{self.terminal} -e sh -c '{command}; exec sh'"
            else:
                full_command = command
            subprocess.Popen(full_command, shell=True, start_new_session=True)
        except Exception as e:
            print(f"Failed to launch: {e}", file=sys.stderr)
        self._close_all()

    def _close_all(self):
        app = self.get_application()
        for window in list(app.get_windows()):
            window.close()

    def _on_focus_leave(self, controller):
        GLib.timeout_add(100, self._check_close)

    def _check_close(self):
        if not self.is_active() and not self.is_focus():
            self._close_all()
        return False


class RadialMenuApp(Gtk.Application):
    def __init__(self, config: dict):
        super().__init__(application_id="io.github.radial-launcher")
        self.config = config

    def do_activate(self):
        win = RadialMenuWindow(self, self.config)
        win.present()


def load_config(config_path: Optional[str] = None) -> dict:
    if config_path:
        path = Path(config_path)
    else:
        config_home = Path.home() / ".config" / "radial-launcher"
        path = config_home / "config.json"

    if path.exists():
        try:
            with open(path) as f:
                return json.load(f)
        except (json.JSONDecodeError, IOError) as e:
            print(f"Warning: Could not load config from {path}: {e}", file=sys.stderr)
            print("Using default configuration.", file=sys.stderr)

    return DEFAULT_CONFIG


def main():
    parser = argparse.ArgumentParser(description="Radial Menu Launcher")
    parser.add_argument("--config", "-c", help="Path to config file", default=None)
    parser.add_argument("--validate", "-v", action="store_true", help="Validate config")
    args = parser.parse_args()

    if args.validate:
        config = load_config(args.config)
        items = config.get("items", {})
        if not items:
            print("Error: No items defined", file=sys.stderr)
            sys.exit(1)
        if len(items) > 8:
            print("Error: Maximum 8 items allowed", file=sys.stderr)
            sys.exit(1)
        print("Config is valid.")
        sys.exit(0)

    config = load_config(args.config)
    app = RadialMenuApp(config)
    app.run(None)


if __name__ == "__main__":
    main()
