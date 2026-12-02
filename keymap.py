"""Key names used in TrackPad settings ("Ctrl+Alt+F6") and their Windows codes."""
MODS = {"Ctrl": 0x2, "Alt": 0x1, "Shift": 0x4, "Win": 0x8}
VK = {f"F{i}": 0x6F + i for i in range(1, 25)}
VK.update({chr(c): c for c in range(ord("A"), ord("Z") + 1)})
VK.update({str(d): 0x30 + d for d in range(10)})
VK.update({f"Num{d}": 0x60 + d for d in range(10)})
VK.update({"Space": 0x20, "PageUp": 0x21, "PageDown": 0x22, "End": 0x23, "Home": 0x24, "Left": 0x25,
           "Up": 0x26, "Right": 0x27, "Down": 0x28, "Insert": 0x2D, "Delete": 0x2E, "Pause": 0x13,
           "ScrollLock": 0x91, "Num*": 0x6A, "Num+": 0x6B, "Num-": 0x6D, "Num.": 0x6E, "Num/": 0x6F})


def parse_combo(combo):
    """'Ctrl+Alt+F6' -> (modifier flags, virtual key); (0, 0) when empty or unknown."""
    parts = [p.strip() for p in str(combo or "").split("+") if p.strip()]
    if not parts:
        return 0, 0
    mods = 0
    for part in parts[:-1]:
        mods |= MODS.get(part, 0)
    return mods, VK.get(parts[-1], 0)
