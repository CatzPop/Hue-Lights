import io
import json
import os
import queue
import tempfile
import unittest
from contextlib import redirect_stdout

import handlers

ODD_PAYLOADS = [None, 'x', [], {}, {'message': None}, {'message': []}, {'message': 'x'},
                {'message': [None]}, {'message': [[]]}, {'message': {'0': {}}}, {'message': [{}]}]


def drain(q):
    items = []
    while not q.empty():
        items.append(q.get_nowait())
    return items


class FollowersFileTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, 'followers.json')

    def tearDown(self):
        self.tmp.cleanup()

    def load(self):
        out = io.StringIO()
        with redirect_stdout(out):
            result = handlers.init_followers(self.path)
        return result, out.getvalue()

    def test_missing_file_is_empty(self):
        self.assertEqual(self.load(), (set(), "[Handlers] Loaded 0 known followers.\n"))

    def test_reads_existing_list(self):
        with open(self.path, 'w') as f:
            json.dump(["b", "a"], f)
        self.assertEqual(self.load(), ({"a", "b"}, "[Handlers] Loaded 2 known followers.\n"))

    def test_bad_files_start_fresh(self):
        for content, message in (('{"a": 1}', "unexpected format"), ('not json', "Could not parse")):
            with open(self.path, 'w') as f:
                f.write(content)
            followers, out = self.load()
            self.assertEqual(followers, set())
            self.assertIn(message, out)

    def test_save_writes_sorted_list_and_no_temp_file(self):
        handlers.save_followers({"b", "a"}, self.path)
        with open(self.path) as f:
            self.assertEqual(json.load(f), ["a", "b"])
        self.assertEqual(os.listdir(self.tmp.name), ['followers.json'])


class HandleFollowTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, 'followers.json')
        self.q = queue.Queue()
        self.seen = set()

    def tearDown(self):
        self.tmp.cleanup()

    def follow(self, data):
        out = io.StringIO()
        with redirect_stdout(out):
            handlers.handle_follow(data, self.q, self.seen, self.path)
        return out.getvalue()

    def test_first_follow_alerts_and_saves(self):
        out = self.follow({'message': [{'name': 'kat'}]})
        self.assertEqual(drain(self.q), ['follow'])
        self.assertIn("[Handlers] New follower: kat", out)
        with open(self.path) as f:
            self.assertEqual(json.load(f), ['kat'])

    def test_repeat_follow_skipped(self):
        self.follow({'message': [{'name': 'kat'}]})
        drain(self.q)
        out = self.follow({'message': [{'name': 'kat'}]})
        self.assertEqual(drain(self.q), [])
        self.assertIn("skipped (already seen)", out)

    def test_odd_payloads_ignored(self):
        for data in ODD_PAYLOADS + [{'message': [{'name': ''}]}]:
            out = self.follow(data)
            self.assertIn("couldn't parse username", out, data)
        self.assertEqual(drain(self.q), [])
        self.assertFalse(os.path.exists(self.path))


class OtherHandlersTest(unittest.TestCase):
    CASES = [
        (handlers.handle_sub, 'subscription', {'name': 'kat'}, "New subscription from: kat"),
        (handlers.handle_bits, 'bits', {'name': 'kat', 'amount': 100}, "Bits received from kat: 100"),
        (handlers.handle_raid, 'raid', {'name': 'kat', 'raiders': 5}, "Raid from kat with 5 raiders!"),
        (handlers.handle_donation, 'donation', {'name': 'kat', 'amount': 3, 'currency': 'USD'},
         "Donation from kat: 3 USD"),
    ]

    def test_good_payloads(self):
        for handler, alert, message, text in self.CASES:
            q, out = queue.Queue(), io.StringIO()
            with redirect_stdout(out):
                handler({'message': [message]}, q)
            self.assertEqual(drain(q), [alert])
            self.assertIn(text, out.getvalue())

    def test_odd_payloads_still_alert(self):
        for handler, alert, _, _ in self.CASES:
            for data in ODD_PAYLOADS:
                q = queue.Queue()
                with redirect_stdout(io.StringIO()):
                    handler(data, q)
                self.assertEqual(drain(q), [alert], (handler.__name__, data))


if __name__ == '__main__':
    unittest.main()
