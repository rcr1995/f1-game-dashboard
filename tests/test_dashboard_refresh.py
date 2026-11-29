"""Refresh recovery uses native component events without reloading the page."""

from __future__ import annotations

import json
import shutil
import subprocess
import unittest
from unittest.mock import Mock, patch

import dashboard_refresh


class RefreshMountTests(unittest.TestCase):
    def test_bridge_is_hidden_and_registers_its_native_trigger(self):
        component = Mock(return_value={})
        with patch("streamlit.components.v2.component", return_value=component) as register:
            dashboard_refresh.mount_browser_refresh()

        self.assertEqual(register.call_args.args, ("f1_workbook_refresh",))
        self.assertEqual(register.call_args.kwargs["js"], dashboard_refresh.BRIDGE_JS)
        options = component.call_args.kwargs
        self.assertEqual(options["key"], "public_workbook_refresh")
        self.assertEqual(options["height"], 0)
        self.assertTrue(callable(options["on_check_change"]))
        # Receiving a check must not itself request a full application rerun.
        with patch("streamlit.rerun") as rerun:
            options["on_check_change"]()
        rerun.assert_not_called()
        self.assertEqual(dashboard_refresh.POLL_SECONDS, 15)


@unittest.skipUnless(shutil.which("node"), "Node is required for isolated component checks")
class RefreshJavascriptTests(unittest.TestCase):
    def test_heartbeat_resume_throttling_and_disposal(self):
        # This executes the fixed component against a fake event loop. It never
        # controls a browser, reads a real profile, or makes a network request.
        script = r"""
const assert = require('node:assert/strict');
const fs = require('node:fs');
const source = JSON.parse(fs.readFileSync(0, 'utf8'));
const mount = new Function(source.replace('export default function', 'return function'))();
class Events {
    constructor() { this.listeners = new Map(); }
    addEventListener(name, listener) {
        if (!this.listeners.has(name)) this.listeners.set(name, new Set());
        this.listeners.get(name).add(listener);
    }
    removeEventListener(name, listener) { this.listeners.get(name)?.delete(listener); }
    emit(name) { for (const listener of this.listeners.get(name) || []) listener({type:name}); }
    count() { return [...this.listeners.values()].reduce((sum, entries) => sum + entries.size, 0); }
}
let now = 100000;
Date.now = () => now;
const intervals = new Map();
let nextTimer = 0;
global.setInterval = (listener, delay) => {
    const id = ++nextTimer;
    intervals.set(id, {listener, delay});
    return id;
};
global.clearInterval = id => intervals.delete(id);
global.window = new Events();
global.document = new Events();
document.visibilityState = 'visible';
window.setInterval = setInterval;
window.clearInterval = clearInterval;
const forbidden = () => { throw Error('Refresh must use the native component trigger'); };
window.location = {reload:forbidden};
window.fetch = global.fetch = forbidden;
Object.defineProperty(window, 'localStorage', {get:forbidden});
Object.defineProperty(window, 'sessionStorage', {get:forbidden});
const sent = [];
const send = (name, value) => {
    assert.equal(name, 'check');
    assert.equal(typeof value, 'number');
    assert.equal(value, now);
    sent.push(value);
};
const dispose = mount({setTriggerValue:send});
assert.equal(typeof dispose, 'function');
assert.deepEqual(sent, []); // Mounting must not cause an application rerun loop.
assert.equal(intervals.size, 1);
assert.equal([...intervals.values()][0].delay, 30000);
assert.equal(window.count(), 3);
assert.equal(document.count(), 1);
const tick = () => [...intervals.values()].forEach(timer => timer.listener());

now += 30000;
tick();
assert.deepEqual(sent, [now]);
document.visibilityState = 'hidden';
now += 30000;
tick();
window.emit('focus');
assert.equal(sent.length, 1); // Sleeping/background pages do not keep polling.

document.visibilityState = 'visible';
document.emit('visibilitychange');
assert.equal(sent.length, 2); // Returning checks immediately, independent of timers.
window.emit('focus');
window.emit('online');
window.emit('pageshow');
assert.equal(sent.length, 2); // A single browser wake can emit all four events.
now += 1001;
window.emit('online');
assert.equal(sent.length, 3);
now += 1001;
window.emit('pageshow');
assert.equal(sent.length, 4);
now += 1001;
window.emit('focus');
assert.equal(sent.length, 5);

dispose();
assert.equal(intervals.size, 0);
assert.equal(window.count(), 0);
assert.equal(document.count(), 0);
now += 30000;
window.emit('focus');
document.emit('visibilitychange');
tick();
assert.equal(sent.length, 5); // Navigating to Admin leaves no public-page timers.

const disposeAgain = mount({setTriggerValue:send});
assert.equal(sent.length, 5);
assert.equal(intervals.size, 1);
now += 30000;
tick();
assert.equal(sent.length, 6); // A later public visit installs exactly one heartbeat.
disposeAgain();
assert.equal(intervals.size, 0);
console.log('Refresh heartbeat and resume checks passed');
"""
        result = subprocess.run(
            [shutil.which("node"), "-e", script],
            input=json.dumps(dashboard_refresh.BRIDGE_JS),
            text=True,
            capture_output=True,
            check=False,
            timeout=20,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
