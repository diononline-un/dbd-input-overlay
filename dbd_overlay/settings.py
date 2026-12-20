from __future__ import annotations

import math
import re
from collections.abc import Callable

import cairo
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Pango", "1.0")
gi.require_version("PangoCairo", "1.0")

from gi.repository import Gdk, GLib, Gtk, Pango, PangoCairo  # noqa: E402

Gtk4LayerShell = None
try:
    gi.require_version("Gtk4LayerShell", "1.0")
    from gi.repository import Gtk4LayerShell as _Gtk4LayerShell  # noqa: E402

    Gtk4LayerShell = _Gtk4LayerShell
except (ValueError, ImportError):
    pass

from .chase import F_KEYS  # noqa: E402
from .colors import parse_hex_color  # noqa: E402
from .config import Config  # noqa: E402
from .history import PALETTES  # noqa: E402
from .map_callout import MapCalloutState, MapCatalog  # noqa: E402
from .position import ANCHORS, anchor_origin, origin_to_ratios, resolve_origin  # noqa: E402
from .recorder import AUTO_START_MODES  # noqa: E402


def _layer_shell_usable() -> bool:
    return Gtk4LayerShell is not None and bool(Gtk4LayerShell.is_supported())

# Entity Tracker DESIGN.md v1.4 tokens:
# --bg: #09090b | --panel: #111114 | --panel-2: #18181c | --panel-hi: #232328
# --border: #26262c | --border-strong: #666670 | --focus: #f7f7f9
# --text-bright: #f7f7f9 | --text: #dedee3 | --text-dim: #9d9da9
# --blood: #ff334b | --good: #4fd08a | --loss: #ff6b76 | --survivor: #7fb2ff
# --corrected: #f0b243 | --hub-tracker: #b58cff

WINDOW_WIDTH = 656
WINDOW_HEIGHT = 736
CANVAS_WIDTH = 592
SNAP_EDGE_MARGIN_PX = 16
SNAP_RADIUS_CANVAS_PX = 11.0

PALETTE_LABELS = (
    "Entity Tracker (Green / Red)",
    "Monochrome",
    "Colour-blind (Blue / Orange)",
)

AUTO_START_LABELS = (
    "Pre-trial lobby (includes chat & offerings)",
    "Trial loading screen (before camera pan)",
)

# Canvas representation using official Entity Tracker semantic tokens
OVERLAY_ITEMS: tuple[tuple[str, str, tuple[float, float, float]], ...] = (
    ("input", "Input", (0.969, 0.969, 0.976)),     # --text-bright
    ("history", "Form", (0.498, 0.698, 1.000)),    # --survivor #7fb2ff
    ("chase", "Chase", (0.710, 0.549, 1.000)),     # --hub-tracker #b58cff
    ("record", "REC", (1.000, 0.200, 0.294)),      # --blood #ff334b
    ("map", "Map", (0.173, 0.812, 0.722)),         # --hub-learn #2ccfb8
)

# Swatches drawn directly from Entity Tracker DESIGN.md v1.4 palette
SWATCHES = (
    "#ff334b",  # --blood (Brand)
    "#4fd08a",  # --good
    "#7fb2ff",  # --survivor
    "#f0b243",  # --corrected
    "#b58cff",  # --hub-tracker
    "#2ccfb8",  # --hub-learn
    "#38c8e8",  # --hub-news
    "#c6e04a",  # --hub-play
    "#e6dcc3",  # --hub-community
    "#f7f7f9",  # --text-bright
)

HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}$")


def _rounded_rect(
    cr: cairo.Context, x: float, y: float, w: float, h: float, r: float
) -> None:
    r = min(r, w / 2.0, h / 2.0)
    cr.new_sub_path()
    cr.arc(x + w - r, y + r, r, -math.pi / 2, 0)
    cr.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
    cr.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
    cr.arc(x + r, y + r, r, math.pi, 3 * math.pi / 2)
    cr.close_path()


def _draw_et_overlays_mark(
     _area: Gtk.DrawingArea, cr: cairo.Context, width: int, height: int
) -> None:
    """Draw Entity Tracker's HubMark.overlays (24-grid screen + play signal) in --blood."""
    size = float(min(width, height))
    cr.save()
    cr.translate((width - size) / 2.0, (height - size) / 2.0)
    cr.scale(size / 24.0, size / 24.0)
    cr.set_source_rgba(1.000, 0.200, 0.294, 1.0)  # --blood #ff334b

    cr.set_fill_rule(cairo.FILL_RULE_EVEN_ODD)
    _rounded_rect(cr, 2.5, 3.5, 19.0, 14.0, 1.5)
    cr.new_sub_path()
    cr.rectangle(5.1, 6.1, 13.8, 8.8)
    cr.new_sub_path()
    cr.move_to(9.3, 7.7)
    cr.line_to(14.9, 10.5)
    cr.line_to(9.3, 13.3)
    cr.close_path()
    cr.fill()

    cr.set_fill_rule(cairo.FILL_RULE_WINDING)
    cr.rectangle(10.5, 17.5, 3.0, 1.6)
    cr.rectangle(7.0, 19.0, 10.0, 2.0)
    cr.fill()
    cr.restore()


def _draw_et_brand_diamond(
    _area: Gtk.DrawingArea, cr: cairo.Context, width: int, height: int
) -> None:
    """Draw the Entity Tracker HUD Clairvoyance-Hexagon vector sigil."""
    from .render import draw_hud_sigil

    draw_hud_sigil(cr, width / 2.0, height / 2.0, min(width, height) * 0.96)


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
        get_overlay_dimensions: Callable[[], dict[str, tuple[int, int]]] | None = None,
        keyring_available: bool = True,
        initial_history_status: str = "",
        has_saved_token: bool = False,
        map_catalog: MapCatalog | None = None,
        map_state: MapCalloutState | None = None,
        on_map_action: Callable[[str], None] | None = None,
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
        self._get_overlay_dimensions = get_overlay_dimensions
        self.keyring_available = keyring_available
        self._has_saved_token = has_saved_token
        self._initial_history_status = initial_history_status
        self.map_catalog = map_catalog
        self.map_state = map_state
        self.on_map_action = on_map_action
        self._map_variant_indices: list[int] = [0]
        self._updating = False
        self._selected_item = "input"
        self._drag_item: str | None = None
        self._drag_start_origin: tuple[float, float] = (0.0, 0.0)
        self._hover_item: str | None = None
        self._hover_snap: str | None = None

        self._switches: dict[str, list[Gtk.Switch]] = {}
        self._item_select_buttons: dict[str, Gtk.ToggleButton] = {}
        self._hotkey_dropdowns: dict[str, Gtk.DropDown] = {}
        self._swatch_buttons: list[tuple[str, Gtk.Button]] = []
        self._tab_buttons: dict[str, Gtk.ToggleButton] = {}

        self.window = Gtk.Window(application=app)
        self.window.add_css_class("et-window")
        self.window.set_title("Entity Tracker HUD")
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

    def set_monitor(self, monitor: Gdk.Monitor | None) -> None:
        self.monitor = monitor
        self._update_canvas_aspect()
        self.canvas.queue_draw()

    def present(self) -> None:
        if _layer_shell_usable():
            Gtk4LayerShell.set_keyboard_mode(self.window, Gtk4LayerShell.KeyboardMode.EXCLUSIVE)
        self.refresh_map_preview()
        self.canvas.queue_draw()
        self.window.present()
        GLib.idle_add(self._focus_first)

    def _focus_first(self) -> bool:
        self.monitor_dropdown.grab_focus()
        return GLib.SOURCE_REMOVE

    def hide(self) -> None:
        if _layer_shell_usable():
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
            f"button.swatch-{index} {{ background-color: {color}; background-image: none; }}"
            for index, color in enumerate(SWATCHES)
        )
        # Bound strictly to Entity Tracker DESIGN.md v1.21 (Seamless Tiling Architecture):
        # 0 px border-radius across all spaces, segments, controls, inputs, switches & swatches;
        # flush 1 px --border (#26262c) seams; docked 2nd-row segment bar with 2 px --blood bar.
        css = (
            "window.et-window {"
            " background-color: #09090b;"
            " color: #dedee3;"
            " border-radius: 0px;"
            " border: 1px solid #26262c;"
            "}"
            ".et-topbar {"
            " background-color: #0a0a0c;"
            " border-bottom: 1px solid #26262c;"
            " border-radius: 0px;"
            " padding: 10px 16px;"
            "}"
            ".et-brand {"
            " font-size: 13px; font-weight: 700; letter-spacing: 2px; color: #f7f7f9;"
            "}"
            ".et-brand-accent {"
            " font-size: 13px; font-weight: 700; letter-spacing: 2px; color: #ff334b;"
            "}"
            ".et-brand-hud {"
            " font-size: 10px; font-weight: 700; letter-spacing: 1.5px; color: #f7f7f9;"
            " background-color: #18181c; border: 1px solid #666670; border-radius: 0px;"
            " padding: 1px 6px;"
            "}"
            ".et-dock-bar {"
            " background-color: #111114;"
            " border-bottom: 1px solid #26262c;"
            " padding: 0px;"
            "}"
            "button.et-dock-seg {"
            " min-height: 36px;"
            " padding: 0 12px;"
            " border-radius: 0px;"
            " background-color: #111114;"
            " background-image: none;"
            " border: none;"
            " border-right: 1px solid #26262c;"
            " color: #dedee3;"
            " font-size: 13px;"
            " font-weight: 600;"
            "}"
            "button.et-dock-seg.is-last {"
            " border-right: none;"
            "}"
            "button.et-dock-seg:hover {"
            " background-color: #18181c;"
            " color: #f7f7f9;"
            "}"
            "button.et-dock-seg:checked {"
            " background-color: #3d1018;"
            " color: #f7f7f9;"
            " box-shadow: inset 0 -2px 0 #ff334b;"
            "}"
            ".et-head-band {"
            " background-color: #111114;"
            " border-bottom: 1px solid #26262c;"
            " padding: 12px 16px;"
            "}"
            ".et-hub-h1 {"
            " font-size: 20px; font-weight: 800; color: #f7f7f9;"
            "}"
            ".et-hub-lead {"
            " font-size: 13px; color: #9d9da9;"
            "}"
            ".et-section-head {"
            " font-size: 14px; font-weight: 650; color: #f7f7f9;"
            "}"
            ".et-label {"
            " font-size: 12px; font-weight: 600; letter-spacing: 1.4px; color: #9d9da9;"
            "}"
            ".et-body {"
            " font-size: 14px; color: #dedee3;"
            "}"
            ".et-muted {"
            " font-size: 12px; color: #9d9da9;"
            "}"
            ".et-live-pill {"
            " background-color: #18181c;"
            " border: 1px solid #26262c;"
            " border-radius: 0px;"
            " padding: 4px 10px;"
            " font-size: 12px;"
            " color: #9d9da9;"
            "}"
            ".et-live-pill.is-live {"
            " color: #dedee3;"
            " border-color: rgba(79, 208, 138, 0.55);"
            "}"
            ".et-space {"
            " background-color: #111114;"
            " border-bottom: 1px solid #26262c;"
            " border-radius: 0px;"
            " padding: 0px;"
            "}"
            ".et-space-head {"
            " background-color: #18181c;"
            " border-bottom: 1px solid #26262c;"
            " padding: 8px 16px;"
            "}"
            ".et-space-body {"
            " padding: 12px 16px;"
            "}"
            ".et-tile-cell {"
            " background-color: #18181c;"
            " border: 1px solid #26262c;"
            " border-radius: 0px;"
            " padding: 0 8px 0 0;"
            "}"
            ".et-footer {"
            " border-top: 1px solid #26262c;"
            " padding: 10px 16px;"
            " background-color: #111114;"
            " border-radius: 0px;"
            "}"
            "button.et-pill {"
            " min-height: 32px;"
            " padding: 0 12px;"
            " border-radius: 0px;"
            " background-color: #18181c;"
            " background-image: none;"
            " border: 1px solid #666670;"
            " color: #dedee3;"
            " font-size: 13px;"
            " font-weight: 600;"
            "}"
            "button.et-pill.is-tile-btn {"
            " border: none;"
            " border-right: 1px solid #26262c;"
            "}"
            "button.et-pill:hover {"
            " background-color: #232328;"
            " color: #f7f7f9;"
            "}"
            "button.et-pill:checked {"
            " background-color: #3d1018;"
            " border-color: #ff334b;"
            " color: #f7f7f9;"
            " box-shadow: inset 0 -2px 0 #ff334b;"
            "}"
            "button.et-pill-danger {"
            " min-height: 32px;"
            " padding: 0 12px;"
            " border-radius: 0px;"
            " background-color: #18181c;"
            " background-image: none;"
            " border: 1px solid #8b0a1a;"
            " color: #ff6b76;"
            " font-size: 13px;"
            " font-weight: 600;"
            "}"
            "button.et-pill-danger:hover {"
            " background-color: #2b0d13;"
            " border-color: #ff334b;"
            " color: #f7f7f9;"
            "}"
            "button.et-close {"
            " min-width: 32px; min-height: 32px; padding: 0;"
            " border-radius: 0px;"
            " background-color: transparent; background-image: none;"
            " border: 1px solid transparent; color: #9d9da9; font-size: 16px;"
            "}"
            "button.et-close:hover {"
            " background-color: #232328; border-color: #666670; color: #f7f7f9;"
            "}"
            "entry, passwordentry, dropdown > button {"
            " background-color: #18181c;"
            " background-image: none;"
            " border: 1px solid #666670;"
            " border-radius: 0px;"
            " color: #dedee3;"
            " min-height: 32px;"
            " font-size: 13px;"
            "}"
            "dropdown > button:hover {"
            " background-color: #232328;"
            " color: #f7f7f9;"
            "}"
            "popover.background > contents {"
            " background-color: #111114;"
            " border: 1px solid #666670;"
            " border-radius: 0px;"
            " color: #dedee3;"
            "}"
            "switch {"
            " background-color: #18181c;"
            " border: 1px solid #666670;"
            " border-radius: 0px;"
            "}"
            "switch:checked {"
            " background-color: #3d1018;"
            " border-color: #ff334b;"
            "}"
            "switch slider {"
            " background-color: #f7f7f9;"
            " background-image: none;"
            " border-radius: 0px;"
            "}"
            "scale trough {"
            " background-color: #232328;"
            " border-radius: 0px;"
            " min-height: 8px;"
            "}"
            "scale highlight {"
            " background-color: #ff334b;"
            " border-radius: 0px;"
            "}"
            "scale slider {"
            " min-width: 14px; min-height: 16px;"
            " border-radius: 0px;"
            " background-color: #f7f7f9;"
            " background-image: none;"
            " border: 2px solid #09090b;"
            "}"
            "scale value {"
            " color: #f7f7f9; font-size: 13px; font-weight: 600;"
            "}"
            "button.swatch {"
            " min-width: 24px; min-height: 24px; border-radius: 0px;"
            " padding: 0; border: 1px solid #26262c;"
            "}"
            "button.swatch.selected { border: 2px solid #f7f7f9; }"
            "button:focus-visible, entry:focus-visible, switch:focus-visible, scale:focus-visible {"
            " outline: 2px solid #f7f7f9;"
            " outline-offset: 2px;"
            "}"
            f"\n{swatch_rules}"
        )
        provider = Gtk.CssProvider()
        provider.load_from_data(css.encode("utf-8"))
        Gtk.StyleContext.add_provider_for_display(
            display, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
        )

    def _make_scale(
        self,
        low: float,
        high: float,
        step: float,
        digits: int,
        callback: Callable[[Gtk.Scale], None],
        scroll_parent: Gtk.ScrolledWindow,
    ) -> Gtk.Scale:
        """Create a Gtk.Scale that never hijacks mouse-wheel scrolling."""
        scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, low, high, step)
        scale.set_draw_value(True)
        scale.set_value_pos(Gtk.PositionType.RIGHT)
        scale.set_digits(digits)
        scale.set_hexpand(True)
        scale.connect("value-changed", callback)

        wheel_guard = Gtk.EventControllerScroll.new(Gtk.EventControllerScrollFlags.BOTH_AXES)
        wheel_guard.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)

        def _on_wheel(_ctrl: Gtk.EventControllerScroll, _dx: float, dy: float) -> bool:
            vadj = scroll_parent.get_vadjustment()
            if vadj is not None and dy != 0.0:
                step_px = max(36.0, vadj.get_step_increment() or 48.0)
                upper = max(vadj.get_lower(), vadj.get_upper() - vadj.get_page_size())
                target = max(vadj.get_lower(), min(upper, vadj.get_value() + dy * step_px))
                vadj.set_value(target)
            return True

        wheel_guard.connect("scroll", _on_wheel)
        scale.add_controller(wheel_guard)
        return scale

    def _build_content(self) -> Gtk.Widget:
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)

        # Entity Tracker Topbar (.topbar): brand diamond + ENTITY TRACKER + live-pill + Monitor + Close
        topbar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        topbar.add_css_class("et-topbar")

        brand_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        diamond = Gtk.DrawingArea()
        diamond.set_content_width(22)
        diamond.set_content_height(22)
        diamond.set_valign(Gtk.Align.CENTER)
        diamond.set_draw_func(_draw_et_brand_diamond)
        brand_box.append(diamond)

        brand_lbl = Gtk.Label(label="ENTITY", xalign=0)
        brand_lbl.add_css_class("et-brand")
        brand_box.append(brand_lbl)

        brand_acc = Gtk.Label(label="TRACKER", xalign=0)
        brand_acc.add_css_class("et-brand-accent")
        brand_box.append(brand_acc)

        brand_hud = Gtk.Label(label="HUD", xalign=0)
        brand_hud.add_css_class("et-brand-hud")
        brand_hud.set_valign(Gtk.Align.CENTER)
        brand_box.append(brand_hud)
        brand_box.set_hexpand(True)
        topbar.append(brand_box)

        self.live_pill_lbl = Gtk.Label(label="■ API synced" if self._has_saved_token else "□ Local mode")
        self.live_pill_lbl.add_css_class("et-live-pill")
        if self._has_saved_token:
            self.live_pill_lbl.add_css_class("is-live")
        topbar.append(self.live_pill_lbl)

        self.monitor_dropdown = Gtk.DropDown.new_from_strings(self._monitor_labels())
        self.monitor_dropdown.set_tooltip_text("Target display")
        self.monitor_dropdown.connect("notify::selected", self._on_monitor_changed)
        topbar.append(self.monitor_dropdown)

        close = Gtk.Button(label="×")
        close.add_css_class("et-close")
        close.set_can_focus(False)
        close.set_tooltip_text("Close settings (Esc)")
        close.connect("clicked", lambda _button: self.hide())
        topbar.append(close)

        top_handle = Gtk.WindowHandle()
        top_handle.set_child(topbar)
        outer.append(top_handle)

        # Docked 2nd-row HubDockNav segmented strip (DESIGN.md v1.21 §5 & §6: 0 px, 1 px seams, 36 px height)
        tab_defs = (
            ("layout", "Layout"),
            ("recording", "Recording"),
            ("input_chase", "Input & chase"),
            ("history", "Recent form"),
            ("maps", "Callouts"),
        )
        tab_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        tab_bar.add_css_class("et-dock-bar")
        first_tab: Gtk.ToggleButton | None = None
        for idx, (tab_id, tab_title) in enumerate(tab_defs):
            btn = Gtk.ToggleButton(label=tab_title)
            btn.add_css_class("et-dock-seg")
            if idx == len(tab_defs) - 1:
                btn.add_css_class("is-last")
            btn.set_hexpand(True)
            if first_tab is None:
                first_tab = btn
                btn.set_active(True)
            else:
                btn.set_group(first_tab)
            btn.connect("toggled", self._on_tab_toggled, tab_id)
            tab_bar.append(btn)
            self._tab_buttons[tab_id] = btn
        outer.append(tab_bar)

        # Flush PageHead band docked directly under HubDockNav (DESIGN.md v1.21 §5)
        head_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        head_box.add_css_class("et-head-band")
        title_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        hub_mark = Gtk.DrawingArea()
        hub_mark.set_content_width(22)
        hub_mark.set_content_height(22)
        hub_mark.set_valign(Gtk.Align.CENTER)
        hub_mark.set_draw_func(_draw_et_overlays_mark)
        title_row.append(hub_mark)

        h1 = Gtk.Label(label="Desktop Overlays", xalign=0)
        h1.add_css_class("et-hub-h1")
        title_row.append(h1)
        head_box.append(title_row)

        lead = Gtk.Label(
            label="Position every HUD element on your display, auto-record full trials, view 1–12 clock callout maps and sync recent form",
            xalign=0,
        )
        lead.add_css_class("et-hub-lead")
        lead.set_wrap(True)
        head_box.append(lead)
        outer.append(head_box)

        # Flush edge-to-edge Space-Board stack
        self.stack = Gtk.Stack()
        self.stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self.stack.set_transition_duration(120)
        self.stack.set_vexpand(True)
        outer.append(self.stack)

        self.stack.add_named(self._build_layout_tab(), "layout")
        self.stack.add_named(self._build_recording_tab(), "recording")
        self.stack.add_named(self._build_input_chase_tab(), "input_chase")
        self.stack.add_named(self._build_history_tab(), "history")
        self.stack.add_named(self._build_maps_tab(), "maps")

        # Footer
        footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        footer.add_css_class("et-footer")
        self.status = Gtk.Label(label="Changes apply live and save automatically", xalign=0)
        self.status.add_css_class("et-muted")
        self.status.set_hexpand(True)
        footer.append(self.status)

        reset = Gtk.Button(label="Reset defaults")
        reset.add_css_class("et-pill")
        reset.connect("clicked", lambda _button: self._reset())
        footer.append(reset)

        quit_button = Gtk.Button(label="Quit overlay")
        quit_button.add_css_class("et-pill-danger")
        quit_button.connect("clicked", lambda _button: self.on_quit())
        footer.append(quit_button)

        close_button = Gtk.Button(label="Done")
        close_button.add_css_class("et-pill")
        close_button.connect("clicked", lambda _button: self.hide())
        footer.append(close_button)
        outer.append(footer)

        return outer

    def _wrap_tab(self) -> tuple[Gtk.ScrolledWindow, Gtk.Box]:
        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroll.set_vexpand(True)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        scroll.set_child(box)
        return scroll, box

    def _space(self, title: str, right_widget: Gtk.Widget | None = None, *, rubric: bool = False) -> tuple[Gtk.Box, Gtk.Box]:
        """Create a flush 0 px tiled Space with a --panel-2 header band and 1 px --border seams."""
        outer_space = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        outer_space.add_css_class("et-space")

        head = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        head.add_css_class("et-space-head")
        head_lbl = self._rubric(title) if rubric else self._section_head(title)
        head_lbl.set_hexpand(True)
        head.append(head_lbl)
        if right_widget is not None:
            head.append(right_widget)
        outer_space.append(head)

        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        content.add_css_class("et-space-body")
        outer_space.append(content)
        return outer_space, content

    def _section_head(self, title: str) -> Gtk.Label:
        label = Gtk.Label(label=title, xalign=0)
        label.add_css_class("et-section-head")
        return label

    def _rubric(self, title: str) -> Gtk.Label:
        label = Gtk.Label(label=title.upper(), xalign=0)
        label.add_css_class("et-label")
        return label

    def _build_layout_tab(self) -> Gtk.Widget:
        scroll, box = self._wrap_tab()

        hint_lbl = Gtk.Label(label="Hold Shift to bypass snap", xalign=1)
        hint_lbl.add_css_class("et-muted")
        canvas_space, canvas_card = self._space(
            "Display layout · drag freely or click snap points",
            hint_lbl,
            rubric=True,
        )

        self.canvas = Gtk.DrawingArea()
        self._update_canvas_aspect()
        self.canvas.set_halign(Gtk.Align.CENTER)
        self.canvas.set_draw_func(self._draw_canvas)

        drag = Gtk.GestureDrag()
        drag.connect("drag-begin", self._on_canvas_drag_begin)
        drag.connect("drag-update", self._on_canvas_drag_update)
        drag.connect("drag-end", self._on_canvas_drag_end)
        self.canvas.add_controller(drag)

        motion = Gtk.EventControllerMotion()
        motion.connect("motion", self._on_canvas_motion)
        motion.connect("leave", self._on_canvas_leave)
        self.canvas.add_controller(motion)

        canvas_card.append(self.canvas)

        # Element selector tiles + live visibility switches (sharp 0 px tiled grid)
        selector_grid = Gtk.Grid(row_spacing=4, column_spacing=4)
        selector_grid.set_column_homogeneous(True)
        first_item_btn: Gtk.ToggleButton | None = None
        toggle_fields = {
            "history": "show_history",
            "chase": "show_chase",
            "record": "show_recording",
            "map": "show_map",
        }
        for idx, (item_id, label_text, _rgb) in enumerate(OVERLAY_ITEMS):
            pill_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            pill_box.add_css_class("et-tile-cell")
            pill_box.set_hexpand(True)
            sel_btn = Gtk.ToggleButton(label=label_text)
            sel_btn.add_css_class("et-pill")
            sel_btn.add_css_class("is-tile-btn")
            sel_btn.set_hexpand(True)
            if first_item_btn is None:
                first_item_btn = sel_btn
                sel_btn.set_active(True)
            else:
                sel_btn.set_group(first_item_btn)
            sel_btn.connect("toggled", self._on_item_selected, item_id)
            self._item_select_buttons[item_id] = sel_btn
            pill_box.append(sel_btn)

            if item_id in toggle_fields:
                field = toggle_fields[item_id]
                sw = Gtk.Switch()
                sw.set_valign(Gtk.Align.CENTER)
                sw.set_tooltip_text(f"Toggle {label_text} overlay")
                sw.connect("notify::active", self._on_switch_changed, field, sw)
                self._switches.setdefault(field, []).append(sw)
                pill_box.append(sw)
            selector_grid.attach(pill_box, idx % 3, idx // 3, 1, 1)

        canvas_card.append(selector_grid)
        box.append(canvas_space)

        # Unified Size Space: Master Scale (all together) + Selected Element Scale
        size_space, size_card = self._space(
            "Scale · all elements together or individual element",
            rubric=True,
        )

        master_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        master_lbl = Gtk.Label(label="Master scale (all)", xalign=0)
        master_lbl.add_css_class("et-body")
        master_lbl.set_width_chars(18)
        self.master_scale_widget = self._make_scale(
            0.6, 2.0, 0.05, 2, self._on_master_scale_changed, scroll
        )
        master_reset_btn = Gtk.Button(label="1.0×")
        master_reset_btn.add_css_class("et-pill")
        master_reset_btn.set_tooltip_text("Reset master scale to 1.0×")
        master_reset_btn.connect("clicked", self._on_master_reset_clicked)
        master_row.append(master_lbl)
        master_row.append(self.master_scale_widget)
        master_row.append(master_reset_btn)
        size_card.append(master_row)

        item_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        self.item_scale_label = Gtk.Label(label="Element: Input", xalign=0)
        self.item_scale_label.add_css_class("et-body")
        self.item_scale_label.set_width_chars(18)
        self.item_scale_widget = self._make_scale(
            0.6, 2.0, 0.05, 2, self._on_item_scale_changed, scroll
        )
        equalize_btn = Gtk.Button(label="Match all")
        equalize_btn.add_css_class("et-pill")
        equalize_btn.set_tooltip_text("Set all five individual element scales to 1.0×")
        equalize_btn.connect("clicked", self._on_equalize_scales_clicked)
        item_row.append(self.item_scale_label)
        item_row.append(self.item_scale_widget)
        item_row.append(equalize_btn)
        size_card.append(item_row)

        box.append(size_space)
        return scroll

    def _build_recording_tab(self) -> Gtk.Widget:
        scroll, box = self._wrap_tab()

        auto_space, auto_card = self._space("Automatic trial capture")
        auto_card.append(
            self._switch_row(
                "Show recording badge & enable hotkey",
                "show_recording",
            )
        )
        auto_card.append(
            self._switch_row(
                "Auto-record from Dead by Daylight audio",
                "record_auto_audio",
            )
        )

        mode_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        mode_lbl = Gtk.Label(label="Start capture on", xalign=0)
        mode_lbl.add_css_class("et-body")
        mode_lbl.set_hexpand(True)
        self.auto_start_dropdown = Gtk.DropDown.new_from_strings(list(AUTO_START_LABELS))
        self.auto_start_dropdown.connect("notify::selected", self._on_auto_start_changed)
        mode_row.append(mode_lbl)
        mode_row.append(self.auto_start_dropdown)
        auto_card.append(mode_row)

        min_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        min_lbl = Gtk.Label(label="Auto-delete clips shorter than (min, 0 = off)", xalign=0)
        min_lbl.add_css_class("et-body")
        min_lbl.set_hexpand(True)
        self.record_min_scale = self._make_scale(
            0.0, 10.0, 0.5, 1, self._on_record_min_changed, scroll
        )
        min_row.append(min_lbl)
        min_row.append(self.record_min_scale)
        auto_card.append(min_row)

        auto_hint = Gtk.Label(
            label="Stops when you leave the post-trial tally screen — dodged lobbies and short clips below the threshold are deleted immediately instead of uploading",
            xalign=0,
        )
        auto_hint.add_css_class("et-muted")
        auto_hint.set_wrap(True)
        auto_card.append(auto_hint)
        box.append(auto_space)

        ctrl_space, ctrl_card = self._space("Manual override & duration cues")

        rec_hk_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        rec_hk_label = Gtk.Label(label="Manual start / stop hotkey", xalign=0)
        rec_hk_label.add_css_class("et-body")
        rec_hk_label.set_hexpand(True)
        rec_dropdown = Gtk.DropDown.new_from_strings(list(F_KEYS))
        rec_dropdown.connect("notify::selected", self._on_hotkey_changed, "record_toggle_key")
        rec_hk_row.append(rec_hk_label)
        rec_hk_row.append(rec_dropdown)
        self._hotkey_dropdowns["record_toggle_key"] = rec_dropdown
        ctrl_card.append(rec_hk_row)

        rec_warn_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        rec_warn_label = Gtk.Label(label="Amber duration cue after (minutes)", xalign=0)
        rec_warn_label.add_css_class("et-body")
        rec_warn_label.set_hexpand(True)
        self.record_warn_scale = self._make_scale(
            1, 30, 1, 0, self._on_record_warn_changed, scroll
        )
        rec_warn_row.append(rec_warn_label)
        rec_warn_row.append(self.record_warn_scale)
        ctrl_card.append(rec_warn_row)

        rec_idle_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        rec_idle_label = Gtk.Label(label="Pulse idle reminder after (seconds, manual mode)", xalign=0)
        rec_idle_label.add_css_class("et-body")
        rec_idle_label.set_hexpand(True)
        self.record_idle_scale = self._make_scale(
            15, 600, 15, 0, self._on_record_idle_changed, scroll
        )
        rec_idle_row.append(rec_idle_label)
        rec_idle_row.append(self.record_idle_scale)
        ctrl_card.append(rec_idle_row)

        box.append(ctrl_space)
        return scroll

    def _build_input_chase_tab(self) -> Gtk.Widget:
        scroll, box = self._wrap_tab()

        style_space, style_card = self._space("Input HUD & surface")

        swatch_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        for index, color in enumerate(SWATCHES):
            button = Gtk.Button()
            button.add_css_class("swatch")
            button.add_css_class(f"swatch-{index}")
            button.set_tooltip_text(color)
            button.connect("clicked", self._on_swatch_clicked, color)
            swatch_row.append(button)
            self._swatch_buttons.append((color, button))

        self.hex_entry = Gtk.Entry()
        self.hex_entry.set_max_length(7)
        self.hex_entry.set_width_chars(8)
        self.hex_entry.set_placeholder_text("#ff334b")
        self.hex_entry.set_halign(Gtk.Align.END)
        self.hex_entry.set_hexpand(True)
        self.hex_entry.connect("changed", self._on_hex_changed)
        swatch_row.append(self.hex_entry)
        style_card.append(swatch_row)

        alpha_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        alpha_lbl = Gtk.Label(label="Card background opacity (%)", xalign=0)
        alpha_lbl.add_css_class("et-body")
        alpha_lbl.set_hexpand(True)
        self.alpha_scale = self._make_scale(0, 100, 1, 0, self._on_alpha_changed, scroll)
        alpha_row.append(alpha_lbl)
        alpha_row.append(self.alpha_scale)
        style_card.append(alpha_row)

        toggles_grid = Gtk.Grid(row_spacing=8, column_spacing=24)
        for idx, (title_txt, field) in enumerate(
            (
                ("Number row 1–5", "show_numbers"),
                ("Mouse cluster", "show_mouse"),
                ("Side button M4", "show_m4"),
                ("Side button M5", "show_m5"),
            )
        ):
            row = self._switch_row(title_txt, field)
            row.set_hexpand(True)
            toggles_grid.attach(row, idx % 2, idx // 2, 1, 1)
        style_card.append(toggles_grid)
        box.append(style_space)

        chase_space, chase_card = self._space("Chase stopwatch")
        for title_text, field in (
            ("Start / stop hotkey", "chase_toggle_key"),
            ("Cancel current chase", "chase_cancel_key"),
            ("Reset session history", "chase_reset_key"),
        ):
            hk_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
            hk_label = Gtk.Label(label=title_text, xalign=0)
            hk_label.add_css_class("et-body")
            hk_label.set_hexpand(True)
            dropdown = Gtk.DropDown.new_from_strings(list(F_KEYS))
            dropdown.connect("notify::selected", self._on_hotkey_changed, field)
            hk_row.append(hk_label)
            hk_row.append(dropdown)
            if field == "chase_reset_key":
                clear_chases_btn = Gtk.Button(label="Clear now")
                clear_chases_btn.add_css_class("et-pill")
                clear_chases_btn.connect("clicked", self._on_clear_chases_clicked)
                hk_row.append(clear_chases_btn)
            self._hotkey_dropdowns[field] = dropdown
            chase_card.append(hk_row)

        chase_limit_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        chase_limit_label = Gtk.Label(label="Recent chase chips shown", xalign=0)
        chase_limit_label.add_css_class("et-body")
        chase_limit_label.set_hexpand(True)
        self.chase_limit_scale = self._make_scale(
            1, 15, 1, 0, self._on_chase_limit_changed, scroll
        )
        chase_limit_row.append(chase_limit_label)
        chase_limit_row.append(self.chase_limit_scale)
        chase_card.append(chase_limit_row)

        chase_card.append(self._switch_row("Summary strip (# · avg · best)", "chase_stats"))
        box.append(chase_space)
        return scroll

    def _build_history_tab(self) -> Gtk.Widget:
        scroll, box = self._wrap_tab()

        hist_space, hist_card = self._space("Entity Tracker account link")

        token_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.token_entry = Gtk.PasswordEntry()
        self.token_entry.set_show_peek_icon(True)
        self.token_entry.set_hexpand(True)
        self.token_entry.connect("activate", self._on_token_save_clicked)
        token_row.append(self.token_entry)

        self.token_save_btn = Gtk.Button(label="Save to keyring")
        self.token_save_btn.add_css_class("et-pill")
        self.token_save_btn.connect("clicked", self._on_token_save_clicked)
        token_row.append(self.token_save_btn)

        self.token_clear_btn = Gtk.Button(label="Remove")
        self.token_clear_btn.add_css_class("et-pill-danger")
        self.token_clear_btn.connect("clicked", self._on_token_clear_clicked)
        token_row.append(self.token_clear_btn)
        hist_card.append(token_row)

        self.history_status = Gtk.Label(xalign=0)
        self.history_status.add_css_class("et-muted")
        self.history_status.set_wrap(True)
        hist_card.append(self.history_status)
        box.append(hist_space)

        disp_space, disp_card = self._space("Recent form strip")

        palette_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        palette_label = Gtk.Label(label="Result colours", xalign=0)
        palette_label.add_css_class("et-body")
        palette_label.set_hexpand(True)
        self.palette_dropdown = Gtk.DropDown.new_from_strings(list(PALETTE_LABELS))
        self.palette_dropdown.connect("notify::selected", self._on_palette_changed)
        palette_row.append(palette_label)
        palette_row.append(self.palette_dropdown)
        disp_card.append(palette_row)

        limit_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        limit_label = Gtk.Label(label="Trials shown", xalign=0)
        limit_label.add_css_class("et-body")
        limit_label.set_hexpand(True)
        self.history_limit_scale = self._make_scale(
            5, 45, 1, 0, self._on_history_limit_changed, scroll
        )
        limit_row.append(limit_label)
        limit_row.append(self.history_limit_scale)
        disp_card.append(limit_row)

        disp_card.append(self._switch_row("Show header (Recent form · W–L)", "history_header"))
        box.append(disp_space)
        return scroll

    def _build_maps_tab(self) -> Gtk.Widget:
        scroll, box = self._wrap_tab()

        cfg_space, cfg_card = self._space("Comp clock callout overlay")
        cfg_card.append(self._switch_row("Show map callout overlay", "show_map"))
        cfg_card.append(
            self._switch_row("Auto-detect map on trial spawn (audio + banner OCR)", "map_auto_detect")
        )
        cfg_card.append(
            self._switch_row("Include Custom / Comp map variants", "map_custom_variants")
        )

        picker_hk_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        picker_hk_lbl = Gtk.Label(label="Type-to-filter picker hotkey", xalign=0)
        picker_hk_lbl.add_css_class("et-body")
        picker_hk_lbl.set_hexpand(True)
        picker_dropdown = Gtk.DropDown.new_from_strings(list(F_KEYS))
        picker_dropdown.connect("notify::selected", self._on_hotkey_changed, "map_picker_key")
        picker_hk_row.append(picker_hk_lbl)
        picker_hk_row.append(picker_dropdown)
        self._hotkey_dropdowns["map_picker_key"] = picker_dropdown
        cfg_card.append(picker_hk_row)
        box.append(cfg_space)

        prev_space, prev_card = self._space("Live map preview & override")

        realm_names = (
            [r.name for r in self.map_catalog.realms]
            if (self.map_catalog and self.map_catalog.realms)
            else ["No realms loaded"]
        )
        r_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        r_lbl = Gtk.Label(label="Realm", xalign=0)
        r_lbl.add_css_class("et-body")
        r_lbl.set_hexpand(True)
        self.map_realm_dropdown = Gtk.DropDown.new_from_strings(realm_names)
        self.map_realm_dropdown.connect("notify::selected", self._on_preview_realm_changed)
        r_row.append(r_lbl)
        r_row.append(self.map_realm_dropdown)
        prev_card.append(r_row)

        m_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        m_lbl = Gtk.Label(label="Map", xalign=0)
        m_lbl.add_css_class("et-body")
        m_lbl.set_hexpand(True)
        self.map_name_dropdown = Gtk.DropDown.new_from_strings(["—"])
        self.map_name_dropdown.connect("notify::selected", self._on_preview_map_changed)
        m_row.append(m_lbl)
        m_row.append(self.map_name_dropdown)
        prev_card.append(m_row)

        v_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        v_lbl = Gtk.Label(label="Variant", xalign=0)
        v_lbl.add_css_class("et-body")
        v_lbl.set_hexpand(True)
        self.map_variant_dropdown = Gtk.DropDown.new_from_strings(["I"])
        self.map_variant_dropdown.connect("notify::selected", self._on_preview_variant_changed)
        v_row.append(v_lbl)
        v_row.append(self.map_variant_dropdown)
        prev_card.append(v_row)

        act_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.map_flip_btn = Gtk.Button(label="180° Flip")
        self.map_flip_btn.add_css_class("et-pill")
        self.map_flip_btn.connect("clicked", self._on_map_flip_clicked)
        act_row.append(self.map_flip_btn)

        self.map_idle_btn = Gtk.Button(label="Waiting (idle)")
        self.map_idle_btn.add_css_class("et-pill")
        self.map_idle_btn.connect("clicked", self._on_map_idle_clicked)
        act_row.append(self.map_idle_btn)

        self.map_rescan_btn = Gtk.Button(label="Scan banner now")
        self.map_rescan_btn.add_css_class("et-pill")
        self.map_rescan_btn.connect("clicked", self._on_map_rescan_clicked)
        act_row.append(self.map_rescan_btn)
        prev_card.append(act_row)

        self.map_status_label = Gtk.Label(label="Waiting for trial", xalign=0)
        self.map_status_label.add_css_class("et-muted")
        self.map_status_label.set_wrap(True)
        prev_card.append(self.map_status_label)
        box.append(prev_space)

        ref_space, ref_card = self._space("Numpad blind controls (in-game)")
        grid = Gtk.Grid(row_spacing=6, column_spacing=18)
        grid.set_column_homogeneous(True)
        bindings = (
            ("KP7 / KP9", "Prev / next Realm"),
            ("KP4 / KP6", "Prev / next Map"),
            ("KP1 / KP3", "Prev / next Variant"),
            ("KP5", "180° clock & shack flip"),
            ("KP8", "Scan spawn banner now"),
            ("KP0", "Hide / show in trial"),
            ("KP2", "Reset to waiting"),
            ("F5 / KP.", "Type-to-filter (1–5 pick)"),
        )
        for idx, (keys_txt, desc_txt) in enumerate(bindings):
            cell = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            k_lbl = Gtk.Label(label=keys_txt, xalign=0)
            k_lbl.add_css_class("et-label")
            k_lbl.set_width_chars(10)
            d_lbl = Gtk.Label(label=desc_txt, xalign=0)
            d_lbl.add_css_class("et-muted")
            cell.append(k_lbl)
            cell.append(d_lbl)
            grid.attach(cell, idx % 2, idx // 2, 1, 1)
        ref_card.append(grid)
        box.append(ref_space)

        return scroll

    # ── Screen Canvas Geometry & Drawing ───────────────────────────────────

    def _monitor_size(self) -> tuple[int, int]:
        if self.monitor is not None:
            geom = self.monitor.get_geometry()
            if geom.width > 0 and geom.height > 0:
                return geom.width, geom.height
        return 2560, 1440

    def _update_canvas_aspect(self) -> None:
        mon_w, mon_h = self._monitor_size()
        aspect = mon_h / max(1.0, float(mon_w))
        canvas_h = max(204, min(332, int(round(CANVAS_WIDTH * aspect))))
        self.canvas.set_content_width(CANVAS_WIDTH)
        self.canvas.set_content_height(canvas_h)

    def _overlay_dims(self) -> dict[str, tuple[int, int]]:
        if self._get_overlay_dimensions is not None:
            return self._get_overlay_dimensions()
        return {
            "input": (240, 120),
            "history": (160, 56),
            "chase": (240, 62),
            "record": (180, 48),
            "map": (244, 276),
        }

    def _item_enabled(self, item_id: str) -> bool:
        if item_id == "history":
            return self.config.show_history
        if item_id == "chase":
            return self.config.show_chase
        if item_id == "record":
            return self.config.show_recording
        if item_id == "map":
            return self.config.show_map
        return True

    def _item_origin(
        self, item_id: str, mon_w: int, mon_h: int, win_w: int, win_h: int
    ) -> tuple[int, int]:
        if item_id == "input":
            return resolve_origin(
                self.config.anchor, mon_w, mon_h, win_w, win_h,
                self.config.margin, self.config.pos_x, self.config.pos_y,
            )
        if item_id == "history":
            return resolve_origin(
                self.config.history_anchor, mon_w, mon_h, win_w, win_h,
                self.config.history_margin, self.config.history_pos_x, self.config.history_pos_y,
            )
        if item_id == "chase":
            return resolve_origin(
                self.config.chase_anchor, mon_w, mon_h, win_w, win_h,
                self.config.chase_margin, self.config.chase_pos_x, self.config.chase_pos_y,
            )
        if item_id == "map":
            return resolve_origin(
                self.config.map_anchor, mon_w, mon_h, win_w, win_h,
                self.config.map_margin, self.config.map_pos_x, self.config.map_pos_y,
            )
        return resolve_origin(
            self.config.record_anchor, mon_w, mon_h, win_w, win_h,
            self.config.record_margin, self.config.record_pos_x, self.config.record_pos_y,
        )

    def _set_item_ratios(self, item_id: str, rx: float, ry: float) -> None:
        if item_id == "input":
            self.config.pos_x, self.config.pos_y = rx, ry
        elif item_id == "history":
            self.config.history_pos_x, self.config.history_pos_y = rx, ry
        elif item_id == "chase":
            self.config.chase_pos_x, self.config.chase_pos_y = rx, ry
        elif item_id == "record":
            self.config.record_pos_x, self.config.record_pos_y = rx, ry
        elif item_id == "map":
            self.config.map_pos_x, self.config.map_pos_y = rx, ry

    def _snap_points_canvas(self, cw: float, ch: float) -> dict[str, tuple[float, float]]:
        pad = 12.0
        xs = (pad, cw / 2.0, cw - pad)
        ys = (pad, ch / 2.0, ch - pad)
        pts: dict[str, tuple[float, float]] = {}
        for idx, anchor in enumerate(ANCHORS):
            pts[anchor] = (xs[idx % 3], ys[idx // 3])
        return pts

    def _canvas_box_for_item(
        self,
        item_id: str,
        cw: float,
        ch: float,
        mon_w: int,
        mon_h: int,
        dims: dict[str, tuple[int, int]],
    ) -> tuple[float, float, float, float]:
        win_w, win_h = dims[item_id]
        ox, oy = self._item_origin(item_id, mon_w, mon_h, win_w, win_h)
        sx = cw / float(mon_w)
        sy = ch / float(mon_h)
        bw = max(38.0, win_w * sx)
        bh = max(18.0, win_h * sy)
        bx = max(0.0, min(cw - bw, ox * sx))
        by = max(0.0, min(ch - bh, oy * sy))
        return bx, by, bw, bh

    def _draw_canvas(
        self, _area: Gtk.DrawingArea, cr: cairo.Context, width: int, height: int
    ) -> None:
        cw, ch = float(width), float(height)
        mon_w, mon_h = self._monitor_size()
        dims = self._overlay_dims()

        # Monitor frame on Entity Tracker --bg (#09090b) with sharp 0 px --border-strong (#666670) bezel
        cr.rectangle(0.5, 0.5, cw - 1.0, ch - 1.0)
        cr.set_source_rgba(0.035, 0.035, 0.043, 1.0)
        cr.fill_preserve()

        # Subtle top-right --blood ambient glow matching entity-tracker.com body background
        glow = cairo.RadialGradient(cw * 0.82, -ch * 0.08, 8.0, cw * 0.82, -ch * 0.08, cw * 0.65)
        glow.add_color_stop_rgba(0.0, 1.000, 0.200, 0.294, 0.11)
        glow.add_color_stop_rgba(1.0, 0.0, 0.0, 0.0, 0.0)
        cr.set_source(glow)
        cr.fill_preserve()

        cr.set_source_rgba(0.400, 0.400, 0.439, 0.72)
        cr.set_line_width(1.0)
        cr.stroke()

        # Hairline --border (#26262c) thirds & center grid
        cr.set_source_rgba(0.149, 0.149, 0.173, 0.80)
        cr.set_line_width(0.8)
        for frac in (1.0 / 3.0, 0.5, 2.0 / 3.0):
            cr.move_to(cw * frac, 4.0)
            cr.line_to(cw * frac, ch - 4.0)
            cr.move_to(4.0, ch * frac)
            cr.line_to(cw - 4.0, ch * frac)
        cr.stroke()

        # Display dimensions watermark
        self._draw_canvas_text(
            cr,
            f"{mon_w} × {mon_h}",
            cw / 2.0,
            ch / 2.0 + 18.0,
            9.0,
            (0.616, 0.616, 0.663, 0.36),
            bold=False,
        )

        # 9 clickable / magnetic sharp diamond snap anchors
        for anchor, (px, py) in self._snap_points_canvas(cw, ch).items():
            hovered = anchor == self._hover_snap
            r = 4.6 if hovered else 3.2
            cr.new_path()
            cr.move_to(px, py - r)
            cr.line_to(px + r, py)
            cr.line_to(px, py + r)
            cr.line_to(px - r, py)
            cr.close_path()
            if hovered:
                cr.set_source_rgba(1.000, 0.200, 0.294, 0.98)
            else:
                cr.set_source_rgba(0.616, 0.616, 0.663, 0.48)
            cr.fill()

        # Draw non-selected items first, selected item on top (sharp 0 px HUD tiles)
        ordered = [it for it in OVERLAY_ITEMS if it[0] != self._selected_item] + [
            it for it in OVERLAY_ITEMS if it[0] == self._selected_item
        ]
        accent_rgb = parse_hex_color(self.config.accent)

        for item_id, label_text, base_rgb in ordered:
            enabled = self._item_enabled(item_id)
            selected = item_id == self._selected_item
            hovered = item_id == self._hover_item
            bx, by, bw, bh = self._canvas_box_for_item(item_id, cw, ch, mon_w, mon_h, dims)
            rgb = accent_rgb if item_id == "input" else base_rgb

            cr.rectangle(bx, by, bw, bh)
            if selected:
                cr.set_source_rgba(*rgb, 0.26 if enabled else 0.14)
            else:
                cr.set_source_rgba(0.094, 0.094, 0.110, 0.90 if enabled else 0.48)
            cr.fill_preserve()

            if not enabled:
                cr.set_dash([3.0, 3.0])
            border_alpha = 0.98 if selected else (0.82 if hovered else (0.62 if enabled else 0.30))
            cr.set_source_rgba(*rgb, border_alpha)
            cr.set_line_width(1.6 if selected else 1.0)
            cr.stroke()
            cr.set_dash([])

            if selected:
                cr.rectangle(bx, by + bh - 2.0, bw, 2.0)
                cr.set_source_rgba(*rgb, 0.98)
                cr.fill()

            tag = label_text if enabled else f"{label_text} · off"
            fg_alpha = 0.98 if (enabled or selected) else 0.50
            self._draw_canvas_text(
                cr,
                tag,
                bx + bw / 2.0,
                by + bh / 2.0,
                8.5,
                (0.969, 0.969, 0.976, fg_alpha),
                bold=selected,
            )

    def _draw_canvas_text(
        self,
        cr: cairo.Context,
        text: str,
        cx: float,
        cy: float,
        size: float,
        color: tuple[float, float, float, float],
        *,
        bold: bool,
    ) -> None:
        layout = PangoCairo.create_layout(cr)
        desc = Pango.FontDescription()
        desc.set_family(self.config.font)
        desc.set_weight(Pango.Weight.BOLD if bold else Pango.Weight.SEMIBOLD)
        desc.set_absolute_size(size * Pango.SCALE)
        layout.set_font_description(desc)
        layout.set_text(text, -1)
        tw, th = layout.get_pixel_size()
        cr.move_to(cx - tw / 2.0, cy - th / 2.0)
        cr.set_source_rgba(*color)
        PangoCairo.show_layout(cr, layout)

    def _hit_test_item(self, x: float, y: float) -> str | None:
        cw = float(self.canvas.get_width() or CANVAS_WIDTH)
        ch = float(self.canvas.get_height() or 333)
        mon_w, mon_h = self._monitor_size()
        dims = self._overlay_dims()
        order = [self._selected_item] + [
            it[0] for it in reversed(OVERLAY_ITEMS) if it[0] != self._selected_item
        ]
        for item_id in order:
            bx, by, bw, bh = self._canvas_box_for_item(item_id, cw, ch, mon_w, mon_h, dims)
            if bx <= x <= bx + bw and by <= y <= by + bh:
                return item_id
        return None

    def _hit_test_snap(self, x: float, y: float) -> str | None:
        cw = float(self.canvas.get_width() or CANVAS_WIDTH)
        ch = float(self.canvas.get_height() or 333)
        for anchor, (px, py) in self._snap_points_canvas(cw, ch).items():
            if math.hypot(x - px, y - py) <= 10.5:
                return anchor
        return None

    def _select_item(self, item_id: str) -> None:
        self._selected_item = item_id
        self._updating = True
        try:
            btn = self._item_select_buttons.get(item_id)
            if btn is not None:
                btn.set_active(True)
            names = {"input": "Input", "history": "Form", "chase": "Chase", "record": "REC", "map": "Map"}
            self.item_scale_label.set_text(f"Element: {names.get(item_id, item_id)}")
            self.item_scale_widget.set_value(self._get_item_scale(item_id))
        finally:
            self._updating = False
        self.canvas.queue_draw()

    def _on_canvas_motion(
        self, _ctrl: Gtk.EventControllerMotion, x: float, y: float
    ) -> None:
        hit_item = self._hit_test_item(x, y)
        hit_snap = None if hit_item else self._hit_test_snap(x, y)
        if hit_item != self._hover_item or hit_snap != self._hover_snap:
            self._hover_item = hit_item
            self._hover_snap = hit_snap
            self.canvas.queue_draw()

    def _on_canvas_leave(self, _ctrl: Gtk.EventControllerMotion) -> None:
        if self._hover_item is not None or self._hover_snap is not None:
            self._hover_item = None
            self._hover_snap = None
            self.canvas.queue_draw()

    def _on_canvas_drag_begin(
        self, gesture: Gtk.GestureDrag, start_x: float, start_y: float
    ) -> None:
        hit_item = self._hit_test_item(start_x, start_y)
        if hit_item is not None:
            self._select_item(hit_item)
            self._drag_item = hit_item
            mon_w, mon_h = self._monitor_size()
            win_w, win_h = self._overlay_dims()[hit_item]
            ox, oy = self._item_origin(hit_item, mon_w, mon_h, win_w, win_h)
            self._drag_start_origin = (float(ox), float(oy))
            return

        snap = self._hit_test_snap(start_x, start_y)
        if snap is not None:
            self._drag_item = None
            mon_w, mon_h = self._monitor_size()
            win_w, win_h = self._overlay_dims()[self._selected_item]
            ox, oy = anchor_origin(snap, mon_w, mon_h, win_w, win_h, SNAP_EDGE_MARGIN_PX)
            rx, ry = origin_to_ratios(ox, oy, mon_w, mon_h, win_w, win_h)
            self._set_item_ratios(self._selected_item, rx, ry)
            self.canvas.queue_draw()
            self.on_change(f"pos_{self._selected_item}")

    def _on_canvas_drag_update(
        self, gesture: Gtk.GestureDrag, offset_x: float, offset_y: float
    ) -> None:
        if self._drag_item is None:
            return
        cw = max(1.0, float(self.canvas.get_width() or CANVAS_WIDTH))
        ch = max(1.0, float(self.canvas.get_height() or 333))
        mon_w, mon_h = self._monitor_size()
        win_w, win_h = self._overlay_dims()[self._drag_item]

        dx_mon = offset_x * (mon_w / cw)
        dy_mon = offset_y * (mon_h / ch)
        avail_w = max(1.0, float(mon_w - win_w))
        avail_h = max(1.0, float(mon_h - win_h))
        new_x = max(0.0, min(avail_w, self._drag_start_origin[0] + dx_mon))
        new_y = max(0.0, min(avail_h, self._drag_start_origin[1] + dy_mon))

        state = gesture.get_current_event_state()
        shift_held = bool(state & Gdk.ModifierType.SHIFT_MASK)
        if not shift_held:
            sx = cw / float(mon_w)
            sy = ch / float(mon_h)
            best_dist = SNAP_RADIUS_CANVAS_PX
            snapped: tuple[float, float] | None = None
            for anchor in ANCHORS:
                ax, ay = anchor_origin(anchor, mon_w, mon_h, win_w, win_h, SNAP_EDGE_MARGIN_PX)
                dist = math.hypot((new_x - ax) * sx, (new_y - ay) * sy)
                if dist <= best_dist:
                    best_dist = dist
                    snapped = (float(ax), float(ay))
            if snapped is not None:
                new_x, new_y = snapped

        rx, ry = origin_to_ratios(new_x, new_y, mon_w, mon_h, win_w, win_h)
        self._set_item_ratios(self._drag_item, rx, ry)
        self.canvas.queue_draw()
        self.on_change(f"pos_{self._drag_item}")

    def _on_canvas_drag_end(
        self, _gesture: Gtk.GestureDrag, _offset_x: float, _offset_y: float
    ) -> None:
        self._drag_item = None

    # ── Helpers & Control Wiring ───────────────────────────────────────────

    def _switch_row(self, title: str, field: str) -> Gtk.Box:
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        label = Gtk.Label(label=title, xalign=0)
        label.add_css_class("et-body")
        label.set_hexpand(True)
        switch = Gtk.Switch()
        switch.set_valign(Gtk.Align.CENTER)
        switch.connect("notify::active", self._on_switch_changed, field, switch)
        row.append(label)
        row.append(switch)
        self._switches.setdefault(field, []).append(switch)
        return row

    def _monitor_labels(self) -> list[str]:
        labels = ["Active display"]
        for name in self.monitor_names:
            if name not in labels:
                labels.append(name)
        if self.config.output and self.config.output not in labels:
            labels.append(self.config.output)
        return labels

    def _init_layer_shell(self) -> None:
        if not _layer_shell_usable():
            if self.monitor is not None:
                geometry = self.monitor.get_geometry()
                win_h = min(WINDOW_HEIGHT, max(560, geometry.height - 48))
                self.window.set_default_size(WINDOW_WIDTH, win_h)
            return
        Gtk4LayerShell.init_for_window(self.window)
        Gtk4LayerShell.set_namespace(self.window, "entity-tracker-hud-settings")
        Gtk4LayerShell.set_layer(self.window, Gtk4LayerShell.Layer.OVERLAY)
        Gtk4LayerShell.set_anchor(self.window, Gtk4LayerShell.Edge.TOP, True)
        Gtk4LayerShell.set_anchor(self.window, Gtk4LayerShell.Edge.LEFT, True)
        Gtk4LayerShell.set_exclusive_zone(self.window, -1)
        Gtk4LayerShell.set_keyboard_mode(self.window, Gtk4LayerShell.KeyboardMode.ON_DEMAND)
        if self.monitor is not None:
            Gtk4LayerShell.set_monitor(self.window, self.monitor)
            geometry = self.monitor.get_geometry()
            win_h = min(WINDOW_HEIGHT, max(560, geometry.height - 48))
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

    def _get_item_scale(self, item_id: str) -> float:
        if item_id == "history":
            return self.config.history_scale
        if item_id == "chase":
            return self.config.chase_scale
        if item_id == "record":
            return self.config.record_scale
        if item_id == "map":
            return self.config.map_scale
        return self.config.scale

    def _set_item_scale(self, item_id: str, value: float) -> str:
        if item_id == "history":
            self.config.history_scale = value
            return "history_scale"
        if item_id == "chase":
            self.config.chase_scale = value
            return "chase_scale"
        if item_id == "record":
            self.config.record_scale = value
            return "record_scale"
        if item_id == "map":
            self.config.map_scale = value
            return "map_scale"
        self.config.scale = value
        return "scale"

    def _load_controls(self) -> None:
        self._updating = True
        try:
            labels = self._monitor_labels()
            selected = 0 if not self.config.output else labels.index(self.config.output)
            self.monitor_dropdown.set_selected(selected)

            self.master_scale_widget.set_value(self.config.master_scale)
            self.item_scale_widget.set_value(self._get_item_scale(self._selected_item))
            self.alpha_scale.set_value(round(self.config.panel_alpha * 100))
            self.history_limit_scale.set_value(self.config.history_limit)
            self.chase_limit_scale.set_value(self.config.chase_limit)
            self.record_warn_scale.set_value(self.config.record_warn_minutes)
            self.record_idle_scale.set_value(self.config.record_idle_remind_sec)
            self.record_min_scale.set_value(round(self.config.record_min_seconds / 60.0, 1))

            mode_idx = (
                AUTO_START_MODES.index(self.config.record_auto_start)
                if self.config.record_auto_start in AUTO_START_MODES
                else 0
            )
            self.auto_start_dropdown.set_selected(mode_idx)

            for field, dropdown in self._hotkey_dropdowns.items():
                val = getattr(self.config, field)
                dropdown.set_selected(F_KEYS.index(val) if val in F_KEYS else 0)
            palette_idx = (
                PALETTES.index(self.config.history_palette)
                if self.config.history_palette in PALETTES
                else 0
            )
            self.palette_dropdown.set_selected(palette_idx)
            for field, switches in self._switches.items():
                val = getattr(self.config, field)
                for sw in switches:
                    sw.set_active(val)
            self.hex_entry.set_text(self.config.accent)
            self._select_swatch(self.config.accent)
            self._refresh_token_ui(self._initial_history_status)
            self.refresh_map_preview()
        finally:
            self._updating = False
        self.canvas.queue_draw()

    def _on_tab_toggled(self, button: Gtk.ToggleButton, tab_id: str) -> None:
        if button.get_active():
            self.stack.set_visible_child_name(tab_id)
            if tab_id == "layout":
                self.canvas.queue_draw()

    def _on_item_selected(self, button: Gtk.ToggleButton, item_id: str) -> None:
        if self._updating or not button.get_active():
            return
        self._select_item(item_id)

    def _on_monitor_changed(self, dropdown: Gtk.DropDown, _param) -> None:
        if self._updating:
            return
        selected = dropdown.get_selected()
        labels = self._monitor_labels()
        if 0 <= selected < len(labels):
            self.config.output = "" if selected == 0 else labels[selected]
            self.on_change("output")
            self.canvas.queue_draw()

    def _on_master_scale_changed(self, scale: Gtk.Scale) -> None:
        if self._updating:
            return
        self.config.master_scale = round(scale.get_value(), 2)
        self.canvas.queue_draw()
        self.on_change("master_scale")

    def _on_master_reset_clicked(self, _button: Gtk.Button) -> None:
        self.master_scale_widget.set_value(1.0)

    def _on_item_scale_changed(self, scale: Gtk.Scale) -> None:
        if self._updating:
            return
        field = self._set_item_scale(self._selected_item, round(scale.get_value(), 2))
        self.canvas.queue_draw()
        self.on_change(field)

    def _on_equalize_scales_clicked(self, _button: Gtk.Button) -> None:
        self.config.scale = 1.0
        self.config.history_scale = 1.0
        self.config.chase_scale = 1.0
        self.config.record_scale = 1.0
        self.config.map_scale = 1.0
        self._updating = True
        try:
            self.item_scale_widget.set_value(1.0)
        finally:
            self._updating = False
        self.canvas.queue_draw()
        self.on_change("all_scales")

    def _on_auto_start_changed(self, dropdown: Gtk.DropDown, _param) -> None:
        if self._updating:
            return
        selected = dropdown.get_selected()
        if 0 <= selected < len(AUTO_START_MODES):
            self.config.record_auto_start = AUTO_START_MODES[selected]
            self.on_change("record_auto_start")

    def _on_alpha_changed(self, scale: Gtk.Scale) -> None:
        if self._updating:
            return
        self.config.panel_alpha = round(scale.get_value() / 100.0, 2)
        self.on_change("panel_alpha")

    def _on_switch_changed(
        self, _switch: Gtk.Switch, _param, field: str, widget: Gtk.Switch
    ) -> None:
        if self._updating:
            return
        val = widget.get_active()
        setattr(self.config, field, val)
        self._updating = True
        try:
            for sw in self._switches.get(field, ()):
                if sw is not widget:
                    sw.set_active(val)
        finally:
            self._updating = False
        self.canvas.queue_draw()
        self.on_change(field)
        if field == "map_custom_variants":
            self.refresh_map_preview()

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
        self.canvas.queue_draw()
        self.on_change("accent")

    def _on_hex_changed(self, entry: Gtk.Entry) -> None:
        if self._updating:
            return
        value = entry.get_text().strip()
        if not HEX_RE.fullmatch(value) or value.lower() == self.config.accent.lower():
            return
        self.config.accent = value
        self._select_swatch(value)
        self.canvas.queue_draw()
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
            self.token_entry.props.placeholder_text = "Token stored in system keyring (et_…)"
            self.live_pill_lbl.set_text("■ API synced")
            self.live_pill_lbl.add_css_class("is-live")
        else:
            self.token_entry.props.placeholder_text = "Personal token et_… (scope read:matches)"
            self.live_pill_lbl.set_text("□ Local mode")
            self.live_pill_lbl.remove_css_class("is-live")
        self.token_save_btn.set_sensitive(self.keyring_available)
        self.token_clear_btn.set_sensitive(self.keyring_available and self._has_saved_token)
        if status:
            self.history_status.set_text(status)
        elif not self.keyring_available:
            self.history_status.set_text("System keyring unavailable — set ENTITY_TRACKER_TOKEN in your environment")
        elif self._has_saved_token:
            self.history_status.set_text("Stored in system keyring via libsecret — never written to config.toml")
        else:
            self.history_status.set_text(
                "Create a personal token at app.entity-tracker.com › Settings › API tokens (scope read:matches)"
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
                for sw in self._switches.get("show_history", ()):
                    sw.set_active(self.config.show_history)
            finally:
                self._updating = False
            self.canvas.queue_draw()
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
        self.canvas.queue_draw()
        self.on_change("history_limit")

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
            self.canvas.queue_draw()

    def _on_chase_limit_changed(self, scale: Gtk.Scale) -> None:
        if self._updating:
            return
        self.config.chase_limit = int(round(scale.get_value()))
        self.canvas.queue_draw()
        self.on_change("chase_limit")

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

    def _on_record_min_changed(self, scale: Gtk.Scale) -> None:
        if self._updating:
            return
        self.config.record_min_seconds = int(round(scale.get_value() * 60.0))
        self.on_change("record_min_seconds")

    def refresh_map_preview(self, status_note: str = "") -> None:
        if self.map_catalog is None or not self.map_catalog.realms or self.map_state is None:
            return
        was_updating = self._updating
        self._updating = True
        try:
            r_idx = max(0, min(len(self.map_catalog.realms) - 1, self.map_state.realm_idx))
            self.map_realm_dropdown.set_selected(r_idx)
            realm = self.map_catalog.realms[r_idx]

            map_labels = [m.name for m in realm.maps]
            self.map_name_dropdown.set_model(Gtk.StringList.new(map_labels))
            m_idx = max(0, min(len(realm.maps) - 1, self.map_state.map_idx))
            self.map_name_dropdown.set_selected(m_idx)

            map_def = realm.maps[m_idx]
            if self.config.map_custom_variants:
                allowed = list(range(len(map_def.variants)))
            else:
                allowed = [
                    i for i, v in enumerate(map_def.variants) if v.pool == "standard"
                ] or [0]
            self._map_variant_indices = allowed
            var_labels = [
                f"{map_def.variants[i].label} · {map_def.variants[i].title} ({map_def.variants[i].pool})"
                for i in allowed
            ]
            self.map_variant_dropdown.set_model(Gtk.StringList.new(var_labels))
            pos = allowed.index(self.map_state.variant_idx) if self.map_state.variant_idx in allowed else 0
            self.map_variant_dropdown.set_selected(pos)

            snap = self.map_state.snapshot()
            if status_note:
                self.map_status_label.set_text(status_note)
            elif snap.mode == "active" and snap.variant and snap.realm:
                flip_tag = " · 180° flipped" if snap.flipped_180 else ""
                self.map_status_label.set_text(
                    f"Active: {snap.variant.title} ({snap.realm.short_name}){flip_tag}"
                )
            elif snap.mode == "hidden":
                self.map_status_label.set_text("Hidden in trial (KP0 to show)")
            else:
                self.map_status_label.set_text(
                    f"Waiting for trial · press {self.config.map_picker_key} or pick above"
                )
        finally:
            self._updating = was_updating

    def _enable_map_if_needed(self) -> None:
        if not self.config.show_map:
            self.config.show_map = True
            self._updating = True
            try:
                for sw in self._switches.get("show_map", ()):
                    sw.set_active(True)
            finally:
                self._updating = False
            self.on_change("show_map")

    def _on_preview_realm_changed(self, dropdown: Gtk.DropDown, _param) -> None:
        if self._updating or self.map_catalog is None or self.map_state is None:
            return
        r_idx = dropdown.get_selected()
        if 0 <= r_idx < len(self.map_catalog.realms):
            self.map_state.select_map(r_idx, 0, 0)
            self._enable_map_if_needed()
            self.refresh_map_preview()
            self.canvas.queue_draw()
            if self.on_map_action is not None:
                self.on_map_action("override")

    def _on_preview_map_changed(self, dropdown: Gtk.DropDown, _param) -> None:
        if self._updating or self.map_catalog is None or self.map_state is None:
            return
        r_idx = self.map_state.realm_idx
        realm = self.map_catalog.realms[r_idx]
        m_idx = dropdown.get_selected()
        if 0 <= m_idx < len(realm.maps):
            self.map_state.select_map(r_idx, m_idx, 0)
            self._enable_map_if_needed()
            self.refresh_map_preview()
            self.canvas.queue_draw()
            if self.on_map_action is not None:
                self.on_map_action("override")

    def _on_preview_variant_changed(self, dropdown: Gtk.DropDown, _param) -> None:
        if self._updating or self.map_catalog is None or self.map_state is None:
            return
        sel = dropdown.get_selected()
        if 0 <= sel < len(self._map_variant_indices):
            v_idx = self._map_variant_indices[sel]
            self.map_state.select_map(self.map_state.realm_idx, self.map_state.map_idx, v_idx)
            self._enable_map_if_needed()
            self.refresh_map_preview()
            self.canvas.queue_draw()
            if self.on_map_action is not None:
                self.on_map_action("override")

    def _on_map_flip_clicked(self, _button: Gtk.Button) -> None:
        if self.map_state is None:
            return
        self.map_state.handle_numpad("KP5")
        self._enable_map_if_needed()
        self.refresh_map_preview()
        if self.on_map_action is not None:
            self.on_map_action("flip")

    def _on_map_idle_clicked(self, _button: Gtk.Button) -> None:
        if self.map_state is None:
            return
        self.map_state.reset_idle()
        self.refresh_map_preview()
        self.canvas.queue_draw()
        if self.on_map_action is not None:
            self.on_map_action("idle")

    def _on_map_rescan_clicked(self, _button: Gtk.Button) -> None:
        self._enable_map_if_needed()
        self.refresh_map_preview("Scanning bottom-left trial banner…")
        if self.on_map_action is not None:
            self.on_map_action("rescan")

    def _reset(self) -> None:
        defaults = Config()
        for field in (
            "output",
            "master_scale",
            "anchor",
            "scale",
            "margin",
            "pos_x",
            "pos_y",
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
            "history_pos_x",
            "history_pos_y",
            "history_limit",
            "history_palette",
            "history_header",
            "show_chase",
            "chase_anchor",
            "chase_scale",
            "chase_margin",
            "chase_pos_x",
            "chase_pos_y",
            "chase_limit",
            "chase_stats",
            "chase_toggle_key",
            "chase_cancel_key",
            "chase_reset_key",
            "show_recording",
            "record_anchor",
            "record_scale",
            "record_margin",
            "record_pos_x",
            "record_pos_y",
            "record_toggle_key",
            "record_warn_minutes",
            "record_idle_remind_sec",
            "record_min_seconds",
            "record_auto_audio",
            "record_auto_start",
            "show_map",
            "map_anchor",
            "map_scale",
            "map_margin",
            "map_pos_x",
            "map_pos_y",
            "map_picker_key",
            "map_auto_detect",
            "map_custom_variants",
        ):
            setattr(self.config, field, getattr(defaults, field))
        self._load_controls()
        self.on_change("reset")
