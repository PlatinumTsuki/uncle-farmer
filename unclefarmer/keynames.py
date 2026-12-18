"""The key names the agent understands (agent/.../Keys.java, its KEYS table), shared by the windows
that take a key from the player and by the script checker, which refuses a name the game could not
press before anything runs."""

from __future__ import annotations

KNOWN_KEYS = set("abcdefghijklmnopqrstuvwxyz0123456789") | {
    ".", ",", ";", "/", "'", "-", "=", "[", "]", "\\", "space", "enter", "esc", "tab", "backspace",
    "delete", "up", "down", "left", "right", "lctrl", "rctrl", "alt", "shift", "`", "capslock"} | {
    "f%d" % i for i in range(1, 13)} | {"num%d" % i for i in range(10)}


def key_ok(text: str) -> bool:
    """One key, or a combination like lctrl+alt+up, in the names the agent understands."""
    parts = text.strip().lower().split("+")
    return bool(text.strip()) and " " not in text.strip() and all(p in KNOWN_KEYS for p in parts)
