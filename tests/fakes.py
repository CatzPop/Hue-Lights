"""Test doubles: a fake Hue bridge (hue.Bridge surface), a fake socket client and a sleep recorder."""
import random


class FakeBridge:
    """Stands in for hue.Bridge. Group commands always "succeed", like the real bridge,
    but a chosen share of them can be silently dropped (never reach the lights).

    drop_share: 0.0-1.0. With seed=None the drops are evenly spread and exact
    (e.g. 0.25 drops every 4th command); with a seed they are random but repeatable.
    """

    def __init__(self, groups=None, any_on=True, drop_share=0.0, seed=None,
                 unauthorized=False, error=None, fail_on=()):
        self.groups = groups if groups is not None else {'1': {'name': 'Office', 'type': 'Room'}}
        self.any_on = any_on
        self.drop_share = drop_share
        self._rng = random.Random(seed) if seed is not None else None
        self.unauthorized = unauthorized
        self.error = error            # bridge error description returned for every write
        self.fail_on = set(fail_on)   # indices of set_group calls that raise (network error)
        self.sent = []                # every (group_id, state) asked for
        self.applied = []             # the ones that reached the lights
        self.dropped = []             # the ones silently lost
        self.state = {}               # last applied value per key
        self.reads = 0
        self.registered = False

    def _drop_next(self):
        if self._rng is not None:
            return self._rng.random() < self.drop_share
        n = len(self.sent)  # already includes this command
        return int(n * self.drop_share) > int((n - 1) * self.drop_share)

    def get_group(self, group_id=None):
        self.reads += 1
        if self.unauthorized:
            return [{'error': {'type': 1, 'description': 'unauthorized user'}}]
        if group_id is None:
            return self.groups
        return {'name': 'Office', 'state': {'any_on': self.any_on, 'all_on': self.any_on},
                'action': dict(self.state)}

    def set_group(self, group_id, state):
        index = len(self.sent)
        self.sent.append((group_id, dict(state)))
        if index in self.fail_on:
            raise OSError("bridge unreachable")
        if self.error:
            return [[{'error': {'type': 7, 'description': self.error}}]]
        if self._drop_next():
            self.dropped.append((group_id, dict(state)))
        else:
            self.applied.append((group_id, dict(state)))
            self.state.update(state)
        return [[{'success': {f'/groups/{group_id}/action/{k}': v}} for k, v in state.items()]]

    def register_app(self):
        self.registered = True
        self.unauthorized = False


class FakeSocket:
    """Collects callbacks registered with @sio.on(name)."""

    def __init__(self):
        self.callbacks = {}

    def on(self, name):
        def decorator(fn):
            self.callbacks[name] = fn
            return fn
        return decorator


class RecordingSleep:
    """Drop-in for time.sleep that records durations instead of waiting."""

    def __init__(self):
        self.calls = []

    def __call__(self, seconds):
        self.calls.append(seconds)
