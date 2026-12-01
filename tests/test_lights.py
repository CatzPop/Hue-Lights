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
from tests.fakes import FakeBridge, RecordingSleep, default_lights, shown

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
    def test_flash_sequence_and_timing(self):
        b, sleep = FakeBridge(), RecordingSleep()
        _, out = run(lights.trigger_effect, b, GROUP, 'follow', sleep)
        select = {'alert': 'select'}
        self.assertEqual(b.sent, [  # group commands: flash unchanged, white resets gone
            (GROUP, lights.EFFECTS['follow']),
            (GROUP, select),
            (GROUP, {'alert': 'none'}),
        ])
        self.assertEqual(sleep.calls, [0.5, 1.5, 0.3, lights.RESTORE_SETTLE, 1])
        self.assertIn("[Lights] Triggering alert: follow", out)
        self.assertEqual(shown(b.lights), shown(default_lights()))

    def test_every_effect_flashes(self):
        for event_type in lights.EFFECTS:
            b = FakeBridge()
            run(lights.trigger_effect, b, GROUP, event_type, RecordingSleep())
            self.assertEqual(b.sent[0], (GROUP, lights.EFFECTS[event_type]))

    def test_configured_effects_pulses_and_cooldown(self):
        b, sleep = FakeBridge(), RecordingSleep()
        effects = lights.make_effects({'follow': 1234})
        run(lights.trigger_effect, b, GROUP, 'follow', sleep, effects, 2, 7.5)
        self.assertEqual(b.sent[0], (GROUP, dict(lights.EFFECTS['follow'], hue=1234)))
        self.assertEqual(b.sent.count((GROUP, {'alert': 'select'})), 2)
        self.assertEqual(sleep.calls, [0.5, 1.5, 1.5, 0.3, lights.RESTORE_SETTLE, 7.5])

    def test_make_effects_keeps_defaults_and_copies(self):
        effects = lights.make_effects({'raid': 9000})
        self.assertEqual(effects['raid']['hue'], 9000)
        self.assertEqual(effects['bits'], lights.EFFECTS['bits'])
        self.assertEqual(lights.EFFECTS['raid']['hue'], 0)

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

    def test_network_error_mid_flash_still_restores(self):
        b = FakeBridge(fail_on={1})
        _, out = run(lights.trigger_effect, b, GROUP, 'bits', RecordingSleep())
        self.assertIn("ERROR triggering effect", out)
        self.assertEqual(b.sent[-1], (GROUP, {'alert': 'none'}))
        self.assertEqual(shown(b.lights), shown(default_lights()))

    def test_network_error_on_alert_stop_still_restores(self):
        b = FakeBridge(fail_on={2})
        _, out = run(lights.trigger_effect, b, GROUP, 'bits', RecordingSleep())
        self.assertIn("ERROR stopping the alert", out)
        self.assertEqual(shown(b.lights), shown(default_lights()))

    def test_unreadable_lights_skip(self):
        b = FakeBridge(lights_error=True)
        _, out = run(lights.trigger_effect, b, GROUP, 'raid', RecordingSleep())
        self.assertEqual((b.sent, b.light_sent), ([], []))
        self.assertIn("Could not read light state", out)


class SignalingTest(unittest.TestCase):
    def flash(self, b, **kwargs):
        sleep = RecordingSleep()
        _, out = run(lights.trigger_effect, b, GROUP, 'raid', sleep, flash_mode='signaling', **kwargs)
        return sleep, out

    def test_signals_each_lit_light_and_sends_no_v1_commands(self):
        b = FakeBridge()
        sleep, _ = self.flash(b)
        xy = lights.hue_to_xy(lights.EFFECTS['raid']['hue'])
        self.assertEqual(b.signaled, [(f'v2-{i}', 1500, xy) for i in '123'])  # light 4 is off
        self.assertEqual((b.sent, b.light_sent), ([], []))
        self.assertEqual(sleep.calls, [1.5, 1])

    def test_duration_follows_pulse_count_and_cooldown(self):
        b = FakeBridge()
        sleep, _ = self.flash(b, pulse_count=2, cooldown=4)
        self.assertEqual({d for _, d, _ in b.signaled}, {3000})
        self.assertEqual(sleep.calls, [3.0, 4])

    def test_unsupported_light_falls_back_to_pulse(self):
        b = FakeBridge(signal_lights={'1': 'v2-1', '2': 'v2-2'})
        _, out = self.flash(b)
        self.assertEqual(b.signaled, [])
        self.assertEqual(b.sent[0], (GROUP, lights.EFFECTS['raid']))
        self.assertEqual(shown(b.lights), shown(default_lights()))
        self.assertIn("support signaling", out)

    def test_v2_error_falls_back_to_pulse(self):
        b = FakeBridge(signal_error=True)
        _, out = self.flash(b)
        self.assertEqual(b.sent[0], (GROUP, lights.EFFECTS['raid']))
        self.assertEqual(shown(b.lights), shown(default_lights()))
        self.assertIn("Signaling unavailable", out)

    def test_signal_failing_midway_falls_back_to_pulse(self):
        b = FakeBridge()
        original = b.signal_light

        def flaky(v2_id, duration_ms, xy):
            if v2_id == 'v2-2':
                raise OSError('boom')
            original(v2_id, duration_ms, xy)
        b.signal_light = flaky
        _, out = self.flash(b)
        self.assertEqual(len(b.signaled), 1)
        self.assertEqual(b.sent[0], (GROUP, lights.EFFECTS['raid']))
        self.assertIn("Signaling light 2 failed", out)

    def test_default_mode_never_uses_v2(self):
        b = FakeBridge()
        run(lights.trigger_effect, b, GROUP, 'raid', RecordingSleep())
        self.assertEqual(b.signaled, [])

    def test_off_lights_still_skip(self):
        b = FakeBridge(any_on=False)
        self.flash(b)
        self.assertEqual((b.signaled, b.sent), ([], []))

    def test_hue_to_xy(self):
        red, green, blue = (lights.hue_to_xy(h) for h in (0, 25500, 46920))
        self.assertAlmostEqual(red[0], 0.70, delta=0.02)
        self.assertGreater(green[1], 0.6)
        self.assertLess(blue[1], 0.1)
        self.assertEqual(lights.hue_to_xy(0), lights.hue_to_xy(65535))


class RestoreTest(unittest.TestCase):
    def test_scenes_come_back_with_drops(self):
        # Random drops of a quarter of all writes (flash and restore alike), many seeds
        for seed in range(30):
            b = FakeBridge(drop_share=0.25, seed=seed)
            _, out = run(lights.trigger_effect, b, GROUP, 'donation', RecordingSleep())
            self.assertEqual(shown(b.lights), shown(default_lights()), f"seed {seed}\n{out}")
            self.assertIn("lights after: donation", out)

    def test_half_of_all_writes_dropped(self):
        # Every 2nd write lost, honest read-back: the resend loop catches them
        b = FakeBridge(drop_share=0.5)
        _, out = run(lights.trigger_effect, b, GROUP, 'bits', RecordingSleep())
        self.assertEqual(shown(b.lights), shown(default_lights()), out)
        self.assertIn("resent", out)

    def test_lying_read_back_is_fixed_by_final_resend(self):
        # Every 2nd write is lost but still reported as done: the read-back can't see it
        b = FakeBridge(drop_share=0.5, report_sent=True)
        _, out = run(lights.trigger_effect, b, GROUP, 'raid', RecordingSleep())
        self.assertEqual(shown(b.lights), shown(default_lights()))
        self.assertIn("[Lights] Restored 3 lights after: raid\n", out)

    def test_off_light_gets_no_writes(self):
        b = FakeBridge()
        run(lights.trigger_effect, b, GROUP, 'follow', RecordingSleep())
        self.assertNotIn('4', [light_id for light_id, _ in b.light_sent])
        self.assertFalse(b.lights['4']['state']['on'])

    def test_only_group_members_are_restored(self):
        b = FakeBridge(members=['1', '3'])
        run(lights.trigger_effect, b, GROUP, 'follow', RecordingSleep())
        self.assertEqual({light_id for light_id, _ in b.light_sent}, {'1', '3'})
        self.assertEqual(shown(b.lights), shown(default_lights()))

    def test_restore_payload_is_the_colour_mode_only(self):
        b = FakeBridge()
        run(lights.trigger_effect, b, GROUP, 'follow', RecordingSleep())
        t = lights.RESTORE_TRANSITION
        self.assertEqual(b.light_sent[:3], [
            ('1', {'bri': 40, 'ct': 447, 'transitiontime': t}),
            ('2', {'bri': 90, 'xy': [0.6, 0.3], 'transitiontime': t}),
            ('3', {'bri': 150, 'hue': 46000, 'sat': 180, 'transitiontime': t}),
        ])

    def test_no_drops_sends_each_light_twice(self):
        b = FakeBridge()
        _, out = run(lights.trigger_effect, b, GROUP, 'follow', RecordingSleep())
        self.assertEqual(len(b.light_sent), 6)  # restore + final resend
        self.assertIn("[Lights] Restored 3 lights after: follow\n", out)

    def test_stuck_light_has_bounded_writes(self):
        b = FakeBridge(stuck={'2'})
        _, out = run(lights.trigger_effect, b, GROUP, 'follow', RecordingSleep())
        writes = [light_id for light_id, _ in b.light_sent if light_id == '2']
        self.assertEqual(len(writes), lights.RESTORE_TRIES + 2)
        self.assertIn(f"Restored 2/3 lights after: follow, {lights.RESTORE_TRIES} resent; "
                      f"not confirmed: 2", out)

    def test_read_back_tolerance(self):
        wanted = {'bri': 90, 'xy': [0.6, 0.3], 'ct': 300}
        self.assertTrue(lights._matches({'bri': 91, 'xy': [0.6041, 0.2998], 'ct': 301}, wanted))
        self.assertFalse(lights._matches({'bri': 120, 'xy': [0.6, 0.3], 'ct': 300}, wanted))
        self.assertFalse(lights._matches({'bri': 90, 'xy': [0.4, 0.3], 'ct': 300}, wanted))
        self.assertFalse(lights._matches({'bri': 90, 'ct': 300}, wanted))

    def test_odd_light_states_are_skipped(self):
        self.assertIsNone(lights._restore_state({'on': True, 'reachable': False, 'bri': 5}))
        self.assertIsNone(lights._restore_state({'on': True, 'reachable': True}))  # on/off plug
        self.assertEqual(lights._restore_state({'on': True, 'bri': 5}), {'bri': 5})  # dimmable only
        self.assertEqual(lights._restore_state({'on': True, 'bri': 5, 'colormode': 'xy'}), {'bri': 5})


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

    def test_worker_passes_flash_mode(self):
        b, q = FakeBridge(), queue.Queue()
        with redirect_stdout(io.StringIO()):
            threading.Thread(target=lights.alert_worker, args=(q, b, GROUP, RecordingSleep()),
                             kwargs={'flash_mode': 'signaling'}, daemon=True).start()
            q.put('raid')
            deadline = time.monotonic() + 5
            while q.unfinished_tasks and time.monotonic() < deadline:
                time.sleep(0.01)
        self.assertEqual(len(b.signaled), 3)

    def test_passes_configured_flash_through(self):
        b, q, sleep = FakeBridge(), queue.Queue(), RecordingSleep()
        flash = {'effects': lights.make_effects({'raid': 4321}), 'pulse_count': 1, 'cooldown': 9}
        with redirect_stdout(io.StringIO()):
            threading.Thread(target=lights.alert_worker, args=(q, b, GROUP, sleep), kwargs=flash,
                             daemon=True).start()
            q.put('raid')
            deadline = time.monotonic() + 5
            while q.unfinished_tasks and time.monotonic() < deadline:
                time.sleep(0.01)
        self.assertEqual(q.unfinished_tasks, 0)
        self.assertEqual(b.sent[0], (GROUP, dict(lights.EFFECTS['raid'], hue=4321)))
        self.assertEqual(b.sent.count((GROUP, {'alert': 'select'})), 1)
        self.assertEqual(sleep.calls[-1], 9)

    def test_flood_waiting_in_queue_flashes_once_per_type(self):
        b, q = FakeBridge(), lights.AlertQueue()
        with redirect_stdout(io.StringIO()):
            for event_type in ['subscription'] * 20 + ['bits'] * 5:
                q.put(event_type)
            threading.Thread(target=lights.alert_worker, args=(q, b, GROUP, RecordingSleep()),
                             daemon=True).start()
            deadline = time.monotonic() + 5
            while q.unfinished_tasks and time.monotonic() < deadline:
                time.sleep(0.01)
        self.assertEqual(q.unfinished_tasks, 0)
        colours = [state for _, state in b.sent if state.get('sat') == 255]
        self.assertEqual(colours, [lights.EFFECTS['subscription'], lights.EFFECTS['bits']])


class FakeClock:
    def __init__(self):
        self.now = 100.0

    def __call__(self):
        return self.now


class AlertQueueTest(unittest.TestCase):
    def setUp(self):
        self.clock = FakeClock()
        self.q = lights.AlertQueue(max_waiting=3, merge_window=10, clock=self.clock)

    def put(self, *alerts):
        out = io.StringIO()
        with redirect_stdout(out):
            results = [self.q.put(a) for a in alerts]
        return results, out.getvalue()

    def take_all(self):
        items = []
        while not self.q.empty():
            items.append(self.q.get_nowait())
            self.q.task_done()
        return items

    def test_waiting_repeats_merge_and_keep_order(self):
        results, out = self.put('follow', 'raid', 'follow', 'follow')
        self.assertEqual(results, [True, True, False, False])
        self.assertIn("Merged follow into the waiting alert (3 merged).", out)
        self.assertEqual(self.take_all(), ['follow', 'raid'])

    def test_first_put_prints_nothing(self):
        self.assertEqual(self.put('startup'), ([True], ''))

    def test_gift_bomb_burst_flashes_once(self):
        # The idle worker takes the first gift at once; the rest of the burst arrives during its flash
        self.put('subscription')
        self.assertEqual(self.q.get(), 'subscription')
        self.clock.now += 2
        results, out = self.put(*['subscription'] * 30)
        self.assertEqual(results, [False] * 30)
        self.assertIn("into the flash already running", out)
        self.assertTrue(self.q.empty())
        self.q.task_done()
        self.assertEqual(self.q.unfinished_tasks, 0)

    def test_running_merge_only_within_window_and_same_type(self):
        self.put('subscription')
        self.q.get()
        self.clock.now += 10
        self.assertEqual(self.put('subscription', 'bits')[0], [True, True])
        self.q.task_done()
        self.assertEqual(self.take_all(), ['subscription', 'bits'])

    def test_after_flash_ends_same_type_flashes_again(self):
        self.put('raid')
        self.q.get()
        self.q.task_done()
        self.assertEqual(self.put('raid')[0], [True])

    def test_cap_drops_without_blocking(self):
        results, out = self.put('follow', 'raid', 'bits', 'donation', 'follow')
        self.assertEqual(results, [True, True, True, False, False])
        self.assertIn("Queue full (3 waiting). Dropped alert: donation", out)
        self.assertEqual(self.q.unfinished_tasks, 3)
        self.assertEqual(self.take_all(), ['follow', 'raid', 'bits'])

    def test_get_nowait_empty_raises(self):
        with self.assertRaises(queue.Empty):
            self.q.get_nowait()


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
