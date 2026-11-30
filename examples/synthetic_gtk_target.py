"""Disposable GUI target for local HCU smoke runs; it has no external effects."""

from __future__ import annotations

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gio, Gtk


def mark_complete(button: Gtk.Button, label: Gtk.Label) -> None:
    label.set_text("Status: Completed")
    button.set_sensitive(False)


class SyntheticTaskApp(Gtk.Application):
    def __init__(self) -> None:
        super().__init__(
            application_id="org.vera_cua.SyntheticTask",
            flags=Gio.ApplicationFlags.NON_UNIQUE,
        )

    def do_activate(self) -> None:
        window = Gtk.ApplicationWindow(application=self)
        window.set_title("VERA-CUA Synthetic Task")
        window.set_default_size(800, 500)
        window.set_border_width(28)

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=20)
        title = Gtk.Label(label="Synthetic task workspace")
        title.set_xalign(0)
        status = Gtk.Label(label="Status: Not completed")
        status.set_xalign(0)
        button = Gtk.Button(label="Complete task")
        button.connect("clicked", mark_complete, status)

        box.pack_start(title, False, False, 0)
        box.pack_start(status, False, False, 0)
        box.pack_start(button, False, False, 0)
        window.add(box)
        window.show_all()


if __name__ == "__main__":
    raise SystemExit(SyntheticTaskApp().run([]))
