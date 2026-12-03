"""Printable US keyboard characters as Chrome Input.dispatchKeyEvent parameters."""
SHIFT_MODIFIER = 8
_KEYBOARD = {}

# Plain character, shifted character, physical key, Windows virtual key.
for plain, shifted, code, vk in (
    (' ', None, 'Space', 32),
    ('`', '~', 'Backquote', 192),
    ('-', '_', 'Minus', 189),
    ('=', '+', 'Equal', 187),
    ('[', '{', 'BracketLeft', 219),
    (']', '}', 'BracketRight', 221),
    ('\\', '|', 'Backslash', 220),
    (';', ':', 'Semicolon', 186),
    ("'", '"', 'Quote', 222),
    (',', '<', 'Comma', 188),
    ('.', '>', 'Period', 190),
    ('/', '?', 'Slash', 191),
):
    _KEYBOARD[plain] = (plain, code, vk)
    if shifted:
        _KEYBOARD[shifted] = (plain, code, vk)
for digit, shifted in zip("0123456789", ")!@#$%^&*("):
    _KEYBOARD[digit] = _KEYBOARD[shifted] = (digit, "Digit" + digit, ord(digit))


def key_events(char):
    if not isinstance(char, str) or len(char) != 1 or not " " <= char <= "~":
        raise ValueError("Guacamole input requires one printable ASCII character")
    if char.isalpha():
        base, code, vk = char.lower(), "Key" + char.upper(), ord(char.upper())
    else:
        base, code, vk = _KEYBOARD[char]
    shared = {"key": char, "code": code, "windowsVirtualKeyCode": vk,
              "modifiers": SHIFT_MODIFIER if char != base else 0}
    return [{"type": "keyDown", **shared, "text": char, "unmodifiedText": base},
            {"type": "keyUp", **shared}]
