from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from .history import HistoryCell


@dataclass(frozen=True)
class Rect:
    x: float
    y: float
    w: float
    h: float


@dataclass(frozen=True)
class Layout:
    scale: float
    card_width: float
    card_height: float
    window_width: float
    window_height: float
    keycaps: dict[str, Rect]
    mouse_body: Rect | None
    mouse_sides: dict[str, Rect]
    compass_center: tuple[float, float]
    compass_radius: float
    close_button: Rect


@dataclass(frozen=True)
class HistoryLayout:
    scale: float
    card_width: float
    card_height: float
    window_width: float
    window_height: float
    cells: tuple[Rect, ...]
    dividers: tuple[float, ...]
    cell_y: float
    cell_size: float
    header_y: float | None


@dataclass(frozen=True)
class ChaseLayout:
    scale: float
    card_width: float
    card_height: float
    window_width: float
    window_height: float
    timer_rect: Rect
    info_rect: Rect | None
    chips: tuple[Rect, ...]


@dataclass(frozen=True)
class RecordLayout:
    scale: float
    card_width: float
    card_height: float
    window_width: float
    window_height: float
    pill_rect: Rect
    badge_rect: Rect | None


@dataclass(frozen=True)
class MapCalloutLayout:
    mode: str
    scale: float
    card_width: float
    card_height: float
    window_width: float
    window_height: float
    pill_rect: Rect | None
    header_rect: Rect | None
    floor_rects: tuple[Rect, ...]
    picker_input_rect: Rect | None
    picker_row_rects: tuple[Rect, ...]


PAD = 10.0
KEY = 20.0
GAP = 4.0
NUM_W = 18.0
NUM_H = 14.0
NUM_GAP = 3.0
NUM_ROW_GAP = 5.0
SHIFT_W = 38.0
SPACE_W = 54.0
MOUSE_W = 48.0
MOUSE_GAP = 10.0
SHADOW = 6.0

HIST_PAD_X = 8.0
HIST_PAD_Y = 7.0
HIST_CELL = 22.0
HIST_GAP = 3.5
HIST_DIV_PAD = 5.5
HIST_HEAD_H = 13.0
HIST_HEAD_GAP = 5.0

CHASE_PAD_X = 8.0
CHASE_PAD_Y = 7.0
CHASE_TIMER_W = 68.0
CHASE_TIMER_H = 23.0
CHASE_INFO_W = 148.0
CHASE_INFO_GAP = 5.0
CHASE_ROW_GAP = 5.0
CHASE_CHIP_W = 42.0
CHASE_CHIP_H = 17.0
CHASE_CHIP_GAP = 4.0

REC_PAD_X = 8.0
REC_PAD_Y = 7.0
REC_PILL_W = 96.0
REC_PILL_H = 24.0
REC_BADGE_GAP = 4.0
REC_BADGE_W = 64.0

MAP_IDLE_W = 196.0
MAP_IDLE_H = 38.0
MAP_SINGLE_W = 232.0
MAP_SINGLE_H = 264.0
MAP_DUAL_W = 388.0
MAP_DUAL_H = 256.0
MAP_PICKER_INPUT_H = 22.0
MAP_PICKER_ROW_H = 17.0
MAP_PICKER_ROW_GAP = 0.0


def build_layout(
    scale: float = 1.0,
    show_numbers: bool = True,
    show_mouse: bool = True,
    show_m4: bool = True,
    show_m5: bool = True,
) -> Layout:
    left_width = KEY + GAP + KEY + GAP + SHIFT_W + GAP + SPACE_W
    card_width = PAD * 2 + left_width
    if show_mouse:
        card_width += MOUSE_GAP + MOUSE_W

    y = PAD
    keycaps: dict[str, Rect] = {}

    if show_numbers:
        for index, label in enumerate(("1", "2", "3", "4", "5")):
            x = PAD + index * (NUM_W + NUM_GAP)
            keycaps[label] = Rect(x, y, NUM_W, NUM_H)
        y += NUM_H + NUM_ROW_GAP

    w_y = y
    keycaps["W"] = Rect(PAD + (KEY * 3 + GAP * 2 - KEY) / 2, w_y, KEY, KEY)
    y += KEY + GAP

    for index, label in enumerate(("A", "S", "D")):
        keycaps[label] = Rect(PAD + index * (KEY + GAP), y, KEY, KEY)
    y += KEY + GAP

    keycaps["E"] = Rect(PAD, y, KEY, KEY)
    keycaps["F"] = Rect(PAD + KEY + GAP, y, KEY, KEY)
    keycaps["SHIFT"] = Rect(PAD + (KEY + GAP) * 2, y, SHIFT_W, KEY)
    keycaps["SPACE"] = Rect(PAD + (KEY + GAP) * 2 + SHIFT_W + GAP, y, SPACE_W, KEY)
    y += KEY

    card_height = y + PAD
    mouse_top = PAD if show_numbers else 6.0

    mouse_body = None
    mouse_sides: dict[str, Rect] = {}
    compass_center = (0.0, 0.0)
    compass_radius = 0.0
    if show_mouse:
        mouse_x = PAD + left_width + MOUSE_GAP
        compass_radius = 13.0
        compass_center = (mouse_x + MOUSE_W / 2, mouse_top + compass_radius + 2)
        body_x = mouse_x + (MOUSE_W - 24) / 2
        mouse_body = Rect(body_x, mouse_top + 34, 24, 32)
        mouse_sides = {}
        if show_m4:
            mouse_sides["M4"] = Rect(mouse_x + 1, mouse_top + 70, 18, 10)
        if show_m5:
            mouse_sides["M5"] = Rect(mouse_x + MOUSE_W - 19, mouse_top + 70, 18, 10)
        if mouse_sides:
            side_bottom = max(rect.y + rect.h for rect in mouse_sides.values())
            card_height = max(card_height, side_bottom + 4.0)

    close_button = Rect(card_width - 18.0, 6.0, 12.0, 12.0)

    if scale != 1.0:
        def scaled(rect: Rect) -> Rect:
            return Rect(rect.x * scale, rect.y * scale, rect.w * scale, rect.h * scale)

        keycaps = {name: scaled(rect) for name, rect in keycaps.items()}
        if mouse_body is not None:
            mouse_body = scaled(mouse_body)
        mouse_sides = {name: scaled(rect) for name, rect in mouse_sides.items()}
        compass_center = (compass_center[0] * scale, compass_center[1] * scale)
        compass_radius *= scale
        close_button = scaled(close_button)
        card_width *= scale
        card_height *= scale

    return Layout(
        scale=scale,
        card_width=card_width,
        card_height=card_height,
        window_width=card_width + SHADOW * 2 * scale,
        window_height=card_height + SHADOW * 2 * scale,
        keycaps=keycaps,
        mouse_body=mouse_body,
        mouse_sides=mouse_sides,
        compass_center=compass_center,
        compass_radius=compass_radius,
        close_button=close_button,
    )


def build_history_layout(
    cells: Sequence[HistoryCell],
    scale: float = 1.0,
    show_header: bool = False,
) -> HistoryLayout:
    y = HIST_PAD_Y
    header_y: float | None = None
    if show_header:
        header_y = y + HIST_HEAD_H / 2
        y += HIST_HEAD_H + HIST_HEAD_GAP

    cell_y = y
    rects: list[Rect] = []
    dividers: list[float] = []

    if cells:
        x = HIST_PAD_X
        prev_day = None
        for index, cell in enumerate(cells):
            if index > 0:
                if prev_day is not None and cell.day is not None and cell.day != prev_day:
                    div_x = x + HIST_DIV_PAD
                    dividers.append(div_x)
                    x = div_x + HIST_DIV_PAD
                else:
                    x += HIST_GAP
            rects.append(Rect(x, cell_y, HIST_CELL, HIST_CELL))
            x += HIST_CELL
            prev_day = cell.day
        min_width = 188.0 if show_header else 0.0
        card_width = max(min_width, x + HIST_PAD_X)
    else:
        card_width = 236.0

    card_height = cell_y + HIST_CELL + HIST_PAD_Y
    cell_size = HIST_CELL

    if scale != 1.0:
        rects = [Rect(r.x * scale, r.y * scale, r.w * scale, r.h * scale) for r in rects]
        dividers = [d * scale for d in dividers]
        cell_y *= scale
        cell_size *= scale
        if header_y is not None:
            header_y *= scale
        card_width *= scale
        card_height *= scale

    return HistoryLayout(
        scale=scale,
        card_width=card_width,
        card_height=card_height,
        window_width=card_width + SHADOW * 2 * scale,
        window_height=card_height + SHADOW * 2 * scale,
        cells=tuple(rects),
        dividers=tuple(dividers),
        cell_y=cell_y,
        cell_size=cell_size,
        header_y=header_y,
    )


def build_chase_layout(
    chip_count: int = 0,
    scale: float = 1.0,
    show_info: bool = True,
) -> ChaseLayout:
    chip_count = max(0, int(chip_count))
    timer_rect = Rect(CHASE_PAD_X, CHASE_PAD_Y, CHASE_TIMER_W, CHASE_TIMER_H)
    top_right = timer_rect.x + timer_rect.w
    info_rect: Rect | None = None
    if show_info:
        info_rect = Rect(
            top_right + CHASE_INFO_GAP,
            CHASE_PAD_Y + 1.5,
            CHASE_INFO_W,
            CHASE_TIMER_H - 3.0,
        )
        top_right = info_rect.x + info_rect.w

    chips: list[Rect] = []
    bottom = CHASE_PAD_Y + CHASE_TIMER_H
    chips_right = 0.0
    if chip_count > 0:
        chip_y = bottom + CHASE_ROW_GAP
        for index in range(chip_count):
            chip_x = CHASE_PAD_X + index * (CHASE_CHIP_W + CHASE_CHIP_GAP)
            chips.append(Rect(chip_x, chip_y, CHASE_CHIP_W, CHASE_CHIP_H))
        chips_right = chips[-1].x + chips[-1].w
        bottom = chip_y + CHASE_CHIP_H

    card_width = max(top_right, chips_right) + CHASE_PAD_X
    card_height = bottom + CHASE_PAD_Y

    if scale != 1.0:
        def scaled(rect: Rect) -> Rect:
            return Rect(rect.x * scale, rect.y * scale, rect.w * scale, rect.h * scale)

        timer_rect = scaled(timer_rect)
        if info_rect is not None:
            info_rect = scaled(info_rect)
        chips = [scaled(r) for r in chips]
        card_width *= scale
        card_height *= scale

    return ChaseLayout(
        scale=scale,
        card_width=card_width,
        card_height=card_height,
        window_width=card_width + SHADOW * 2 * scale,
        window_height=card_height + SHADOW * 2 * scale,
        timer_rect=timer_rect,
        info_rect=info_rect,
        chips=tuple(chips),
    )


def build_record_layout(
    scale: float = 1.0,
    show_badge: bool = False,
) -> RecordLayout:
    pill_rect = Rect(REC_PAD_X, REC_PAD_Y, REC_PILL_W, REC_PILL_H)
    right = pill_rect.x + pill_rect.w
    badge_rect: Rect | None = None
    if show_badge:
        badge_rect = Rect(
            right + REC_BADGE_GAP,
            REC_PAD_Y + 1.5,
            REC_BADGE_W,
            REC_PILL_H - 3.0,
        )
        right = badge_rect.x + badge_rect.w

    card_width = right + REC_PAD_X
    card_height = REC_PAD_Y * 2 + REC_PILL_H

    if scale != 1.0:
        def scaled(rect: Rect) -> Rect:
            return Rect(rect.x * scale, rect.y * scale, rect.w * scale, rect.h * scale)

        pill_rect = scaled(pill_rect)
        if badge_rect is not None:
            badge_rect = scaled(badge_rect)
        card_width *= scale
        card_height *= scale

    return RecordLayout(
        scale=scale,
        card_width=card_width,
        card_height=card_height,
        window_width=card_width + SHADOW * 2 * scale,
        window_height=card_height + SHADOW * 2 * scale,
        pill_rect=pill_rect,
        badge_rect=badge_rect,
    )


def build_map_layout(
    mode: str = "idle",
    floor_count: int = 1,
    picker_open: bool = False,
    scale: float = 1.0,
    picker_rows: int = 5,
) -> MapCalloutLayout:
    if mode == "hidden" and not picker_open:
        card_w = 2.0
        card_h = 2.0
        return MapCalloutLayout(
            mode="hidden",
            scale=scale,
            card_width=card_w * scale,
            card_height=card_h * scale,
            window_width=(card_w + SHADOW * 2) * scale,
            window_height=(card_h + SHADOW * 2) * scale,
            pill_rect=None,
            header_rect=None,
            floor_rects=(),
            picker_input_rect=None,
            picker_row_rects=(),
        )

    pill_rect: Rect | None = None
    header_rect: Rect | None = None
    floors: list[Rect] = []
    picker_input_rect: Rect | None = None
    picker_rects: list[Rect] = []

    if mode != "active":
        card_w = MAP_SINGLE_W if picker_open else MAP_IDLE_W
        pill_rect = Rect(8.0, 7.0, card_w - 16.0, 24.0)
        bottom = MAP_IDLE_H
    else:
        dual = int(floor_count) >= 2
        card_w = MAP_DUAL_W if dual else MAP_SINGLE_W
        header_rect = Rect(10.0, 8.0, card_w - 20.0, 32.0)
        if dual:
            floor_w = (card_w - 10.0 * 2 - 10.0) / 2.0
            floor_h = 198.0
            floors.append(Rect(10.0, 46.0, floor_w, floor_h))
            floors.append(Rect(10.0 + floor_w + 10.0, 46.0, floor_w, floor_h))
            bottom = MAP_DUAL_H
        else:
            floors.append(Rect(12.0, 46.0, card_w - 24.0, 206.0))
            bottom = MAP_SINGLE_H

    if picker_open:
        rows = max(1, min(5, int(picker_rows)))
        px = 10.0
        pw = card_w - 20.0
        py = bottom - 2.0
        picker_input_rect = Rect(px, py, pw, MAP_PICKER_INPUT_H)
        ry = py + MAP_PICKER_INPUT_H + 4.0
        for _ in range(rows):
            picker_rects.append(Rect(px, ry, pw, MAP_PICKER_ROW_H))
            ry += MAP_PICKER_ROW_H + MAP_PICKER_ROW_GAP
        card_h = ry + 6.0
    else:
        card_h = bottom

    if scale != 1.0:
        def scaled(rect: Rect) -> Rect:
            return Rect(rect.x * scale, rect.y * scale, rect.w * scale, rect.h * scale)

        if pill_rect is not None:
            pill_rect = scaled(pill_rect)
        if header_rect is not None:
            header_rect = scaled(header_rect)
        floors = [scaled(r) for r in floors]
        if picker_input_rect is not None:
            picker_input_rect = scaled(picker_input_rect)
        picker_rects = [scaled(r) for r in picker_rects]
        card_w *= scale
        card_h *= scale

    return MapCalloutLayout(
        mode=mode,
        scale=scale,
        card_width=card_w,
        card_height=card_h,
        window_width=card_w + SHADOW * 2 * scale,
        window_height=card_h + SHADOW * 2 * scale,
        pill_rect=pill_rect,
        header_rect=header_rect,
        floor_rects=tuple(floors),
        picker_input_rect=picker_input_rect,
        picker_row_rects=tuple(picker_rects),
    )
