from __future__ import annotations

import re
from collections.abc import Callable

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Gtk4LayerShell", "1.0")

from gi.repository import Gdk, GLib, Gtk  # noqa: E402
from gi.repository import Gtk4LayerShell  # noqa: E402

from .chase import F_KEYS  # noqa: E402
from .config import Config  # noqa: E402
from .history import PALETTES  # noqa: E402
from .position import ANCHORS, anchor_origin  # noqa: E402

WINDOW_WIDTH = 550
WINDOW_HEIGHT = 860

PALETTE_LABELS = (
    "Website (Grün / Rot)",
    "Farblos (Monochrom)",
    "Farbenblind (Blau / Orange)",
)

SWATCHES = (
    "#c2414b",
    "#e05a4f",
    "#e0a34b",
    "#d8d24a",
    "#58b368",
    "#4aa3c2",
    "#5b6ee0",
    "#a45ad8",
    "#d85aa3",
    "#f0f0f0",
)

ARROWS = {
    "top-left": "↖",
    "top-center": "↑",
    "top-right": "↗",
    "center-left": "←",
    "center": "·",
    "center-right": "→",
    "bottom-left": "↙",
    "bottom-center": "↓",
    "bottom-right": "↘",
}

HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}$")


class SettingsWindow:
    def __init__(
        self,
        app: Gtk.Application,
        config: Config,
        monitor: Gdk.Monitor | None,
        on_change: Callable[[str], None],
        on_quit: Callable[[], None],
        monitor_names: list[str],
        on_save_token: Callable[[str], tuple[bool, str]] | None = None,
        on_clear_token: Callable[[], tuple[bool, str]] | None = None,
        on_reset_chases: Callable[[], None] | None = None,
        keyring_available: bool = True,
        initial_history_status: str = "",
        has_saved_token: bool = False,
    ) -> None:
        self.app = app
        self.config = config
        self.monitor = monitor
        self.on_change = on_change
        self.on_quit = on_quit
        self.monitor_names = monitor_names
        self.on_save_token = on_save_token
        self.on_clear_token = on_clear_token
        self.on_reset_chases = on_reset_chases
        self.keyring_available = keyring_available
        self._has_saved_token = has_saved_token
        self._initial_history_status = initial_history_status
        self._updating = False
        self._switches: dict[str, Gtk.Switch] = {}
        self._anchor_buttons: dict[str, Gtk.ToggleButton] = {}
        self._history_anchor_buttons: dict[str, Gtk.ToggleButton] = {}
        self._chase_anchor_buttons: dict[str, Gtk.ToggleButton] = {}
        self._record_anchor_buttons: dict[str, Gtk.ToggleButton] = {}
        self._hotkey_dropdowns: dict[str, Gtk.DropDown] = {}
        self._swatch_buttons: list[tuple[str, Gtk.Button]] = []

        self.window = Gtk.Window(application=app)
        self.window.add_css_class("dbd-settings")
        self.window.set_title("DBD Input Overlay")
        self.window.set_default_size(WINDOW_WIDTH, WINDOW_HEIGHT)
        self.window.set_resizable(False)
        self.window.set_decorated(False)
        self.window.set_can_focus(True)
        self.window.set_hide_on_close(True)
        self.window.connect("close-request", self._on_close_request)
        keys = Gtk.EventControllerKey()
        keys.connect("key-pressed", self._on_key_pressed)
        self.window.add_controller(keys)

        self._install_css()
        self.window.set_child(self._build_content())
        self._init_layer_shell()
        self._load_controls()

    def present(self) -> None:
        Gtk4LayerShell.set_keyboard_mode(self.window, Gtk4LayerShell.KeyboardMode.EXCLUSIVE)
        self.window.present()
        GLib.idle_add(self._focus_first)

    def _focus_first(self) -> bool:
        self.monitor_dropdown.grab_focus()
        return GLib.SOURCE_REMOVE

    def hide(self) -> None:
        Gtk4LayerShell.set_keyboard_mode(self.window, Gtk4LayerShell.KeyboardMode.NONE)
        self.window.hide()

    def _on_close_request(self, window: Gtk.Window) -> bool:
        self.hide()
        return True

    def _on_key_pressed(
        self,
        controller: Gtk.EventControllerKey,
        keyval: int,
        keycode: int,
        state: Gdk.ModifierType,
    ) -> bool:
        if keyval == Gdk.KEY_Escape:
            self.hide()
            return True
        return False

    def _install_css(self) -> None:
        display = Gdk.Display.get_default()
        if display is None:
            return
        swatch_rules = "\n".join(
            f"button.swatch-{index} {{ background-color: {color}; }}"
            for index, color in enumerate(SWATCHES)
        )
        css = (
            "window.dbd-settings {"
            " background-color: rgba(18, 20, 26, 0.98);"
            " border-radius: 14px;"
            " border: 1px solid rgba(255, 255, 255, 0.14);"
            "}"
            ".dbd-title { font-size: 17px; font-weight: 700; }"
            ".dbd-section { font-size: 11px; font-weight: 700; opacity: 0.62; margin-top: 4px; }"
            ".dbd-hint { font-size: 11px; opacity: 0.52; }"
            "button.swatch { min-width: 26px; min-height: 26px; border-radius: 13px;"
            " padding: 0; border: 2px solid rgba(255, 255, 255, 0.18); }"
            "button.swatch.selected { border-color: #ffffff; }"
            "button.anchor { min-width: 44px; min-height: 34px; }"
            "button.anchor:checked {"
            " background-color: rgba(194, 65, 75, 0.45);"
            " border-color: rgba(194, 65, 75, 0.95);"
            "}"
            "scale slider { min-width: 18px; min-height: 18px; }"
            f"\n{swatch_rules}"
        )
        provider = Gtk.CssProvider()
        provider.load_from_data(css.encode("utf-8"))
        Gtk.StyleContext.add_provider_for_display(
            display, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
        )

    def _build_content(self) -> Gtk.Widget:
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        outer.set_margin_top(18)
        outer.set_margin_bottom(18)
        outer.set_margin_start(20)
        outer.set_margin_end(20)

        header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        title = Gtk.Label(label="DBD Input Overlay", xalign=0)
        title.add_css_class("dbd-title")
        title.set_hexpand(True)
        header.append(title)
        close = Gtk.Button(label="×")
        close.add_css_class("flat")
        close.set_can_focus(False)
        close.set_tooltip_text("Einstellungen schließen")
        close.connect("clicked", lambda _button: self.hide())
        header.append(close)
        outer.append(header)

        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroll.set_vexpand(True)
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        scroll.set_child(content)
        outer.append(scroll)

        content.append(self._section("Monitor"))
        monitor_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self.monitor_dropdown = Gtk.DropDown.new_from_strings(self._monitor_labels())
        self.monitor_dropdown.connect("notify::selected", self._on_monitor_changed)
        monitor_box.append(self.monitor_dropdown)
        hint = Gtk.Label(
            label="„Aktiver Monitor“ folgt dem Monitor mit dem aktiven Fenster.",
            xalign=0,
        )
        hint.add_css_class("dbd-hint")
        hint.set_wrap(True)
        monitor_box.append(hint)
        content.append(monitor_box)

        content.append(self._section("Position"))
        grid = Gtk.Grid(row_spacing=6, column_spacing=6, halign=Gtk.Align.CENTER)
        active_button = None
        for index, anchor in enumerate(ANCHORS):
            button = Gtk.ToggleButton(label=ARROWS[anchor])
            button.add_css_class("anchor")
            button.set_tooltip_text(anchor.replace("-", " "))
            if active_button is None:
                active_button = button
            else:
                button.set_group(active_button)
            button.connect("toggled", self._on_anchor_toggled, anchor)
            grid.attach(button, index % 3, index // 3, 1, 1)
            self._anchor_buttons[anchor] = button
        content.append(grid)

        margin_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        margin_label = Gtk.Label(label="Randabstand", xalign=0)
        margin_label.set_hexpand(True)
        self.margin_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 80, 1)
        self.margin_scale.set_draw_value(True)
        self.margin_scale.set_value_pos(Gtk.PositionType.RIGHT)
        self.margin_scale.set_digits(0)
        self.margin_scale.set_hexpand(True)
        self.margin_scale.connect("value-changed", self._on_margin_changed)
        margin_box.append(margin_label)
        margin_box.append(self.margin_scale)
        content.append(margin_box)

        content.append(self._section("Größe"))
        self.scale_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0.6, 2.0, 0.05)
        self.scale_scale.set_draw_value(True)
        self.scale_scale.set_value_pos(Gtk.PositionType.RIGHT)
        self.scale_scale.set_digits(2)
        self.scale_scale.set_hexpand(True)
        self.scale_scale.connect("value-changed", self._on_scale_changed)
        content.append(self.scale_scale)

        content.append(self._section("Farbe"))
        swatch_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        for index, color in enumerate(SWATCHES):
            button = Gtk.Button()
            button.add_css_class("swatch")
            button.add_css_class(f"swatch-{index}")
            button.set_tooltip_text(color)
            button.connect("clicked", self._on_swatch_clicked, color)
            swatch_box.append(button)
            self._swatch_buttons.append((color, button))
        content.append(swatch_box)

        hex_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        hex_label = Gtk.Label(label="Hex", xalign=0)
        hex_label.set_hexpand(True)
        self.hex_entry = Gtk.Entry()
        self.hex_entry.set_max_length(7)
        self.hex_entry.set_width_chars(9)
        self.hex_entry.set_placeholder_text("#c2414b")
        self.hex_entry.connect("changed", self._on_hex_changed)
        hex_box.append(hex_label)
        hex_box.append(self.hex_entry)
        content.append(hex_box)

        alpha_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        alpha_label = Gtk.Label(label="Panel-Deckkraft", xalign=0)
        alpha_label.set_hexpand(True)
        self.alpha_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 1)
        self.alpha_scale.set_draw_value(True)
        self.alpha_scale.set_value_pos(Gtk.PositionType.RIGHT)
        self.alpha_scale.set_digits(0)
        self.alpha_scale.set_hexpand(True)
        self.alpha_scale.connect("value-changed", self._on_alpha_changed)
        alpha_box.append(alpha_label)
        alpha_box.append(self.alpha_scale)
        content.append(alpha_box)

        content.append(self._section("Anzeige"))
        content.append(self._switch_row("Zahlenreihe 1-5", "show_numbers"))
        content.append(self._switch_row("Mauscluster", "show_mouse"))
        content.append(self._switch_row("Seitentaste M4", "show_m4"))
        content.append(self._switch_row("Seitentaste M5", "show_m5"))

        content.append(self._section("Match-History (Entity Tracker)"))
        content.append(self._switch_row("Match-History anzeigen (eigenes Overlay)", "show_history"))

        token_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        token_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.token_entry = Gtk.PasswordEntry()
        self.token_entry.set_show_peek_icon(True)
        self.token_entry.set_hexpand(True)
        self.token_entry.connect("activate", self._on_token_save_clicked)
        token_row.append(self.token_entry)

        self.token_save_btn = Gtk.Button(label="Im Keyring speichern")
        self.token_save_btn.connect("clicked", self._on_token_save_clicked)
        token_row.append(self.token_save_btn)

        self.token_clear_btn = Gtk.Button(label="Löschen")
        self.token_clear_btn.set_tooltip_text("Gespeicherten API-Token aus dem System-Keyring entfernen")
        self.token_clear_btn.connect("clicked", self._on_token_clear_clicked)
        token_row.append(self.token_clear_btn)
        token_box.append(token_row)

        self.history_status = Gtk.Label(xalign=0)
        self.history_status.add_css_class("dbd-hint")
        self.history_status.set_wrap(True)
        token_box.append(self.history_status)
        content.append(token_box)

        palette_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        palette_label = Gtk.Label(label="Farbstil", xalign=0)
        palette_label.set_hexpand(True)
        self.palette_dropdown = Gtk.DropDown.new_from_strings(list(PALETTE_LABELS))
        self.palette_dropdown.connect("notify::selected", self._on_palette_changed)
        palette_row.append(palette_label)
        palette_row.append(self.palette_dropdown)
        content.append(palette_row)

        limit_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        limit_label = Gtk.Label(label="Anzahl Matches", xalign=0)
        limit_label.set_hexpand(True)
        self.history_limit_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 5, 45, 1)
        self.history_limit_scale.set_draw_value(True)
        self.history_limit_scale.set_value_pos(Gtk.PositionType.RIGHT)
        self.history_limit_scale.set_digits(0)
        self.history_limit_scale.set_hexpand(True)
        self.history_limit_scale.connect("value-changed", self._on_history_limit_changed)
        limit_row.append(limit_label)
        limit_row.append(self.history_limit_scale)
        content.append(limit_row)

        content.append(self._switch_row("Kopfzeile (Recent form · W–L)", "history_header"))

        content.append(self._section("History-Position & Größe"))
        hist_grid = Gtk.Grid(row_spacing=6, column_spacing=6, halign=Gtk.Align.CENTER)
        hist_active_btn = None
        for index, anchor in enumerate(ANCHORS):
            button = Gtk.ToggleButton(label=ARROWS[anchor])
            button.add_css_class("anchor")
            button.set_tooltip_text(f"History: {anchor.replace('-', ' ')}")
            if hist_active_btn is None:
                hist_active_btn = button
            else:
                button.set_group(hist_active_btn)
            button.connect("toggled", self._on_history_anchor_toggled, anchor)
            hist_grid.attach(button, index % 3, index // 3, 1, 1)
            self._history_anchor_buttons[anchor] = button
        content.append(hist_grid)

        hist_margin_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        hist_margin_label = Gtk.Label(label="History-Randabstand", xalign=0)
        hist_margin_label.set_hexpand(True)
        self.history_margin_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 80, 1)
        self.history_margin_scale.set_draw_value(True)
        self.history_margin_scale.set_value_pos(Gtk.PositionType.RIGHT)
        self.history_margin_scale.set_digits(0)
        self.history_margin_scale.set_hexpand(True)
        self.history_margin_scale.connect("value-changed", self._on_history_margin_changed)
        hist_margin_box.append(hist_margin_label)
        hist_margin_box.append(self.history_margin_scale)
        content.append(hist_margin_box)

        hist_scale_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        hist_scale_label = Gtk.Label(label="History-Größe", xalign=0)
        hist_scale_label.set_hexpand(True)
        self.history_scale_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0.6, 2.0, 0.05)
        self.history_scale_scale.set_draw_value(True)
        self.history_scale_scale.set_value_pos(Gtk.PositionType.RIGHT)
        self.history_scale_scale.set_digits(2)
        self.history_scale_scale.set_hexpand(True)
        self.history_scale_scale.connect("value-changed", self._on_history_scale_changed)
        hist_scale_box.append(hist_scale_label)
        hist_scale_box.append(self.history_scale_scale)
        content.append(hist_scale_box)

        content.append(self._section("Chase-Timer"))
        content.append(self._switch_row("Chase-Timer anzeigen (eigenes Overlay)", "show_chase"))

        for title_text, field in (
            ("Hotkey Start / Stop", "chase_toggle_key"),
            ("Hotkey Abbrechen (verwerfen)", "chase_cancel_key"),
            ("Hotkey History-Reset", "chase_reset_key"),
        ):
            hk_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            hk_label = Gtk.Label(label=title_text, xalign=0)
            hk_label.set_hexpand(True)
            dropdown = Gtk.DropDown.new_from_strings(list(F_KEYS))
            dropdown.connect("notify::selected", self._on_hotkey_changed, field)
            hk_row.append(hk_label)
            hk_row.append(dropdown)
            if field == "chase_reset_key":
                clear_chases_btn = Gtk.Button(label="Jetzt leeren")
                clear_chases_btn.connect("clicked", self._on_clear_chases_clicked)
                hk_row.append(clear_chases_btn)
            self._hotkey_dropdowns[field] = dropdown
            content.append(hk_row)

        chase_hint = Gtk.Label(
            label="Funktioniert auch bei gehaltenem Shift+WASD im Sprint (Ctrl/Alt wird ignoriert).",
            xalign=0,
        )
        chase_hint.add_css_class("dbd-hint")
        chase_hint.set_wrap(True)
        content.append(chase_hint)

        chase_limit_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        chase_limit_label = Gtk.Label(label="Anzahl letzte Chases", xalign=0)
        chase_limit_label.set_hexpand(True)
        self.chase_limit_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 1, 15, 1)
        self.chase_limit_scale.set_draw_value(True)
        self.chase_limit_scale.set_value_pos(Gtk.PositionType.RIGHT)
        self.chase_limit_scale.set_digits(0)
        self.chase_limit_scale.set_hexpand(True)
        self.chase_limit_scale.connect("value-changed", self._on_chase_limit_changed)
        chase_limit_row.append(chase_limit_label)
        chase_limit_row.append(self.chase_limit_scale)
        content.append(chase_limit_row)

        content.append(self._switch_row("Statistikzeile (# · Ø · Best)", "chase_stats"))

        content.append(self._section("Chase-Position & Größe"))
        chase_grid = Gtk.Grid(row_spacing=6, column_spacing=6, halign=Gtk.Align.CENTER)
        chase_active_btn = None
        for index, anchor in enumerate(ANCHORS):
            button = Gtk.ToggleButton(label=ARROWS[anchor])
            button.add_css_class("anchor")
            button.set_tooltip_text(f"Chase: {anchor.replace('-', ' ')}")
            if chase_active_btn is None:
                chase_active_btn = button
            else:
                button.set_group(chase_active_btn)
            button.connect("toggled", self._on_chase_anchor_toggled, anchor)
            chase_grid.attach(button, index % 3, index // 3, 1, 1)
            self._chase_anchor_buttons[anchor] = button
        content.append(chase_grid)

        chase_margin_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        chase_margin_label = Gtk.Label(label="Chase-Randabstand", xalign=0)
        chase_margin_label.set_hexpand(True)
        self.chase_margin_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 80, 1)
        self.chase_margin_scale.set_draw_value(True)
        self.chase_margin_scale.set_value_pos(Gtk.PositionType.RIGHT)
        self.chase_margin_scale.set_digits(0)
        self.chase_margin_scale.set_hexpand(True)
        self.chase_margin_scale.connect("value-changed", self._on_chase_margin_changed)
        chase_margin_box.append(chase_margin_label)
        chase_margin_box.append(self.chase_margin_scale)
        content.append(chase_margin_box)

        chase_scale_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        chase_scale_label = Gtk.Label(label="Chase-Größe", xalign=0)
        chase_scale_label.set_hexpand(True)
        self.chase_scale_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0.6, 2.0, 0.05)
        self.chase_scale_scale.set_draw_value(True)
        self.chase_scale_scale.set_value_pos(Gtk.PositionType.RIGHT)
        self.chase_scale_scale.set_digits(2)
        self.chase_scale_scale.set_hexpand(True)
        self.chase_scale_scale.connect("value-changed", self._on_chase_scale_changed)
        chase_scale_box.append(chase_scale_label)
        chase_scale_box.append(self.chase_scale_scale)
        content.append(chase_scale_box)

        content.append(self._section("Match-Recording (GSR → Google Drive)"))
        content.append(self._switch_row("Recording-Overlay & Hotkey aktiv", "show_recording"))

        rec_hk_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        rec_hk_label = Gtk.Label(label="Hotkey Aufnahme Start / Stop", xalign=0)
        rec_hk_label.set_hexpand(True)
        rec_dropdown = Gtk.DropDown.new_from_strings(list(F_KEYS))
        rec_dropdown.connect("notify::selected", self._on_hotkey_changed, "record_toggle_key")
        rec_hk_row.append(rec_hk_label)
        rec_hk_row.append(rec_dropdown)
        self._hotkey_dropdowns["record_toggle_key"] = rec_dropdown
        content.append(rec_hk_row)

        rec_warn_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        rec_warn_label = Gtk.Label(label="Farbwechsel ab (Minuten)", xalign=0)
        rec_warn_label.set_hexpand(True)
        self.record_warn_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 1, 30, 1)
        self.record_warn_scale.set_draw_value(True)
        self.record_warn_scale.set_value_pos(Gtk.PositionType.RIGHT)
        self.record_warn_scale.set_digits(0)
        self.record_warn_scale.set_hexpand(True)
        self.record_warn_scale.connect("value-changed", self._on_record_warn_changed)
        rec_warn_row.append(rec_warn_label)
        rec_warn_row.append(self.record_warn_scale)
        content.append(rec_warn_row)

        rec_idle_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        rec_idle_label = Gtk.Label(label="Pulsieren ohne REC nach (Sek.)", xalign=0)
        rec_idle_label.set_hexpand(True)
        self.record_idle_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 15, 600, 15)
        self.record_idle_scale.set_draw_value(True)
        self.record_idle_scale.set_value_pos(Gtk.PositionType.RIGHT)
        self.record_idle_scale.set_digits(0)
        self.record_idle_scale.set_hexpand(True)
        self.record_idle_scale.connect("value-changed", self._on_record_idle_changed)
        rec_idle_row.append(rec_idle_label)
        rec_idle_row.append(self.record_idle_scale)
        content.append(rec_idle_row)

        content.append(
            self._switch_row(
                "Audio-Trigger-Experiment (DBD-Sound passiv loggen)",
                "record_audio_experiment",
            )
        )

        rec_hint = Gtk.Label(
            label="Nimmt DBD + Discord + Mikrofon (Spur 1) sowie reinen DBD-Sound (Spur 2) in qp-ultra auf und schiebt fertige MP4s in die Google-Drive-Queue.",
            xalign=0,
        )
        rec_hint.add_css_class("dbd-hint")
        rec_hint.set_wrap(True)
        content.append(rec_hint)

        content.append(self._section("Recording-Position & Größe"))
        rec_grid = Gtk.Grid(row_spacing=6, column_spacing=6, halign=Gtk.Align.CENTER)
        rec_active_btn = None
        for index, anchor in enumerate(ANCHORS):
            button = Gtk.ToggleButton(label=ARROWS[anchor])
            button.add_css_class("anchor")
            button.set_tooltip_text(f"Recording: {anchor.replace('-', ' ')}")
            if rec_active_btn is None:
                rec_active_btn = button
            else:
                button.set_group(rec_active_btn)
            button.connect("toggled", self._on_record_anchor_toggled, anchor)
            rec_grid.attach(button, index % 3, index // 3, 1, 1)
            self._record_anchor_buttons[anchor] = button
        content.append(rec_grid)

        rec_margin_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        rec_margin_label = Gtk.Label(label="Recording-Randabstand", xalign=0)
        rec_margin_label.set_hexpand(True)
        self.record_margin_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 80, 1)
        self.record_margin_scale.set_draw_value(True)
        self.record_margin_scale.set_value_pos(Gtk.PositionType.RIGHT)
        self.record_margin_scale.set_digits(0)
        self.record_margin_scale.set_hexpand(True)
        self.record_margin_scale.connect("value-changed", self._on_record_margin_changed)
        rec_margin_box.append(rec_margin_label)
        rec_margin_box.append(self.record_margin_scale)
        content.append(rec_margin_box)

        rec_scale_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        rec_scale_label = Gtk.Label(label="Recording-Größe", xalign=0)
        rec_scale_label.set_hexpand(True)
        self.record_scale_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0.6, 2.0, 0.05)
        self.record_scale_scale.set_draw_value(True)
        self.record_scale_scale.set_value_pos(Gtk.PositionType.RIGHT)
        self.record_scale_scale.set_digits(2)
        self.record_scale_scale.set_hexpand(True)
        self.record_scale_scale.connect("value-changed", self._on_record_scale_changed)
        rec_scale_box.append(rec_scale_label)
        rec_scale_box.append(self.record_scale_scale)
        content.append(rec_scale_box)

        footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.status = Gtk.Label(label="Änderungen werden automatisch gespeichert.", xalign=0)
        self.status.add_css_class("dbd-hint")
        self.status.set_hexpand(True)
        footer.append(self.status)
        reset = Gtk.Button(label="Zurücksetzen")
        reset.connect("clicked", lambda _button: self._reset())
        footer.append(reset)
        quit_button = Gtk.Button(label="Beenden")
        quit_button.connect("clicked", lambda _button: self.on_quit())
        footer.append(quit_button)
        close_button = Gtk.Button(label="Schließen")
        close_button.connect("clicked", lambda _button: self.hide())
        footer.append(close_button)
        outer.append(footer)

        return outer

    def _section(self, title: str) -> Gtk.Label:
        label = Gtk.Label(label=title, xalign=0)
        label.add_css_class("dbd-section")
        return label

    def _switch_row(self, title: str, field: str) -> Gtk.Box:
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        label = Gtk.Label(label=title, xalign=0)
        label.set_hexpand(True)
        switch = Gtk.Switch()
        switch.connect("notify::active", self._on_switch_changed, field, switch)
        row.append(label)
        row.append(switch)
        self._switches[field] = switch
        return row

    def _monitor_labels(self) -> list[str]:
        labels = ["Aktiver Monitor"]
        for name in self.monitor_names:
            if name not in labels:
                labels.append(name)
        if self.config.output and self.config.output not in labels:
            labels.append(self.config.output)
        return labels

    def _init_layer_shell(self) -> None:
        Gtk4LayerShell.init_for_window(self.window)
        Gtk4LayerShell.set_namespace(self.window, "dbd-input-overlay-settings")
        Gtk4LayerShell.set_layer(self.window, Gtk4LayerShell.Layer.OVERLAY)
        Gtk4LayerShell.set_anchor(self.window, Gtk4LayerShell.Edge.TOP, True)
        Gtk4LayerShell.set_anchor(self.window, Gtk4LayerShell.Edge.LEFT, True)
        Gtk4LayerShell.set_exclusive_zone(self.window, -1)
        Gtk4LayerShell.set_keyboard_mode(self.window, Gtk4LayerShell.KeyboardMode.ON_DEMAND)
        if self.monitor is not None:
            Gtk4LayerShell.set_monitor(self.window, self.monitor)
            geometry = self.monitor.get_geometry()
            win_h = min(WINDOW_HEIGHT, max(540, geometry.height - 48))
            self.window.set_default_size(WINDOW_WIDTH, win_h)
            x, y = anchor_origin(
                "center",
                geometry.width,
                geometry.height,
                WINDOW_WIDTH,
                win_h,
                0,
            )
            Gtk4LayerShell.set_margin(self.window, Gtk4LayerShell.Edge.LEFT, x)
            Gtk4LayerShell.set_margin(self.window, Gtk4LayerShell.Edge.TOP, y)

    def _load_controls(self) -> None:
        self._updating = True
        try:
            labels = self._monitor_labels()
            selected = 0 if not self.config.output else labels.index(self.config.output)
            self.monitor_dropdown.set_selected(selected)

            for anchor, button in self._anchor_buttons.items():
                button.set_active(anchor == self.config.anchor)
            for anchor, button in self._history_anchor_buttons.items():
                button.set_active(anchor == self.config.history_anchor)
            for anchor, button in self._chase_anchor_buttons.items():
                button.set_active(anchor == self.config.chase_anchor)
            for anchor, button in self._record_anchor_buttons.items():
                button.set_active(anchor == self.config.record_anchor)

            self.margin_scale.set_value(self.config.margin)
            self.scale_scale.set_value(self.config.scale)
            self.alpha_scale.set_value(round(self.config.panel_alpha * 100))
            self.history_limit_scale.set_value(self.config.history_limit)
            self.history_margin_scale.set_value(self.config.history_margin)
            self.history_scale_scale.set_value(self.config.history_scale)
            self.chase_limit_scale.set_value(self.config.chase_limit)
            self.chase_margin_scale.set_value(self.config.chase_margin)
            self.chase_scale_scale.set_value(self.config.chase_scale)
            self.record_warn_scale.set_value(self.config.record_warn_minutes)
            self.record_idle_scale.set_value(self.config.record_idle_remind_sec)
            self.record_margin_scale.set_value(self.config.record_margin)
            self.record_scale_scale.set_value(self.config.record_scale)
            for field, dropdown in self._hotkey_dropdowns.items():
                val = getattr(self.config, field)
                dropdown.set_selected(F_KEYS.index(val) if val in F_KEYS else 0)
            palette_idx = PALETTES.index(self.config.history_palette) if self.config.history_palette in PALETTES else 0
            self.palette_dropdown.set_selected(palette_idx)
            for field, switch in self._switches.items():
                switch.set_active(getattr(self.config, field))
            self.hex_entry.set_text(self.config.accent)
            self._select_swatch(self.config.accent)
            self._refresh_token_ui(self._initial_history_status)
        finally:
            self._updating = False

    def _on_monitor_changed(self, dropdown: Gtk.DropDown, _param) -> None:
        if self._updating:
            return
        selected = dropdown.get_selected()
        labels = self._monitor_labels()
        if selected < 0 or selected >= len(labels):
            return
        self.config.output = "" if selected == 0 else labels[selected]
        self.on_change("output")

    def _on_anchor_toggled(self, button: Gtk.ToggleButton, anchor: str) -> None:
        if self._updating or not button.get_active():
            return
        self.config.anchor = anchor
        self.on_change("anchor")

    def _on_margin_changed(self, scale: Gtk.Scale) -> None:
        if self._updating:
            return
        self.config.margin = int(round(scale.get_value()))
        self.on_change("margin")

    def _on_scale_changed(self, scale: Gtk.Scale) -> None:
        if self._updating:
            return
        self.config.scale = round(scale.get_value(), 2)
        self.on_change("scale")

    def _on_alpha_changed(self, scale: Gtk.Scale) -> None:
        if self._updating:
            return
        self.config.panel_alpha = round(scale.get_value() / 100.0, 2)
        self.on_change("panel_alpha")

    def _on_switch_changed(self, switch: Gtk.Switch, _param, field: str, widget: Gtk.Switch) -> None:
        if self._updating:
            return
        setattr(self.config, field, widget.get_active())
        self.on_change(field)

    def _on_swatch_clicked(self, _button: Gtk.Button, color: str) -> None:
        if self._updating:
            return
        self.config.accent = color
        self._updating = True
        try:
            self.hex_entry.set_text(color)
            self._select_swatch(color)
        finally:
            self._updating = False
        self.on_change("accent")

    def _on_hex_changed(self, entry: Gtk.Entry) -> None:
        if self._updating:
            return
        value = entry.get_text().strip()
        if not HEX_RE.fullmatch(value):
            return
        if value.lower() == self.config.accent.lower():
            return
        self.config.accent = value
        self._select_swatch(value)
        self.on_change("accent")

    def _select_swatch(self, color: str) -> None:
        for swatch, button in self._swatch_buttons:
            if swatch.lower() == color.lower():
                button.add_css_class("selected")
            else:
                button.remove_css_class("selected")

    def set_history_status(self, status: str, has_token: bool) -> None:
        self._has_saved_token = has_token
        self._initial_history_status = status
        self._refresh_token_ui(status)

    def _refresh_token_ui(self, status: str = "") -> None:
        if self._has_saved_token:
            self.token_entry.props.placeholder_text = "Token im System-Keyring gespeichert (et_…)"
        else:
            self.token_entry.props.placeholder_text = "Personal Token et_… (Scope read:matches)"
        self.token_save_btn.set_sensitive(self.keyring_available)
        self.token_clear_btn.set_sensitive(self.keyring_available and self._has_saved_token)
        if status:
            self.history_status.set_text(status)
        elif not self.keyring_available:
            self.history_status.set_text("Kein System-Keyring aktiv — Fallback über ENTITY_TRACKER_TOKEN.")
        elif self._has_saved_token:
            self.history_status.set_text("API-Token im System-Keyring hinterlegt (nicht in config.toml).")
        else:
            self.history_status.set_text(
                "Entity Tracker › Settings › API tokens (Scope read:matches). Speichert nur im Keyring."
            )

    def _on_token_save_clicked(self, _widget) -> None:
        raw = self.token_entry.get_text().strip()
        if not raw or self.on_save_token is None:
            return
        ok, message = self.on_save_token(raw)
        if ok:
            self.token_entry.set_text("")
            self._has_saved_token = True
            self._updating = True
            try:
                if "show_history" in self._switches:
                    self._switches["show_history"].set_active(self.config.show_history)
            finally:
                self._updating = False
        self._refresh_token_ui(message)

    def _on_token_clear_clicked(self, _widget) -> None:
        if self.on_clear_token is None:
            return
        self.token_entry.set_text("")
        _ok, message = self.on_clear_token()
        self._has_saved_token = False
        self._refresh_token_ui(message)

    def _on_palette_changed(self, dropdown: Gtk.DropDown, _param) -> None:
        if self._updating:
            return
        selected = dropdown.get_selected()
        if 0 <= selected < len(PALETTES):
            self.config.history_palette = PALETTES[selected]
            self.on_change("history_palette")

    def _on_history_limit_changed(self, scale: Gtk.Scale) -> None:
        if self._updating:
            return
        self.config.history_limit = int(round(scale.get_value()))
        self.on_change("history_limit")

    def _on_history_anchor_toggled(self, button: Gtk.ToggleButton, anchor: str) -> None:
        if self._updating or not button.get_active():
            return
        self.config.history_anchor = anchor
        self.on_change("history_anchor")

    def _on_history_margin_changed(self, scale: Gtk.Scale) -> None:
        if self._updating:
            return
        self.config.history_margin = int(round(scale.get_value()))
        self.on_change("history_margin")

    def _on_history_scale_changed(self, scale: Gtk.Scale) -> None:
        if self._updating:
            return
        self.config.history_scale = round(scale.get_value(), 2)
        self.on_change("history_scale")

    def _on_hotkey_changed(self, dropdown: Gtk.DropDown, _param, field: str) -> None:
        if self._updating:
            return
        selected = dropdown.get_selected()
        if 0 <= selected < len(F_KEYS):
            setattr(self.config, field, F_KEYS[selected])
            self.on_change(field)

    def _on_clear_chases_clicked(self, _button: Gtk.Button) -> None:
        if self.on_reset_chases is not None:
            self.on_reset_chases()

    def _on_chase_limit_changed(self, scale: Gtk.Scale) -> None:
        if self._updating:
            return
        self.config.chase_limit = int(round(scale.get_value()))
        self.on_change("chase_limit")

    def _on_chase_anchor_toggled(self, button: Gtk.ToggleButton, anchor: str) -> None:
        if self._updating or not button.get_active():
            return
        self.config.chase_anchor = anchor
        self.on_change("chase_anchor")

    def _on_chase_margin_changed(self, scale: Gtk.Scale) -> None:
        if self._updating:
            return
        self.config.chase_margin = int(round(scale.get_value()))
        self.on_change("chase_margin")

    def _on_chase_scale_changed(self, scale: Gtk.Scale) -> None:
        if self._updating:
            return
        self.config.chase_scale = round(scale.get_value(), 2)
        self.on_change("chase_scale")

    def _on_record_warn_changed(self, scale: Gtk.Scale) -> None:
        if self._updating:
            return
        self.config.record_warn_minutes = int(round(scale.get_value()))
        self.on_change("record_warn_minutes")

    def _on_record_idle_changed(self, scale: Gtk.Scale) -> None:
        if self._updating:
            return
        self.config.record_idle_remind_sec = int(round(scale.get_value()))
        self.on_change("record_idle_remind_sec")

    def _on_record_anchor_toggled(self, button: Gtk.ToggleButton, anchor: str) -> None:
        if self._updating or not button.get_active():
            return
        self.config.record_anchor = anchor
        self.on_change("record_anchor")

    def _on_record_margin_changed(self, scale: Gtk.Scale) -> None:
        if self._updating:
            return
        self.config.record_margin = int(round(scale.get_value()))
        self.on_change("record_margin")

    def _on_record_scale_changed(self, scale: Gtk.Scale) -> None:
        if self._updating:
            return
        self.config.record_scale = round(scale.get_value(), 2)
        self.on_change("record_scale")

    def _reset(self) -> None:
        defaults = Config()
        for field in (
            "output",
            "anchor",
            "scale",
            "margin",
            "panel_alpha",
            "accent",
            "font",
            "show_numbers",
            "show_mouse",
            "show_m4",
            "show_m5",
            "mouse_device",
            "keyboard_device",
            "show_history",
            "history_anchor",
            "history_scale",
            "history_margin",
            "history_limit",
            "history_palette",
            "history_header",
            "show_chase",
            "chase_anchor",
            "chase_scale",
            "chase_margin",
            "chase_limit",
            "chase_stats",
            "chase_toggle_key",
            "chase_cancel_key",
            "chase_reset_key",
            "show_recording",
            "record_anchor",
            "record_scale",
            "record_margin",
            "record_toggle_key",
            "record_warn_minutes",
            "record_idle_remind_sec",
            "record_audio_experiment",
        ):
            setattr(self.config, field, getattr(defaults, field))
        self._load_controls()
        self.on_change("reset")
