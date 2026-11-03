import string
import sys
import unittest
from pathlib import Path


SCRIPTS_DIR = Path(__file__).parents[1] / "skill" / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

from guacamole_keys import SHIFT_MODIFIER, key_events  # noqa: E402


PRINTABLE_ASCII = "".join(chr(code) for code in range(0x20, 0x7F))


class KeyEventShapeTests(unittest.TestCase):
    def test_returns_key_down_then_key_up(self):
        events = key_events("a")

        self.assertEqual([event["type"] for event in events], ["keyDown", "keyUp"])

    def test_key_up_does_not_emit_text(self):
        _, key_up = key_events("a")

        self.assertNotIn("text", key_up)
        self.assertNotIn("unmodifiedText", key_up)

    def test_every_printable_ascii_character_is_mapped(self):
        for char in PRINTABLE_ASCII:
            with self.subTest(char=char):
                events = key_events(char)
                self.assertEqual(len(events), 2)
                self.assertEqual(events[0]["text"], char)
                self.assertEqual(events[0]["key"], char)


class LetterTests(unittest.TestCase):
    def test_lowercase_letter(self):
        key_down, key_up = key_events("q")

        self.assertEqual(key_down["code"], "KeyQ")
        self.assertEqual(key_down["windowsVirtualKeyCode"], ord("Q"))
        self.assertEqual(key_down["modifiers"], 0)
        self.assertEqual(key_down["text"], "q")
        self.assertEqual(key_down["unmodifiedText"], "q")
        self.assertEqual(key_up["modifiers"], 0)

    def test_uppercase_letter_uses_shift_and_lowercase_base(self):
        key_down, key_up = key_events("Q")

        self.assertEqual(key_down["code"], "KeyQ")
        self.assertEqual(key_down["windowsVirtualKeyCode"], ord("Q"))
        self.assertEqual(key_down["modifiers"], SHIFT_MODIFIER)
        self.assertEqual(key_down["text"], "Q")
        self.assertEqual(key_down["unmodifiedText"], "q")
        self.assertEqual(key_up["modifiers"], SHIFT_MODIFIER)


class NumberAndSpaceTests(unittest.TestCase):
    def test_digit(self):
        key_down, _ = key_events("7")

        self.assertEqual(key_down["code"], "Digit7")
        self.assertEqual(key_down["windowsVirtualKeyCode"], ord("7"))
        self.assertEqual(key_down["modifiers"], 0)
        self.assertEqual(key_down["text"], "7")

    def test_space(self):
        key_down, _ = key_events(" ")

        self.assertEqual(key_down["code"], "Space")
        self.assertEqual(key_down["windowsVirtualKeyCode"], 32)
        self.assertEqual(key_down["modifiers"], 0)
        self.assertEqual(key_down["text"], " ")
        self.assertEqual(key_down["unmodifiedText"], " ")

    def test_shifted_digit_symbol(self):
        key_down, _ = key_events("!")

        self.assertEqual(key_down["code"], "Digit1")
        self.assertEqual(key_down["windowsVirtualKeyCode"], ord("1"))
        self.assertEqual(key_down["modifiers"], SHIFT_MODIFIER)
        self.assertEqual(key_down["text"], "!")
        self.assertEqual(key_down["unmodifiedText"], "1")


class RequiredSymbolTests(unittest.TestCase):
    def assert_symbol(self, char, code, virtual_key_code, shifted, base):
        key_down, key_up = key_events(char)

        self.assertEqual(key_down["code"], code)
        self.assertEqual(key_down["windowsVirtualKeyCode"], virtual_key_code)
        self.assertEqual(key_down["modifiers"], SHIFT_MODIFIER if shifted else 0)
        self.assertEqual(key_down["text"], char)
        self.assertEqual(key_down["unmodifiedText"], base)
        self.assertEqual(key_up["code"], code)
        self.assertEqual(key_up["key"], char)

    def test_slash(self):
        self.assert_symbol("/", "Slash", 191, False, "/")

    def test_period(self):
        self.assert_symbol(".", "Period", 190, False, ".")

    def test_hyphen(self):
        self.assert_symbol("-", "Minus", 189, False, "-")

    def test_colon_requires_shift(self):
        self.assert_symbol(":", "Semicolon", 186, True, ";")

    def test_pipe_requires_shift(self):
        self.assert_symbol("|", "Backslash", 220, True, "\\")

    def test_other_symbols(self):
        cases = {
            ",": ("Comma", 188, False, ","),
            ";": ("Semicolon", 186, False, ";"),
            "=": ("Equal", 187, False, "="),
            "[": ("BracketLeft", 219, False, "["),
            "\\": ("Backslash", 220, False, "\\"),
            "]": ("BracketRight", 221, False, "]"),
            "'": ("Quote", 222, False, "'"),
            "`": ("Backquote", 192, False, "`"),
            "?": ("Slash", 191, True, "/"),
            "<": ("Comma", 188, True, ","),
            ">": ("Period", 190, True, "."),
            "_": ("Minus", 189, True, "-"),
            "+": ("Equal", 187, True, "="),
            ":": ("Semicolon", 186, True, ";"),
            '"': ("Quote", 222, True, "'"),
            "|": ("Backslash", 220, True, "\\"),
            "{": ("BracketLeft", 219, True, "["),
            "}": ("BracketRight", 221, True, "]"),
            "~": ("Backquote", 192, True, "`"),
            "@": ("Digit2", 50, True, "2"),
            "#": ("Digit3", 51, True, "3"),
            "$": ("Digit4", 52, True, "4"),
            "%": ("Digit5", 53, True, "5"),
            "^": ("Digit6", 54, True, "6"),
            "&": ("Digit7", 55, True, "7"),
            "*": ("Digit8", 56, True, "8"),
            "(": ("Digit9", 57, True, "9"),
            ")": ("Digit0", 48, True, "0"),
        }
        for char, (code, virtual_key_code, shifted, base) in cases.items():
            with self.subTest(char=char):
                self.assert_symbol(char, code, virtual_key_code, shifted, base)

    def test_shift_is_only_set_for_uppercase_letters_and_shifted_symbols(self):
        unshifted = set(string.ascii_lowercase + string.digits + " `-=[\\];',./")
        for char in PRINTABLE_ASCII:
            with self.subTest(char=char):
                modifiers = key_events(char)[0]["modifiers"]
                if char in unshifted:
                    self.assertEqual(modifiers, 0)
                else:
                    self.assertEqual(modifiers, SHIFT_MODIFIER)


class RejectionTests(unittest.TestCase):
    def test_control_characters_are_rejected(self):
        for char in ("\n", "\r", "\t", "\x00", "\x1b", "\x7f"):
            with self.subTest(char=repr(char)):
                with self.assertRaises(ValueError):
                    key_events(char)

    def test_non_ascii_is_rejected(self):
        for char in ("é", "中", "🌔"):
            with self.subTest(char=char):
                with self.assertRaises(ValueError):
                    key_events(char)

    def test_unexpected_input_is_rejected_not_dropped(self):
        for value in ("", "ab", None, 65):
            with self.subTest(value=repr(value)):
                with self.assertRaises((TypeError, ValueError)):
                    key_events(value)


if __name__ == "__main__":
    unittest.main()
