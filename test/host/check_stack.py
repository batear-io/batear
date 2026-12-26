#!/usr/bin/env python3
"""
Worst-case stack check for the HTTP server task (wired detector).

The HTTP task runs the OTA upload, and the image check inside OTA logs a line
for every segment. If that path does not fit in the task's stack, the device
crashes at the end of every OTA and can only be recovered over a cable
(v3.2.1-4-g7b97129f did exactly this). This script reads the built ELF, adds
up the stack frames along the deepest call chain from the HTTP task through
every request handler, and fails if the stack set in main/http_api.cpp does
not leave enough room.

Calls through function pointers are not visible in the code, so the ones that
matter are added by hand: the HTTP server's own callbacks, the server calling
the handlers, ESP-IDF's logger calling our log hook, and the hook calling the
console.

Usage: check_stack.py build/batear.elf [--objdump xtensa-esp32s3-elf-objdump]
"""
import argparse
import functools
import pathlib
import re
import subprocess
import sys

# Room for an interrupt taken at the deepest point (the exception frame is
# saved on the interrupted task's stack) plus the task's start-up frame.
RESERVE = 512
# Extra margin on top, for paths this static view cannot see.
MARGIN = 512

# Calls that only happen on the way to a crash or from an interrupt handler.
EXCLUDE = re.compile(r'^(__assert_func|abort|esp_system_abort|panic_.*|esp_panic.*|'
                     r'.*FromISR|esp_crosscore_int_send.*|vPortYieldOtherCore)$')


def load(elf, objdump):
    out = subprocess.check_output([objdump, '-d', '--no-show-raw-insn', elf], text=True)
    frames, calls, refs, cur = {}, {}, {}, None
    for line in out.splitlines():
        m = re.match(r'^[0-9a-f]+ <(.+)>:$', line)
        if m:
            cur = m[1]
            calls.setdefault(cur, set())
            continue
        if cur is None:
            continue
        m = re.search(r'\sentry\s+a1, (0x[0-9a-f]+|\d+)', line)
        if m and cur not in frames:
            frames[cur] = int(m[1], 0)
        m = re.search(r'\s(?:call(?:0|4|8|12)|j)\s+[0-9a-f]+ <([^>+]+)>', line)
        if m:
            calls[cur].add(m[1])
        # Long calls (flash code calling RAM code, e.g. the logger) load the
        # target with l32r and then callx; callbacks are loaded the same way.
        # Count every function address a function loads as a call it may make.
        m = re.search(r'\sl32r\s.*\([0-9a-f]+ <([^>+]+)>\)', line)
        if m:
            refs.setdefault(cur, set()).add(m[1])
    for f, r in refs.items():
        calls[f] |= {x for x in r if x in calls}
    return frames, calls


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('elf')
    ap.add_argument('--objdump', default='xtensa-esp32s3-elf-objdump')
    ap.add_argument('--source', help='http_api.cpp (default: the one next to this script)')
    a = ap.parse_args()
    if a.source is None:
        a.source = pathlib.Path(__file__).resolve().parents[2] / 'main/http_api.cpp'

    m = re.search(r'config\.stack_size\s*=\s*(\d+)', pathlib.Path(a.source).read_text())
    stack = int(m[1]) if m else 4096           # ESP-IDF's HTTPD_DEFAULT_CONFIG
    frames, calls = load(a.elf, a.objdump)

    handlers = [f for f in frames if re.match(r'^_ZL\d+handle_\w+P9httpd_req$', f)]
    missing = [n for n in ('httpd_thread', 'httpd_uri', 'capture', 'vprintf') if n not in calls]
    if missing or not handlers:
        sys.exit(f'check_stack: symbols not found: {missing or "request handlers"}')
    calls['httpd_uri'] |= set(handlers)
    for f in calls:
        if re.match(r'^esp_log(_write|_writev|_va|_vprintf)?$', f):
            calls[f].add('capture')
    calls['capture'].add('vprintf')

    sys.setrecursionlimit(20000)
    on_path = set()

    @functools.lru_cache(maxsize=None)
    def deepest(f):
        on_path.add(f)
        best = (0, ())
        for c in calls.get(f, ()):
            if c in on_path or EXCLUDE.match(c):
                continue
            d = deepest(c)
            if d[0] > best[0]:
                best = d
        on_path.discard(f)
        return frames.get(f, 0) + best[0], (f,) + best[1]

    def deepest_to(target):
        """The deepest chain of frames from httpd_thread down to target (excluded)."""
        best, stack_ = None, [('httpd_thread', iter(sorted(calls.get('httpd_thread', ()))))]
        path, seen = ['httpd_thread'], {'httpd_thread'}
        while stack_:
            f, it = stack_[-1]
            c = next(it, None)
            if c is None:
                stack_.pop(); seen.discard(path.pop()); continue
            if c == target:
                d = sum(frames.get(x, 0) for x in path)
                if best is None or d > best[0]:
                    best = (d, tuple(path))
                continue
            if c in seen or EXCLUDE.match(c) or len(path) > 12 or not c.startswith(('httpd', 'cb_', 'read_', 'parse')):
                continue
            seen.add(c); path.append(c); stack_.append((c, iter(sorted(calls.get(c, ())))))
        return best and best[1]

    ota = next((f for f in handlers if 'handle_ota' in f), None)
    if ota is None:
        sys.exit('check_stack: OTA handler not found')

    def show(title, root, prefix=()):
        depth, chain = deepest(root)
        chain = tuple(prefix) + chain
        depth += sum(frames.get(f, 0) for f in prefix)
        need = depth + RESERVE + MARGIN
        print(f'{title}: {depth} B +{RESERVE} B interrupt reserve +{MARGIN} B margin '
              f'= {need} B of {stack} B')
        for f in chain:
            print(f'  {frames.get(f, 0):5d}  {f}')
        return need

    # The path into the OTA handler, found the same way, so it can be shown on
    # its own: it is the one that matters most, and a broken call graph that
    # cannot reach it would make the overall number meaningless.
    on_path.add(ota)
    path_to = deepest_to(ota)
    on_path.discard(ota)
    if path_to is None:
        sys.exit('check_stack: no call path from the HTTP task to the OTA handler')
    need = max(show('Deepest path in the HTTP task', 'httpd_thread'),
               show('Deepest path through OTA', ota, path_to))
    if need > stack:
        sys.exit(f'FAIL: the HTTP task needs {need} B but has {stack} B')
    print('OK')


if __name__ == '__main__':
    main()
