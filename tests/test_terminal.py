import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skill" / "scripts"))
from terminal import changed_lines, operate


class TerminalTest(unittest.TestCase):
    def test_only_new_rows_count_for_repeated_prompt(self):
        before = dict(buffer='normal', row=42, lines=['old result', 'router# show'])
        self.assertEqual(changed_lines(before, before), [])
        after = dict(buffer='normal', row=44, lines=['router# show', 'new result', 'router#'])
        self.assertEqual(changed_lines(before, after), ['new result', 'router#'])

    def test_no_echo_does_not_submit(self):
        term = Mock()
        term.state.return_value = dict(kind='xterm', prefix='router# ', atEnd=True,
                                       writable=True, buffer='normal')
        term.wait.return_value = None
        args = SimpleNamespace(action='send', text='interface g0/0', enter=True, expect='router')
        result = operate(term, args)
        self.assertEqual(result['error'], 'echo_timeout')
        self.assertFalse(result['enter_dispatched'])
        term.key.assert_not_called()

    def test_canvas_preflights_whole_input(self):
        term = Mock()
        term.state.return_value = dict(kind='guacamole')
        args = SimpleNamespace(action='send', text='g0/0中文', enter=False, expect=None)
        with self.assertRaises(ValueError):
            operate(term, args)
        args.text, args.enter = 'g0/0', True
        with self.assertRaises(ValueError):
            operate(term, args)
        term.call.assert_not_called()
        term.native_input.assert_not_called()
