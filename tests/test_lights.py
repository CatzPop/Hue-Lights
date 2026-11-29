import io
import os
import queue
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from contextlib import redirect_stdout

import lights
from tests.fakes import FakeBridge, RecordingSleep

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GROUP = 1


def run(fn, *args, **kwargs):
    out = io.StringIO()
    with redirect_stdout(out):
        result = fn(*args, **kwargs)
    return result, out.getvalue()


class ImportTest(unittest.TestCase):
    def test_imports_have_no_side_effects(self):
        # Fresh interpreter: importing must not pair, read settings, open a session, need socketio or print.
        code = ("import sys; sys.path.insert(0, sys.argv[1]); import lights, handlers; "
                "print(sorted(m for m in ('settings', 'config', 'hue', 'requests', 'socketio') if m in sys.modules)); "
                "import app; print(sorted(m for m in ('hue', 'requests', 'socketio') if m in sys.modules))")
        result = subprocess.run([sys.executable, "-I", "-c", code, ROOT],
                                capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.splitlines(), ["[]", "[]"])


class FakeBridgeTest(unittest.TestCase):
    def test_drops_exact_share(self):
        b = FakeBridge(drop_share=0.25)
        for _ in range(8):
            b.set_group(GROUP, {'on': True})
        self.assertEqual(len(b.sent), 8)
        self.assertEqual(len(b.dropped), 2)
        self.assertEqual(len(b.applied), 6)

    def test_seeded_drops_repeat(self):
        def dropped(seed):
            b = FakeBridge(drop_share=0.5, seed=seed)
            for i in range(20):
                b.set_group(GROUP, {'bri': i})
            return b.dropped
        self.assertEqual(dropped(3), dropped(3))
        self.assertTrue(0 < len(dropped(3)) < 20)


class TriggerEffectTest(unittest.TestCase):
    def test_command_and_timing_sequence_unchanged(self):
        b, sleep = FakeBridge(), RecordingSleep()
        _, out = run(lights.trigger_effect, b, GROUP, 'follow', sleep)
        select = {'alert': 'select'}
        self.assertEqual(b.sent, [
            (GROUP, lights.EFFECTS['follow']),
            (GROUP, select), (GROUP, select), (GROUP, select),
            (GROUP, {'alert': 'none'}),
            (GROUP, lights.DEFAULT_WHITE),
            (GROUP, lights.DEFAULT_WHITE),
        ])
        self.assertEqual(sleep.calls, [0.5, 1.5, 1.5, 1.5, 0.3, 0.5, 3])
        self.assertIn("[Lights] Triggering alert: follow", out)
        self.assertIn("[Lights] Reset to white after: follow", out)

    def test_every_effect_flashes(self):
        for event_type in lights.EFFECTS:
            b = FakeBridge()
            run(lights.trigger_effect, b, GROUP, event_type, RecordingSleep())
            self.assertEqual(b.sent[0], (GROUP, lights.EFFECTS[event_type]))

    def test_lights_off_skips(self):
        b, sleep = FakeBridge(any_on=False), RecordingSleep()
        _, out = run(lights.trigger_effect, b, GROUP, 'raid', sleep)
        self.assertEqual(b.sent, [])
        self.assertEqual(sleep.calls, [])
        self.assertIn("Lights are off. Skipping alert: raid", out)

    def test_unreadable_state_skips(self):
        b = FakeBridge(unauthorized=True)  # get_group returns an error list, not a dict
        _, out = run(lights.trigger_effect, b, GROUP, 'raid', RecordingSleep())
        self.assertEqual(b.sent, [])
        self.assertIn("Could not read light state", out)

    def test_unknown_type_skips_without_reading(self):
        b = FakeBridge()
        _, out = run(lights.trigger_effect, b, GROUP, 'nope', RecordingSleep())
        self.assertEqual((b.sent, b.reads), ([], 0))
        self.assertIn("no configured effect", out)

    def test_bridge_errors_are_printed(self):
        b = FakeBridge(error="parameter, hue, not available")
        _, out = run(lights.trigger_effect, b, GROUP, 'bits', RecordingSleep())
        self.assertIn("[Lights] Bridge error: parameter, hue, not available", out)

    def test_network_error_mid_flash_still_resets(self):
        b = FakeBridge(fail_on={1})
        _, out = run(lights.trigger_effect, b, GROUP, 'bits', RecordingSleep())
        self.assertIn("ERROR triggering effect", out)
        self.assertEqual(b.sent[-3:], [(GROUP, {'alert': 'none'}),
                                       (GROUP, lights.DEFAULT_WHITE), (GROUP, lights.DEFAULT_WHITE)])

    def test_dropped_commands_do_not_crash(self):
        # Baseline for later steps: today nothing notices the drops.
        b = FakeBridge(drop_share=0.5, seed=1)
        _, out = run(lights.trigger_effect, b, GROUP, 'donation', RecordingSleep())
        self.assertEqual(len(b.sent), 7)
        self.assertTrue(b.dropped)
        self.assertIn("Reset to white after: donation", out)


class AlertWorkerTest(unittest.TestCase):
    def test_processes_queue_in_order(self):
        b, q = FakeBridge(), queue.Queue()
        out = io.StringIO()
        with redirect_stdout(out):
            threading.Thread(target=lights.alert_worker, args=(q, b, GROUP, RecordingSleep()),
                             daemon=True).start()
            for event_type in ('follow', 'nope', 'raid'):
                q.put(event_type)
            deadline = time.monotonic() + 5
            while q.unfinished_tasks and time.monotonic() < deadline:
                time.sleep(0.01)
        self.assertEqual(q.unfinished_tasks, 0)
        colours = [state for _, state in b.sent if state.get('sat') == 255]
        self.assertEqual(colours, [lights.EFFECTS['follow'], lights.EFFECTS['raid']])
        self.assertIn("[Lights] Alert worker started.", out.getvalue())


class PrintGroupsTest(unittest.TestCase):
    def test_marks_selected_group(self):
        b = FakeBridge(groups={'2': {'name': 'Den', 'type': 'Zone'}, '1': {'name': 'Office', 'type': 'Room'}})
        _, out = run(lights.print_groups, b, 1)
        self.assertIn("[Lights]   ID 1: Office (Room)  <-- selected\n", out)
        self.assertIn("[Lights]   ID 2: Den (Zone)\n", out)
        self.assertLess(out.index("ID 1"), out.index("ID 2"))
        self.assertNotIn("WARNING", out)

    def test_warns_on_unknown_group(self):
        _, out = run(lights.print_groups, FakeBridge(), 9)
        self.assertIn("WARNING: GROUP_ID 9 was not found", out)


class PairBridgeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.key_path = os.path.join(self.tmp.name, '.python_hue')

    def tearDown(self):
        self.tmp.cleanup()

    def test_retries_then_repairs_rejected_key(self):
        import hue
        rejected, good = FakeBridge(unauthorized=True), FakeBridge()
        attempts = [hue.HueError("timed out"), rejected, good]

        def connect(ip, key_path):
            self.assertEqual((ip, key_path), ("192.0.2.1", self.key_path))
            item = attempts.pop(0)
            if isinstance(item, Exception):
                raise item
            return item

        sleep = RecordingSleep()
        b, out = run(lights.pair_bridge, "192.0.2.1", self.key_path, connect, sleep)
        self.assertIs(b, good)
        self.assertTrue(rejected.registered)
        self.assertEqual(sleep.calls, [lights.PAIRING_RETRY_DELAY])
        self.assertIn("No Hue bridge key found (first run)", out)
        self.assertIn("The bridge rejected the saved key.", out)
        self.assertIn("[Lights] Connected to Hue bridge at 192.0.2.1.", out)

    def test_waits_for_button_then_connects(self):
        import hue
        good = FakeBridge()
        attempts = [hue.RegistrationError("not pressed"), good]

        def connect(ip, key_path):
            item = attempts.pop(0)
            if isinstance(item, Exception):
                raise item
            return item

        sleep = RecordingSleep()
        b, out = run(lights.pair_bridge, "192.0.2.1", self.key_path, connect, sleep)
        self.assertIs(b, good)
        self.assertEqual(sleep.calls, [lights.PAIRING_RETRY_DELAY])
        self.assertIn("Waiting for the bridge button to be pressed", out)

    def test_bugs_are_not_retried_as_unreachable(self):
        def connect(ip, key_path):
            raise AttributeError("bug in the client")

        sleep = RecordingSleep()
        with self.assertRaises(AttributeError), redirect_stdout(io.StringIO()):
            lights.pair_bridge("192.0.2.1", self.key_path, connect, sleep)
        self.assertEqual(sleep.calls, [])

    def test_missing_requests_is_not_retried(self):
        def connect(ip, key_path):
            raise ImportError("No module named 'requests'")

        sleep = RecordingSleep()
        with self.assertRaises(ImportError), redirect_stdout(io.StringIO()):
            lights.pair_bridge("192.0.2.1", self.key_path, connect, sleep)
        self.assertEqual(sleep.calls, [])


if __name__ == '__main__':
    unittest.main()
