from __future__ import annotations

from evdev import ecodes

KEY_ACTIONS = {
    ecodes.KEY_W: "W",
    ecodes.KEY_A: "A",
    ecodes.KEY_S: "S",
    ecodes.KEY_D: "D",
    ecodes.KEY_E: "E",
    ecodes.KEY_F: "F",
    ecodes.KEY_SPACE: "SPACE",
    ecodes.KEY_LEFTSHIFT: "SHIFT_L",
    ecodes.KEY_RIGHTSHIFT: "SHIFT_R",
    ecodes.KEY_1: "1",
    ecodes.KEY_2: "2",
    ecodes.KEY_3: "3",
    ecodes.KEY_4: "4",
    ecodes.KEY_5: "5",
}

HOTKEY_ACTIONS = {
    ecodes.KEY_F1: "F1",
    ecodes.KEY_F2: "F2",
    ecodes.KEY_F3: "F3",
    ecodes.KEY_F4: "F4",
    ecodes.KEY_F5: "F5",
    ecodes.KEY_F6: "F6",
    ecodes.KEY_F7: "F7",
    ecodes.KEY_F8: "F8",
    ecodes.KEY_F9: "F9",
    ecodes.KEY_F10: "F10",
    ecodes.KEY_F11: "F11",
    ecodes.KEY_F12: "F12",
}

MODIFIER_ACTIONS = {
    ecodes.KEY_LEFTCTRL: "CTRL_L",
    ecodes.KEY_RIGHTCTRL: "CTRL_R",
    ecodes.KEY_LEFTALT: "ALT_L",
    ecodes.KEY_RIGHTALT: "ALT_R",
    ecodes.KEY_LEFTMETA: "META_L",
    ecodes.KEY_RIGHTMETA: "META_R",
}

BUTTON_ACTIONS = {
    ecodes.BTN_LEFT: "M1",
    ecodes.BTN_RIGHT: "M2",
    ecodes.BTN_MIDDLE: "M3",
    ecodes.BTN_SIDE: "M4",
    ecodes.BTN_BACK: "M4",
    ecodes.BTN_EXTRA: "M5",
    ecodes.BTN_FORWARD: "M5",
    ecodes.BTN_TASK: "M6",
}


def decode_event(event) -> tuple | None:
    """Translate one evdev event into a small renderer-independent action."""
    if event.type == ecodes.EV_KEY:
        name = KEY_ACTIONS.get(event.code)
        if name is not None:
            return ("key", name, event.value != 0)
        hotkey = HOTKEY_ACTIONS.get(event.code)
        if hotkey is not None:
            if event.value == 2:
                return None
            return ("hotkey", hotkey, event.value == 1)
        modifier = MODIFIER_ACTIONS.get(event.code)
        if modifier is not None:
            return ("mod", modifier, event.value != 0)
        name = BUTTON_ACTIONS.get(event.code)
        if name is not None:
            return ("button", name, event.value != 0)
        return None

    if event.type == ecodes.EV_REL:
        if event.code == ecodes.REL_X:
            return ("motion", event.value, 0)
        if event.code == ecodes.REL_Y:
            return ("motion", 0, event.value)
        if event.code in (ecodes.REL_WHEEL, ecodes.REL_HWHEEL):
            if event.value > 0:
                return ("scroll", 1)
            if event.value < 0:
                return ("scroll", -1)
        return None

    return None
