import io
import json
import os
import inspect
import sys
import tempfile
import types
import unittest
from contextlib import redirect_stdout
from unittest import mock

import app
import lights
from tests.fakes import FakeBridge, FakeSocket
from tests.test_handlers import drain


class SocketHandlersTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, 'followers.json')
        self.q = lights.AlertQueue()
        self.sio = FakeSocket()
        app.register_socket_handlers(self.sio, self.q, app.make_event_handlers(set(), self.path))

    def tearDown(self):
        self.tmp.cleanup()

    def call(self, name, *args):
        out = io.StringIO()
        with redirect_stdout(out):
            self.sio.callbacks[name](*args)
        return out.getvalue()

    def test_registers_all_callbacks(self):
        self.assertEqual(set(self.sio.callbacks), {'connect', 'connect_error', 'disconnect', 'event'})

    def test_connect_prints_egg_marker_and_flashes_once(self):
        first = self.call('connect')
        second = self.call('connect')
        # The Pelican egg waits for this exact text to mark the server as started
        self.assertEqual(first, "[Socket] Connected to Streamlabs.\n")
        self.assertEqual(second, first)
        self.assertEqual(drain(self.q), ['startup'])

    def test_events_route_to_alerts(self):
        for event_type, alert in (('subscription', 'subscription'), ('resub', 'subscription'),
                                  ('bits', 'bits'), ('raid', 'raid'), ('donation', 'donation')):
            self.call('event', {'type': event_type, 'message': [{'name': 'kat'}]})
            self.assertEqual(drain(self.q), [alert], event_type)

    def test_follow_uses_injected_followers_file(self):
        self.call('event', {'type': 'follow', 'message': [{'name': 'kat'}]})
        self.call('event', {'type': 'follow', 'message': [{'name': 'kat'}]})
        self.assertEqual(drain(self.q), ['follow'])
        with open(self.path) as f:
            self.assertEqual(json.load(f), ['kat'])

    def test_malformed_and_unknown_events_ignored(self):
        self.assertIn("Ignoring malformed event", self.call('event', ['x']))
        self.assertIn("Unhandled event type: 'host'", self.call('event', {'type': 'host'}))
        self.assertEqual(drain(self.q), [])

    def test_disconnect_and_connect_error_print(self):
        self.assertIn("Disconnected", self.call('disconnect'))
        self.assertIn("Could not connect to Streamlabs (boom)", self.call('connect_error', 'boom'))


class StubSocketClient(FakeSocket):
    """socketio.Client with the real constructor/connect/wait signatures, so a wrong kwarg raises TypeError."""
    instances = []

    def __init__(self, reconnection=True, reconnection_attempts=0, reconnection_delay=1,
                 reconnection_delay_max=5, randomization_factor=0.5, logger=False, serializer='default',
                 json=None, handle_sigint=True, **kwargs):
        super().__init__()
        self.client_kwargs = dict(reconnection=reconnection, reconnection_attempts=reconnection_attempts,
                                  reconnection_delay=reconnection_delay)
        self.connected_to = None
        self.waited = False
        StubSocketClient.instances.append(self)

    def connect(self, url, headers=None, auth=None, transports=None, namespaces=None,
                socketio_path='socket.io', wait=True, wait_timeout=1, retry=False):
        self.connected_to = (url, transports, retry)
        self.callbacks['connect']()

    def wait(self):
        self.waited = True


class MainTest(unittest.TestCase):
    """Runs app.main() with a stub socketio module, a fake bridge and dummy settings (no real config, bridge or socket)."""
    ENV = {'STREAMLABS_TOKEN': 'dummy-token', 'BRIDGE_IP': '192.0.2.1', 'GROUP_ID': '1'}

    def run_main(self):
        StubSocketClient.instances = []
        bridge = FakeBridge()
        worker_calls = []
        real_signature = inspect.signature(lights.alert_worker)

        def fake_worker(*args, **kwargs):
            real_signature.bind(*args, **kwargs)  # raises TypeError if main() passes the wrong arguments
            worker_calls.append((args, kwargs))

        stub = types.ModuleType('socketio')
        stub.Client = StubSocketClient
        with mock.patch.dict(sys.modules, {'socketio': stub}),                 mock.patch.dict(os.environ, self.ENV),                 mock.patch.object(app.settings, 'config', None),                 mock.patch.object(app.handlers, 'init_followers', lambda: set()),                 mock.patch.object(lights, 'pair_bridge', lambda ip: bridge),                 mock.patch.object(lights, 'alert_worker', fake_worker),                 redirect_stdout(io.StringIO()) as out:
            app.main()
        return bridge, worker_calls, out.getvalue()

    def test_main_starts_worker_and_connects(self):
        bridge, worker_calls, out = self.run_main()
        self.assertEqual(len(worker_calls), 1)
        args, kwargs = worker_calls[0]
        self.assertIs(args[1], bridge)
        self.assertEqual(args[2], 1)
        self.assertEqual(set(kwargs), {'effects', 'pulse_count', 'cooldown', 'flash_mode'})
        self.assertEqual(kwargs['flash_mode'], 'pulse')
        client, = StubSocketClient.instances
        self.assertEqual(client.connected_to,
                         ('https://sockets.streamlabs.com?token=dummy-token', ['websocket'], True))
        self.assertTrue(client.waited)
        self.assertEqual(set(client.callbacks), {'connect', 'connect_error', 'disconnect', 'event'})
        self.assertIn("Connected to Streamlabs", out)
        self.assertEqual(drain(worker_calls[0][0][0]), ['startup'])


if __name__ == '__main__':
    unittest.main()
