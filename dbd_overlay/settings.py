from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import fields

from PySide6.QtCore import QRegularExpression, Qt
from PySide6.QtGui import QKeySequence, QRegularExpressionValidator, QScreen, QShortcut
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSlider,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from .config import Config
from .position import ANCHORS, anchor_origin

WINDOW_WIDTH = 460
WINDOW_HEIGHT = 640
ACTIVE_MONITOR = "Active monitor"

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

STYLE = """
QLabel#title { font-size: 17px; font-weight: 700; }
QLabel[class="section"] { font-size: 11px; font-weight: 700; color: rgba(255, 255, 255, 0.62); margin-top: 6px; }
QLabel[class="hint"] { font-size: 11px; color: rgba(255, 255, 255, 0.52); }
QToolButton[class="anchor"] { min-width: 44px; min-height: 34px; font-size: 15px; }
QToolButton[class="anchor"]:checked { background-color: rgba(194, 65, 75, 0.45); border: 1px solid rgba(194, 65, 75, 0.95); }
QPushButton[class="swatch"] { min-width: 24px; max-width: 24px; min-height: 24px; max-height: 24px;
    border-radius: 13px; border: 2px solid rgba(255, 255, 255, 0.18); padding: 0; }
QPushButton[class="swatch"][selected="true"] { border-color: #ffffff; }
"""


class _SliderRow(QWidget):
    """Label + slider + value read-out on one row."""

    def __init__(self, title: str, minimum: int, maximum: int, step: int, fmt: Callable[[int], str]) -> None:
        super().__init__()
        self._fmt = fmt
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        label = QLabel(title)
        label.setMinimumWidth(110)
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(minimum, maximum)
        self.slider.setSingleStep(step)
        self.slider.setPageStep(step * 4)
        self.value_label = QLabel()
        self.value_label.setMinimumWidth(40)
        self.value_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.slider.valueChanged.connect(self._update_label)
        layout.addWidget(label)
        layout.addWidget(self.slider, 1)
        layout.addWidget(self.value_label)
        self._update_label(self.slider.value())

    def _update_label(self, value: int) -> None:
        self.value_label.setText(self._fmt(value))


class SettingsWindow(QWidget):
    """Settings for monitor, position, size, color and visible parts.

    Every change is written into ``config`` and reported via ``on_change``
    with the name of the changed field.
    """

    def __init__(
        self,
        config: Config,
        monitor_names: list[str],
        on_change: Callable[[str], None],
        on_quit: Callable[[], None],
    ) -> None:
        super().__init__(None, Qt.WindowType.Window | Qt.WindowType.WindowStaysOnTopHint)
        self.setObjectName("settings")
        self.setWindowTitle("DBD Input Overlay")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setStyleSheet(STYLE)
        self.resize(WINDOW_WIDTH, WINDOW_HEIGHT)

        self.config = config
        self.monitor_names = monitor_names
        self.on_change = on_change
        self.on_quit = on_quit
        self._updating = False
        self._anchor_buttons: dict[str, QToolButton] = {}
        self._swatch_buttons: list[tuple[str, QPushButton]] = []

        self._build()
        QShortcut(QKeySequence(Qt.Key.Key_Escape), self, activated=self.hide)
        self.load_controls()

    # -- layout ----------------------------------------------------------

    @staticmethod
    def _section(title: str) -> QLabel:
        label = QLabel(title)
        label.setProperty("class", "section")
        return label

    def _build(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(20, 18, 20, 18)
        outer.setSpacing(8)

        title = QLabel("DBD Input Overlay")
        title.setObjectName("title")
        outer.addWidget(title)

        outer.addWidget(self._section("Monitor"))
        self.monitor_combo = QComboBox()
        self.monitor_combo.addItems(self._monitor_labels())
        self.monitor_combo.currentIndexChanged.connect(self._on_monitor_changed)
        outer.addWidget(self.monitor_combo)
        hint = QLabel(f"“{ACTIVE_MONITOR}” follows the monitor with the active window or the mouse pointer.")
        hint.setProperty("class", "hint")
        hint.setWordWrap(True)
        outer.addWidget(hint)

        outer.addWidget(self._section("Position"))
        grid = QGridLayout()
        grid.setSpacing(6)
        self._anchor_group = QButtonGroup(self)
        self._anchor_group.setExclusive(True)
        for index, anchor in enumerate(ANCHORS):
            button = QToolButton()
            button.setText(ARROWS[anchor])
            button.setProperty("class", "anchor")
            button.setCheckable(True)
            button.setToolTip(anchor.replace("-", " "))
            button.toggled.connect(lambda checked, a=anchor: self._on_anchor_toggled(a, checked))
            self._anchor_group.addButton(button)
            grid.addWidget(button, index // 3, index % 3)
            self._anchor_buttons[anchor] = button
        grid_box = QHBoxLayout()
        grid_box.addStretch(1)
        grid_box.addLayout(grid)
        grid_box.addStretch(1)
        outer.addLayout(grid_box)

        self.margin_row = _SliderRow("Edge margin", 0, 80, 1, lambda v: f"{v} px")
        self.margin_row.slider.valueChanged.connect(self._on_margin_changed)
        outer.addWidget(self.margin_row)

        outer.addWidget(self._section("Size"))
        self.scale_row = _SliderRow("Scale", 60, 200, 5, lambda v: f"{v / 100:.2f}")
        self.scale_row.slider.valueChanged.connect(self._on_scale_changed)
        outer.addWidget(self.scale_row)

        outer.addWidget(self._section("Color"))
        swatches = QHBoxLayout()
        swatches.setSpacing(6)
        for color in SWATCHES:
            button = QPushButton()
            button.setProperty("class", "swatch")
            button.setStyleSheet(f"background-color: {color};")
            button.setToolTip(color)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(lambda _checked=False, c=color: self._on_swatch_clicked(c))
            swatches.addWidget(button)
            self._swatch_buttons.append((color, button))
        swatches.addStretch(1)
        outer.addLayout(swatches)

        hex_row = QHBoxLayout()
        hex_label = QLabel("Hex")
        hex_label.setMinimumWidth(110)
        self.hex_entry = QLineEdit()
        self.hex_entry.setMaxLength(7)
        self.hex_entry.setFixedWidth(90)
        self.hex_entry.setPlaceholderText("#c2414b")
        self.hex_entry.setValidator(QRegularExpressionValidator(QRegularExpression(r"#?[0-9a-fA-F]{0,6}")))
        self.hex_entry.textChanged.connect(self._on_hex_changed)
        hex_row.addWidget(hex_label)
        hex_row.addWidget(self.hex_entry)
        hex_row.addStretch(1)
        outer.addLayout(hex_row)

        self.alpha_row = _SliderRow("Panel opacity", 0, 100, 1, lambda v: f"{v} %")
        self.alpha_row.slider.valueChanged.connect(self._on_alpha_changed)
        outer.addWidget(self.alpha_row)

        outer.addWidget(self._section("Display"))
        self.numbers_check = QCheckBox("Number row 1-5")
        self.numbers_check.toggled.connect(lambda value: self._on_toggle("show_numbers", value))
        outer.addWidget(self.numbers_check)
        self.mouse_check = QCheckBox("Mouse cluster")
        self.mouse_check.toggled.connect(lambda value: self._on_toggle("show_mouse", value))
        outer.addWidget(self.mouse_check)

        outer.addStretch(1)

        footer = QHBoxLayout()
        self.status = QLabel("Changes are saved automatically.")
        self.status.setProperty("class", "hint")
        footer.addWidget(self.status, 1)
        reset = QPushButton("Reset")
        reset.clicked.connect(self.reset)
        footer.addWidget(reset)
        quit_button = QPushButton("Quit")
        quit_button.clicked.connect(lambda: self.on_quit())
        footer.addWidget(quit_button)
        close_button = QPushButton("Close")
        close_button.clicked.connect(self.hide)
        footer.addWidget(close_button)
        outer.addLayout(footer)

    def _monitor_labels(self) -> list[str]:
        labels = [ACTIVE_MONITOR]
        for name in self.monitor_names:
            if name not in labels:
                labels.append(name)
        if self.config.output and self.config.output not in labels:
            labels.append(self.config.output)
        return labels

    # -- public ----------------------------------------------------------

    def show_on(self, screen: QScreen | None) -> None:
        if screen is not None:
            geometry = screen.availableGeometry()
            x, y = anchor_origin("center", geometry.width(), geometry.height(), self.width(), self.height(), 0)
            self.move(geometry.x() + x, geometry.y() + y)
        self.show()
        self.raise_()
        self.activateWindow()

    def load_controls(self) -> None:
        self._updating = True
        try:
            labels = self._monitor_labels()
            if self.monitor_combo.count() != len(labels):
                self.monitor_combo.clear()
                self.monitor_combo.addItems(labels)
            index = labels.index(self.config.output) if self.config.output in labels else 0
            self.monitor_combo.setCurrentIndex(index)

            for anchor, button in self._anchor_buttons.items():
                button.setChecked(anchor == self.config.anchor)

            self.margin_row.slider.setValue(self.config.margin)
            self.scale_row.slider.setValue(int(round(self.config.scale * 100)))
            self.alpha_row.slider.setValue(int(round(self.config.panel_alpha * 100)))
            self.numbers_check.setChecked(self.config.show_numbers)
            self.mouse_check.setChecked(self.config.show_mouse)
            self.hex_entry.setText(self.config.accent)
            self._select_swatch(self.config.accent)
        finally:
            self._updating = False

    def reset(self) -> None:
        defaults = Config()
        for field in fields(Config):
            setattr(self.config, field.name, getattr(defaults, field.name))
        self.load_controls()
        self.on_change("reset")

    # -- handlers --------------------------------------------------------

    def _on_monitor_changed(self, index: int) -> None:
        if self._updating:
            return
        labels = self._monitor_labels()
        if index < 0 or index >= len(labels):
            return
        self.config.output = "" if index == 0 else labels[index]
        self.on_change("output")

    def _on_anchor_toggled(self, anchor: str, checked: bool) -> None:
        if self._updating or not checked:
            return
        self.config.anchor = anchor
        self.on_change("anchor")

    def _on_margin_changed(self, value: int) -> None:
        if self._updating:
            return
        self.config.margin = int(value)
        self.on_change("margin")

    def _on_scale_changed(self, value: int) -> None:
        if self._updating:
            return
        self.config.scale = round(value / 100.0, 2)
        self.on_change("scale")

    def _on_alpha_changed(self, value: int) -> None:
        if self._updating:
            return
        self.config.panel_alpha = round(value / 100.0, 2)
        self.on_change("panel_alpha")

    def _on_toggle(self, field: str, value: bool) -> None:
        if self._updating:
            return
        setattr(self.config, field, bool(value))
        self.on_change(field)

    def _on_swatch_clicked(self, color: str) -> None:
        if self._updating:
            return
        self.config.accent = color
        self._updating = True
        try:
            self.hex_entry.setText(color)
            self._select_swatch(color)
        finally:
            self._updating = False
        self.on_change("accent")

    def _on_hex_changed(self, text: str) -> None:
        if self._updating:
            return
        value = text.strip()
        if not value.startswith("#"):
            value = "#" + value
        if not HEX_RE.fullmatch(value) or value.lower() == self.config.accent.lower():
            return
        self.config.accent = value
        self._select_swatch(value)
        self.on_change("accent")

    def _select_swatch(self, color: str) -> None:
        for swatch, button in self._swatch_buttons:
            button.setProperty("selected", "true" if swatch.lower() == color.lower() else "false")
            button.style().unpolish(button)
            button.style().polish(button)
