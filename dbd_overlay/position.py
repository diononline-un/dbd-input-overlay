from __future__ import annotations

ANCHORS = (
    "top-left",
    "top-center",
    "top-right",
    "center-left",
    "center",
    "center-right",
    "bottom-left",
    "bottom-center",
    "bottom-right",
)

SNAP_RATIOS: dict[str, tuple[float, float]] = {
    "top-left": (0.0, 0.0),
    "top-center": (0.5, 0.0),
    "top-right": (1.0, 0.0),
    "center-left": (0.0, 0.5),
    "center": (0.5, 0.5),
    "center-right": (1.0, 0.5),
    "bottom-left": (0.0, 1.0),
    "bottom-center": (0.5, 1.0),
    "bottom-right": (1.0, 1.0),
}


def anchor_origin(
    anchor: str,
    monitor_width: float,
    monitor_height: float,
    window_width: float,
    window_height: float,
    margin: int,
) -> tuple[int, int]:
    """Return the top-left window offset for one of the nine anchors."""
    if anchor not in ANCHORS:
        anchor = "top-right"
    margin = max(0, int(margin))

    if anchor.endswith("left"):
        x = margin
    elif anchor.endswith("right"):
        x = monitor_width - window_width - margin
    else:
        x = (monitor_width - window_width) / 2

    if anchor.startswith("top"):
        y = margin
    elif anchor.startswith("bottom"):
        y = monitor_height - window_height - margin
    else:
        y = (monitor_height - window_height) / 2

    return max(0, round(x)), max(0, round(y))


def resolve_origin(
    anchor: str,
    monitor_width: float,
    monitor_height: float,
    window_width: float,
    window_height: float,
    margin: int = 16,
    pos_x: float | None = None,
    pos_y: float | None = None,
) -> tuple[int, int]:
    """Return top-left offset using free ratios (0..1) when set, else anchor+margin."""
    if pos_x is not None and pos_y is not None:
        avail_w = max(0.0, monitor_width - window_width)
        avail_h = max(0.0, monitor_height - window_height)
        rx = max(0.0, min(1.0, float(pos_x)))
        ry = max(0.0, min(1.0, float(pos_y)))
        return round(avail_w * rx), round(avail_h * ry)
    return anchor_origin(
        anchor, monitor_width, monitor_height, window_width, window_height, margin
    )


def origin_to_ratios(
    x: float,
    y: float,
    monitor_width: float,
    monitor_height: float,
    window_width: float,
    window_height: float,
) -> tuple[float, float]:
    """Convert pixel offset back into normalized [0.0, 1.0] travel ratios."""
    avail_w = max(1.0, monitor_width - window_width)
    avail_h = max(1.0, monitor_height - window_height)
    rx = max(0.0, min(1.0, x / avail_w))
    ry = max(0.0, min(1.0, y / avail_h))
    return round(rx, 4), round(ry, 4)
