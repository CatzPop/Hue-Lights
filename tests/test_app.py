import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout

import app
import lights
from tests.fakes import FakeSocket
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


if __name__ == '__main__':
    unittest.main()
