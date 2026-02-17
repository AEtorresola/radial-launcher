#!/usr/bin/env python3
"""
Radial Menu Launcher - A vim-style radial quick launcher for Linux.
Works on Wayland compositors including COSMIC.

Usage:
    python radial_launcher.py [--config CONFIG_PATH]

Press Escape to close. Press any mapped key to launch.
"""

import argparse
import math
import subprocess
import json
from pathlib import Path
from dataclasses import dataclass
from typing import Optional

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
from gi.repository import Gtk, Gdk, GLib, Graphene


@dataclass
class MenuItem:
    """Represents a menu item with label, icon, command, and optional submenu."""

    label: str
    command: str
    icon: str = "applications-other"
    submenu: Optional[dict] = None


# Default configuration - vim-style radial layout
DEFAULT_CONFIG = {
    "items": {
        # Cardinal directions (hjkl)
        "h": {"label": "Browser", "command": "firefox", "icon": "web-browser"},
        "j": {"label": "Terminal", "command": "kitty", "icon": "utilities-terminal"},
        "k": {"label": "Files", "command": "nautilus", "icon": "folder"},
        "l": {"label": "Editor", "command": "code", "icon": "text-editor"},
        # Diagonals (yubn)
        "y": {"label": "Music", "command": "spotify", "icon": "audio-x-generic"},
        "u": {"label": "Chat", "command": "discord", "icon": "emblem-shared"},
        "b": {"label": "Settings", "command": "gnome-control-center", "icon": "preferences-system"},
        "n": {"label": "Notes", "command": "obsidian", "icon": "document-edit"},
    },
    "appearance": {
        "radius": 150,
        "item_size": 80,
        "opacity": 0.95,
    },
}


class RadialButton(Gtk.Button):
    """A circular button positioned at a specific angle on the radial menu."""

    def __init__(self, item: MenuItem, key: str, angle: float, radius: float, size: float):
        super().__init__()
        self.item = item
        self.key = key
        self.angle = angle
        self.radius = radius
        self.size = size

        self.set_size_request(int(size), int(size))

        # Create button content
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        box.set_halign(Gtk.Align.CENTER)
        box.set_valign(Gtk.Align.CENTER)

        # Icon
        icon = Gtk.Image.new_from_icon_name(item.icon)
        icon.set_pixel_size(32)
        box.append(icon)

        # Label
        label = Gtk.Label(label=item.label)
        label.add_css_class("caption")
        box.append(label)

        # Key hint
        key_label = Gtk.Label(label=f"[{key}]")
        key_label.add_css_class("caption-heading")
        key_label.add_css_class("dimmed")
        box.append(key_label)

        self.set_child(box)
        self.add_css_class("circular")
        self.add_css_class("radial-button")

        # Connect click handler
        self.connect("clicked", self._on_clicked)

    def _on_clicked(self, _button):
        self.activate()

    def calculate_position(self, center_x: float, center_y: float) -> tuple:
        """Calculate button position based on angle and radius."""
        x = center_x + self.radius * math.cos(self.angle)
        y = center_y + self.radius * math.sin(self.angle)
        return (x - self.size / 2, y - self.size / 2)


class RadialMenuWindow(Gtk.ApplicationWindow):
    """The main radial menu window."""

    def __init__(self, app, config: dict, parent_item: MenuItem = None, level: int = 0):
        super().__init__(application=app)
        self.config = config
        self.parent_item = parent_item
        self.level = level
        self.buttons: dict[str, RadialButton] = {}

        # Get appearance settings
        appearance = config.get("appearance", DEFAULT_CONFIG["appearance"])
        self.radius = appearance.get("radius", 150)
        self.item_size = appearance.get("item_size", 80)
        opacity = appearance.get("opacity", 0.95)

        # Window setup
        self.set_decorated(False)
        self.set_resizable(False)

        # Make it look like an overlay/OSD
        self.add_css_class("osd")
        self.add_css_class("radial-menu")

        # Connect key events
        key_controller = Gtk.EventControllerKey()
        key_controller.connect("key-pressed", self._on_key_pressed)
        self.add_controller(key_controller)

        # Focus controller to close when clicking outside
        focus_controller = Gtk.EventControllerFocus()
        focus_controller.connect("leave", self._on_focus_leave)
        self.add_controller(focus_controller)

        # Build the UI
        self._build_ui()

        # Set opacity
        self.set_opacity(opacity)

    def _build_ui(self):
        """Build the radial menu UI."""
        items = self.config.get("items", DEFAULT_CONFIG["items"])

        # Main container - overlay for positioning
        self.overlay = Gtk.Overlay()
        self.set_child(self.overlay)

        # Fixed container for absolute positioning
        self.fixed = Gtk.Fixed()
        self.overlay.set_child(self.fixed)

        # Calculate window size based on radius
        size = int((self.radius + self.item_size) * 2 + 40)
        self.set_default_size(size, size)

        center_x = size / 2
        center_y = size / 2

        # Key to angle mapping (radians, 0 = right, going counter-clockwise)
        # This creates a radial layout matching vim movement keys
        key_angles = {
            "l": 0,  # Right
            "u": math.pi / 4,  # Up-right
            "k": math.pi / 2,  # Up
            "y": 3 * math.pi / 4,  # Up-left
            "h": math.pi,  # Left
            "b": 5 * math.pi / 4,  # Down-left
            "j": 3 * math.pi / 2,  # Down
            "n": 7 * math.pi / 4,  # Down-right
        }

        # Create buttons for each item
        for key, item_data in items.items():
            if key in key_angles:
                item = MenuItem(
                    label=item_data.get("label", key.upper()),
                    command=item_data.get("command", ""),
                    icon=item_data.get("icon", "application-x-executable"),
                    submenu=item_data.get("submenu"),
                )

                button = RadialButton(
                    item=item,
                    key=key,
                    angle=key_angles[key],
                    radius=self.radius,
                    size=self.item_size,
                )

                button.connect("activate", self._on_button_activated)
                self.buttons[key] = button

                # Position the button
                x, y = button.calculate_position(center_x, center_y)
                self.fixed.put(button, int(x), int(y))

        # Add center label if this is a submenu
        if self.parent_item:
            center_label = Gtk.Label(label=self.parent_item.label)
            center_label.add_css_class("title-4")
            self.fixed.put(center_label, int(center_x - 50), int(center_y - 10))

    def _on_button_activated(self, button: RadialButton):
        """Handle button activation - launch command or open submenu."""
        item = button.item

        if item.submenu:
            # Create submenu window
            submenu_config = {
                "items": item.submenu,
                "appearance": self.config.get("appearance", DEFAULT_CONFIG["appearance"]),
            }
            self.hide()
            submenu_window = RadialMenuWindow(
                self.get_application(), submenu_config, parent_item=item, level=self.level + 1
            )
            submenu_window.present()
        else:
            # Launch command
            self._launch_command(item.command)

    def _launch_command(self, command: str):
        """Launch a command and close the menu."""
        try:
            subprocess.Popen(command, shell=True, start_new_session=True)
        except Exception as e:
            print(f"Failed to launch: {e}")
        self._close_all()

    def _close_all(self):
        """Close all menu windows."""
        app = self.get_application()
        for window in list(app.get_windows()):
            window.close()

    def _on_key_pressed(self, controller, keyval, keycode, state):
        """Handle keyboard input."""
        # Convert keyval to character
        key = chr(keyval).lower()

        if keyval == Gdk.KEY_Escape:
            self._close_all()
            return True

        if key in self.buttons:
            button = self.buttons[key]
            button.emit("clicked")
            return True

        return False

    def _on_focus_leave(self, controller):
        """Close when focus leaves the window."""
        # Small delay to allow clicking on buttons
        GLib.timeout_add(100, self._check_close)

    def _check_close(self):
        """Check if we should close (focus left the window)."""
        if not self.is_active() and not self.is_focus():
            self._close_all()
        return False


class RadialMenuApp(Gtk.Application):
    """GTK Application for the radial menu."""

    def __init__(self, config: dict):
        super().__init__(application_id="io.github.radial-launcher")
        self.config = config

    def do_activate(self):
        """Create and show the radial menu window."""
        win = RadialMenuWindow(self, self.config)
        win.present()


def load_config(config_path: Optional[str] = None) -> dict:
    """Load configuration from file or return default."""
    if config_path:
        path = Path(config_path)
    else:
        # Default config locations
        config_home = Path.home() / ".config" / "radial-launcher"
        path = config_home / "config.json"

    if path.exists():
        try:
            with open(path) as f:
                return json.load(f)
        except (json.JSONDecodeError, IOError) as e:
            print(f"Warning: Could not load config from {path}: {e}")
            print("Using default configuration.")

    return DEFAULT_CONFIG


def main():
    parser = argparse.ArgumentParser(description="Radial Menu Launcher")
    parser.add_argument("--config", "-c", help="Path to config file", default=None)
    args = parser.parse_args()

    config = load_config(args.config)
    app = RadialMenuApp(config)
    app.run(None)


if __name__ == "__main__":
    main()
