#!/usr/bin/env python3
"""Operate one URL-bound xterm.js or Guacamole terminal via WebBridge."""
import argparse
from contextlib import contextmanager
import json
import time

import promo
from guacamole_keys import key_events
from webbridge_client import configure_utf8_output, post_command


# Runs in the page. Use the public xterm buffer API, never the renderer DOM.
# Read bounded rows and only the active logical input line for echo verification.
PROBE = r"""
function inspectTerminal(visible=false) {
const t = window.term, x = document.querySelector('.xterm');
if (x && document.querySelectorAll('.xterm').length === 1 && t?.element === x && t.buffer?.active && t.textarea && x.contains(t.textarea)) {
    const b = t.buffer.active, y = b.baseY + b.cursorY;
    let prefix = b.getLine(y)?.translateToString(false, 0, b.cursorX) || '';
    for (let i = y; i > 0 && i > y - 32 && b.getLine(i)?.isWrapped; i--) {
        prefix = b.getLine(i-1).translateToString(false) + prefix;
    }
    const lines = [];
    let end = y, start = 0;
    if (visible) {
        start = b.viewportY;
        end = start + t.rows - 1;
        while (end > start && !b.getLine(end)?.translateToString(true)) end--;
    }
    for (let i = Math.max(start, end - 39); i <= end; i++) {
        lines.push((b.getLine(i)?.translateToString(true) || '').slice(0, 1000));
    }
    const atEnd = !b.getLine(y)?.translateToString(true, b.cursorX) && !b.getLine(y+1)?.isWrapped;
    return {kind:'xterm', prefix:prefix.slice(-4096), atEnd, lines, row:y, buffer:b.type,
            writable:!t.options.disableStdin, focused:document.activeElement === t.textarea};
}
if ((window.Guacamole?.Keyboard || document.querySelector('.client-view .display canvas'))
    && document.querySelector('canvas') && /\/(?:guacamole|html5)\//i.test(location.pathname)
    && /^#\/client\//.test(location.hash)) {
    return {kind:'guacamole', readout:'screenshot'};
}
return {kind:'unsupported', readout:'screenshot'};
}
"""


class Terminal:
    def __init__(self, session, url, daemon, timeout):
        self.session, self.url, self.daemon, self.timeout = session, url, daemon, timeout
        tabs = self.call('list_tabs', {}).get('tabs', [])
        targets = [tab for tab in tabs if tab.get('url') == url]
        if len(targets) != 1 or not isinstance(targets[0].get('tabId'), int):
            raise ValueError('expected one exact URL in session; use find_tab or a dedicated session')
        self.tab = targets[0]['tabId']

    def call(self, action, args):
        if hasattr(self, 'tab'):
            args = {**args, 'tabId': self.tab}
        data = post_command(action, args, self.session, self.daemon, self.timeout).get('data')
        if not isinstance(data, dict) or data.get('success') is False or data.get('error'):
            raise RuntimeError(f'{action} failed; inspect the terminal before retrying')
        return data

    def evaluate(self, body):
        guard = 'if(location.href !== ' + json.dumps(self.url) + ') return {error:"target_changed"};'
        data = self.call('evaluate', {'code': '(() => {' + guard + body + '})()'})
        value = data.get('value')
        if not isinstance(value, dict) or value.get('error'):
            raise ValueError(value.get('error') if isinstance(value, dict) else 'unexpected evaluate result')
        return value

    def state(self, visible=False):
        return self.evaluate(PROBE + 'return inspectTerminal(' + json.dumps(visible) + ');')

    def guarded(self, kind, js):
        return self.evaluate(PROBE + 'const s=inspectTerminal(); if(s.kind!==' +
                             json.dumps(kind) + ') return {error:"terminal_changed"};' + js)

    @contextmanager
    def native_input(self):
        # The daemon can accept CDP keys for a background tab that receives no
        # actual keyboard events until focus emulation is enabled.
        method = 'Emulation.setFocusEmulationEnabled'
        self.call('cdp', {'method': method, 'params': {'enabled': True}})
        try:
            yield
        finally:
            self.call('cdp', {'method': method, 'params': {'enabled': False}})

    def key(self, key, kind, expected=None):
        with self.native_input():
            if kind == 'xterm':
                check = '' if expected is None else (
                    'if(!s.atEnd || s.prefix!==' + json.dumps(expected) + ') return {error:"echo_changed"};')
                self.guarded(kind, check + 'if(!s.writable) return {error:"terminal_read_only"};'
                             'window.term.focus(); if(document.activeElement!==window.term.textarea)'
                             'return {error:"terminal_focus_failed"}; return {ok:true};')
            else:
                self.guarded(kind, CANVAS_FOCUS)
            self.call('send_keys', {'keys': key})

    def wait(self, observe):
        deadline = time.monotonic() + self.timeout
        while True:
            state = self.state()
            if state['kind'] != 'xterm':
                raise ValueError('terminal_changed')
            result = observe(state)
            if result is not None:
                return result
            if time.monotonic() >= deadline:
                return None
            time.sleep(min(.12, max(0, deadline - time.monotonic())))


CANVAS_FOCUS = """
const el=document.activeElement;
if (el !== document.body && !el?.matches('canvas,.display') && !el?.closest('.display canvas'))
    return {error:'focus_is_form_control'};
return {ok:true};
"""


def changed_lines(before, after):
    """Align the common recent rows. A repeated, unchanged prompt cannot match."""
    if before['buffer'] != after['buffer']:
        return after['lines']
    start = before['row'] - len(before['lines']) + 1
    offset = after['row'] - len(after['lines']) + 1
    return [line for i, line in enumerate(after['lines'], offset)
            if not 0 <= i - start < len(before['lines']) or line != before['lines'][i-start]]


def operate(term, args):
    before = term.state(visible=args.action == 'read')
    kind = before['kind']
    if args.action == 'read':
        if kind == 'xterm':
            return {'kind': kind, 'lines': before['lines'][-args.lines:]}
        return {'kind': kind, 'readout': 'screenshot'}
    if kind == 'unsupported':
        raise ValueError('unsupported_terminal')
    if kind == 'xterm' and not before['writable']:
        raise ValueError('terminal_read_only')
    if args.action == 'key':
        term.key(args.key, kind)
        return {'kind': kind, 'key_dispatched': True}
    line = args.text
    if not line or len(line) > 1024 or not line.isprintable():
        raise ValueError('text must be a single printable line (1–1024 characters)')
    if kind == 'guacamole':
        if args.enter or args.expect:
            raise ValueError('canvas_requires_separate_screenshot_then_key')
        # Validate the whole input before the first keyboard event.
        events = [event for char in line for event in key_events(char)]
        with term.native_input():
            for event in events:
                term.guarded(kind, CANVAS_FOCUS)
                term.call('cdp', {'method': 'Input.dispatchKeyEvent', 'params': event})
        return {'kind': kind, 'input_dispatched': True, 'echo_verified': False, 'readout': 'screenshot'}
    if args.enter and not before['atEnd']:
        raise ValueError('cursor_is_not_at_line_end')
    expected = (before['prefix'] + line)[-4096:]
    if expected == before['prefix']:
        raise ValueError('ambiguous_echo')
    term.guarded(kind, 'const t=window.term; if(typeof t.paste!=="function" || t.options.disableStdin)'
                 'return {error:"paste_unavailable"}; t.focus(); t.paste(' + json.dumps(line) + '); return {ok:true};')
    echoed = term.wait(lambda s: s if s['prefix'] == expected and s['buffer'] == before['buffer'] else None)
    result = {'kind': kind, 'input_dispatched': True, 'echo_verified': echoed is not None,
              'enter_dispatched': False}
    if echoed is None:
        return {**result, 'error': 'echo_timeout'}
    if args.enter:
        term.key('Enter', kind, expected)
        result['enter_dispatched'] = True
    if args.expect:
        latest = []
        def observe(s):
            latest[:] = changed_lines(echoed, s)
            return True if any(args.expect in v for v in latest) else None
        matched = term.wait(observe) is True
        result.update(matched=matched, lines=latest[-args.lines:])
        if not matched:
            result['error'] = 'output_timeout'
    return result


def main():
    configure_utf8_output()
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('action', choices=['read', 'send', 'key'])
    p.add_argument('--session', required=True)
    p.add_argument('--url', required=True, help='exact selected terminal URL, including fragment')
    p.add_argument('--text')
    p.add_argument('--enter', action='store_true')
    p.add_argument('--expect', help='literal substring in changed output after Enter')
    p.add_argument('--key', choices=['Enter', 'Tab', 'Space', 'Escape', 'ArrowUp', 'ArrowDown', 'Ctrl+C'])
    p.add_argument('--lines', type=int, choices=range(1, 41), default=12, metavar='1..40')
    p.add_argument('--timeout', type=int, choices=range(1, 61), default=5, metavar='1..60')
    p.add_argument('--daemon-url', default='http://127.0.0.1:10086')
    a = p.parse_args()
    if ((a.action == 'send') != (a.text is not None) or (a.action == 'key') != bool(a.key)
            or (a.enter and a.action != 'send') or (a.expect is not None and not (a.expect and a.enter))):
        p.error('send requires --text; --expect requires --enter; key requires --key')
    try:
        result = operate(Terminal(a.session, a.url, a.daemon_url, a.timeout), a)
    except (RuntimeError, ValueError, KeyError) as e:
        result = {'error': str(e)}
    print(json.dumps(result, ensure_ascii=False))
    return int('error' in result)


if __name__ == '__main__':
    raise SystemExit(promo.run(main))
