import io
import json
import os
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from contextlib import redirect_stdout

import requests

import hue
import lights

IP = "192.0.2.1"
GROUP = 1


class FakeClock:
    """A clock that only moves when sleep() is called (or by tick())."""

    def __init__(self):
        self.now = 100.0
        self.sleeps = []

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.now += seconds


class FakeResponse:
    def __init__(self, body):
        self.body = body

    def json(self):
        if isinstance(self.body, str):
            return json.loads(self.body)
        return self.body


class FakeSession:
    """Stands in for requests.Session: records calls and replies from a list (or a default)."""

    def __init__(self, replies=None, default=None, clock=None):
        self.replies = list(replies or [])
        self.default = default if default is not None else [{'success': {}}]
        self.calls = []
        self.clock = clock

    def request(self, method, url, data=None, timeout=None, headers=None, verify=True):
        self.calls.append({'method': method, 'url': url, 'data': None if data is None else json.loads(data),
                           'timeout': timeout, 'headers': headers, 'verify': verify, 'at': self.clock() if self.clock else None})
        reply = self.replies.pop(0) if self.replies else self.default
        if isinstance(reply, Exception):
            raise reply
        return FakeResponse(reply)


def make_bridge(session, clock=None, key_path='unused'):
    clock = clock or FakeClock()
    b = hue.Bridge(IP, key_path, session=session, pacer=hue.Pacer(clock=clock, sleep=clock.sleep))
    b.username = 'key'
    return b


class KeyFileTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, '.python_hue')

    def tearDown(self):
        self.tmp.cleanup()

    def test_reads_phue_format(self):
        with open(self.path, 'w') as f:
            f.write(json.dumps({IP: {'username': 'abc'}}))  # exactly what phue wrote
        self.assertEqual(hue.load_username(self.path, IP), 'abc')

    def test_missing_corrupt_or_other_ip_is_none(self):
        self.assertIsNone(hue.load_username(self.path, IP))
        for content in ('not json', '[]', json.dumps({'192.0.2.9': {'username': 'x'}}), json.dumps({IP: 'x'})):
            with open(self.path, 'w') as f:
                f.write(content)
            self.assertIsNone(hue.load_username(self.path, IP), content)

    def test_save_writes_phue_format(self):
        hue.save_username(self.path, IP, 'new')
        with open(self.path) as f:
            self.assertEqual(json.load(f), {IP: {'username': 'new'}})
        self.assertFalse(os.path.exists(self.path + '.tmp'))

    def test_connect_reuses_saved_key_without_registering(self):
        hue.save_username(self.path, IP, 'saved')
        session = FakeSession()
        b = hue.Bridge(IP, self.path, session=session)
        b.connect()
        self.assertEqual((b.username, session.calls), ('saved', []))

    def test_connect_registers_and_saves_when_no_key(self):
        session = FakeSession([[{'success': {'username': 'fresh'}}]])
        b = hue.Bridge(IP, self.path, session=session, pacer=hue.Pacer(clock=FakeClock()))
        b.connect()
        self.assertEqual(b.username, 'fresh')
        self.assertEqual(session.calls[0]['method'], 'POST')
        self.assertEqual(session.calls[0]['url'], f'http://{IP}/api')
        self.assertEqual(session.calls[0]['data'], {'devicetype': 'python_hue'})
        self.assertEqual(hue.load_username(self.path, IP), 'fresh')

    def test_button_not_pressed(self):
        session = FakeSession([[{'error': {'type': 101, 'description': 'link button not pressed'}}]])
        b = hue.Bridge(IP, self.path, session=session, pacer=hue.Pacer(clock=FakeClock()))
        with self.assertRaises(hue.RegistrationError):
            b.connect()
        self.assertFalse(os.path.exists(self.path))

    def test_other_registration_errors(self):
        for reply in ([{'error': {'type': 7, 'description': 'nope'}}], {'weird': 1}, [], ['x']):
            b = hue.Bridge(IP, self.path, session=FakeSession([reply]), pacer=hue.Pacer(clock=FakeClock()))
            with self.assertRaises(hue.HueError) as ctx:
                b.register_app()
            self.assertNotIsInstance(ctx.exception, hue.RegistrationError, reply)


class RequestTest(unittest.TestCase):
    def test_urls_bodies_and_timeouts(self):
        session = FakeSession(default={})
        b = make_bridge(session)
        b.get_group()
        b.get_group(3)
        b.set_group(3, {'alert': 'select'})
        b.set_light(7, {'on': True})
        b.get_lights()
        self.assertEqual([(c['method'], c['url'], c['data']) for c in session.calls], [
            ('GET', f'http://{IP}/api/key/groups', None),
            ('GET', f'http://{IP}/api/key/groups/3', None),
            ('PUT', f'http://{IP}/api/key/groups/3/action', {'alert': 'select'}),
            ('PUT', f'http://{IP}/api/key/lights/7/state', {'on': True}),
            ('GET', f'http://{IP}/api/key/lights', None),
        ])
        self.assertTrue(all(c['timeout'] == hue.TIMEOUT for c in session.calls))

    def test_bridge_errors_are_returned(self):
        error = [{'error': {'type': 7, 'description': 'parameter, hue, not available'}}]
        b = make_bridge(FakeSession([error]))
        self.assertEqual(b.set_group(GROUP, {'hue': 1}), [error])

    def test_unauthorized_read_is_returned(self):
        error = [{'error': {'type': 1, 'description': 'unauthorized user'}}]
        b = make_bridge(FakeSession([error]))
        self.assertTrue(lights._is_unauthorized(b.get_group()))

    def test_network_and_non_json_become_hue_error(self):
        for reply in (requests.ConnectionError('refused'), requests.Timeout('slow'), '<html>'):
            b = make_bridge(FakeSession([reply]))
            with self.assertRaises(hue.HueError):
                b.set_group(GROUP, {'on': True})

    def test_reads_retry_once_writes_never(self):
        session = FakeSession([requests.ConnectionError('stale'), {'1': {}}])
        b = make_bridge(session)
        self.assertEqual(b.get_group(), {'1': {}})
        self.assertEqual(len(session.calls), 2)

        session = FakeSession([requests.ConnectionError('stale'), requests.ConnectionError('down')])
        with self.assertRaises(hue.HueError):
            make_bridge(session).get_group()
        self.assertEqual(len(session.calls), 2)

        session = FakeSession([requests.ConnectionError('stale')])
        with self.assertRaises(hue.HueError):
            make_bridge(session).set_group(GROUP, {'alert': 'select'})
        self.assertEqual(len(session.calls), 1)


V2_LIGHTS = {'errors': [], 'data': [
    {'id': 'aaa', 'id_v1': '/lights/9', 'signaling': {'signal_values': ['no_signal', 'on_off', 'on_off_color']}},
    {'id': 'bbb', 'id_v1': '/lights/10', 'signaling': {'signal_values': ['no_signal', 'on_off']}},
    {'id': 'ccc', 'id_v1': '/lights/11'},
    {'id': 'ddd', 'signaling': {'signal_values': ['on_off_color']}},
]}


class V2Test(unittest.TestCase):
    def bridge(self, *replies):
        self.session = FakeSession(list(replies))
        b = hue.Bridge(IP, os.devnull, session=self.session, pacer=hue.Pacer(clock=FakeClock(), sleep=lambda s: None))
        b.username = 'secretkey'
        return b

    def test_get_signal_lights_maps_v1_to_v2_ids(self):
        b = self.bridge(V2_LIGHTS)
        self.assertEqual(b.get_signal_lights(), {'9': 'aaa'})
        call = self.session.calls[0]
        self.assertEqual((call['method'], call['url']), ('GET', f'https://{IP}/clip/v2/resource/light'))
        self.assertEqual((call['headers'], call['verify'], call['timeout']),
                         ({'hue-application-key': 'secretkey'}, False, hue.TIMEOUT))

    def test_signal_light_body(self):
        b = self.bridge({'errors': [], 'data': [{'rid': 'aaa'}]})
        b.signal_light('aaa', 1500, (0.7, 0.3))
        call = self.session.calls[0]
        self.assertEqual((call['method'], call['url']), ('PUT', f'https://{IP}/clip/v2/resource/light/aaa'))
        self.assertEqual(call['data'], {'signaling': {'signal': 'on_off_color', 'duration': 1500,
                                                      'colors': [{'xy': {'x': 0.7, 'y': 0.3}}]}})

    def test_v2_errors_raise_without_the_key(self):
        for reply in ({'errors': [{'description': 'bad secretkey'}]}, requests.ConnectionError('https://x/secretkey')):
            b = self.bridge(reply)
            with self.assertRaises(hue.HueError) as cm:
                b.signal_light('aaa', 1500, (0.7, 0.3))
            self.assertNotIn('secretkey', str(cm.exception))

    def test_get_retries_once_signal_write_does_not(self):
        b = self.bridge(requests.ConnectionError('x'), V2_LIGHTS)
        self.assertEqual(b.get_signal_lights(), {'9': 'aaa'})
        b = self.bridge(requests.ConnectionError('x'), {'errors': [], 'data': []})
        with self.assertRaises(hue.HueError):
            b.signal_light('aaa', 1500, (0.7, 0.3))
        self.assertEqual(len(self.session.calls), 1)


class PacerTest(unittest.TestCase):
    def test_gaps(self):
        clock = FakeClock()
        session = FakeSession(clock=clock)
        b = make_bridge(session, clock)
        b.set_group(GROUP, {'on': True})   # first write: no wait
        b.set_light(1, {'on': True})       # any write after a group write: 1.0
        b.set_light(2, {'on': True})       # light after a light write: 0.1
        b.set_group(GROUP, {'on': True})   # 0.1 after the last write (1.0 since the group already passed)
        clock.now += 5
        b.set_group(GROUP, {'on': True})   # enough time already passed: no wait
        b.get_group()                      # reads are not paced
        times = [c['at'] for c in session.calls]
        self.assertEqual([round(t - times[0], 3) for t in times], [0, 1.0, 1.1, 1.2, 6.2, 6.2])

    def test_failed_write_still_counts(self):
        clock = FakeClock()
        session = FakeSession([requests.Timeout('slow')], clock=clock)
        b = make_bridge(session, clock)
        with self.assertRaises(hue.HueError):
            b.set_group(GROUP, {'on': True})
        b.set_group(GROUP, {'on': True})
        self.assertEqual(clock.sleeps, [1.0])

    def test_flash_timing_with_real_client(self):
        # The pacer is a floor under trigger_effect's own sleeps: any write within 1s of a
        # group command waits until 1s has passed.
        clock = FakeClock()
        ok = [{'success': {}}]
        light = {'1': {'state': {'on': True, 'bri': 40, 'ct': 447, 'colormode': 'ct'}}}
        session = FakeSession([{'state': {'any_on': True}, 'lights': ['1']}, light] + [ok] * 4 + [light],
                              clock=clock)
        b = make_bridge(session, clock)
        with redirect_stdout(io.StringIO()) as out:
            lights.trigger_effect(b, GROUP, 'follow', clock.sleep)
        writes = [c['at'] for c in session.calls if c['method'] == 'PUT']
        gaps = [round(b2 - a, 3) for a, b2 in zip(writes, writes[1:])]
        # flash, alert none, restore light 1, read back (matches), final resend
        self.assertEqual(gaps, [1.0, 1.5, 1.0, lights.RESTORE_SETTLE])
        self.assertIn("[Lights] Restored 1 lights after: follow\n", out.getvalue())


class KeyNotInErrorsTest(unittest.TestCase):
    def test_errors_hide_the_key(self):
        url = f'http://{IP}/api/key/groups/1/action'
        for reply in (requests.ConnectionError(f"Max retries exceeded with url: {url}"), '<html>'):
            with self.assertRaises(hue.HueError) as ctx:
                make_bridge(FakeSession([reply])).set_group(GROUP, {'on': True})
            self.assertNotIn('/key/', str(ctx.exception))
            self.assertIn('<key>', str(ctx.exception))
            self.assertIsNone(ctx.exception.__cause__)


class LoopbackTest(unittest.TestCase):
    """Real requests.Session against a local HTTP server (offline, 127.0.0.1 only)."""

    def setUp(self):
        self.release = threading.Event()
        release = self.release

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                if self.path.endswith('/hang'):
                    release.wait(5)  # never answers within the client's timeout
                    return
                body = json.dumps({'1': {'name': 'Office', 'type': 'Room'}}).encode()
                self.send_response(200)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        host, port = self.server.server_address
        self.bridge = hue.Bridge(f'{host}:{port}', 'unused', timeout=(1, 0.3))
        self.bridge.username = 'key'

    def tearDown(self):
        self.release.set()
        self.server.shutdown()
        self.server.server_close()
        self.bridge.session.close()

    def test_round_trip(self):
        self.assertEqual(self.bridge.get_group(), {'1': {'name': 'Office', 'type': 'Room'}})

    def test_hung_bridge_times_out(self):
        with self.assertRaises(hue.HueError):
            self.bridge.get_group('hang')


if __name__ == '__main__':
    unittest.main()
