"""Test doubles: a fake Hue bridge (hue.Bridge surface), a fake socket client and a sleep recorder."""
import copy
import random


def default_lights():
    """A dim warm-white bulb, a dim coloured bulb (xy), a hue/sat bulb and an off bulb."""
    return {
        '1': {'state': {'on': True, 'bri': 40, 'ct': 447, 'colormode': 'ct', 'reachable': True}},
        '2': {'state': {'on': True, 'bri': 90, 'xy': [0.6, 0.3], 'ct': 153, 'hue': 1000, 'sat': 200,
                        'colormode': 'xy', 'reachable': True}},
        '3': {'state': {'on': True, 'bri': 150, 'hue': 46000, 'sat': 180, 'xy': [0.2, 0.1],
                        'colormode': 'hs', 'reachable': True}},
        '4': {'state': {'on': False, 'bri': 254, 'ct': 300, 'colormode': 'ct', 'reachable': True}},
    }


def shown(lights):
    """What each bulb visibly shows: on, bri, colour mode and that mode's values only
    (a ct bulb keeps stale hue/sat values the bridge doesn't use)."""
    keys = {'xy': ('xy',), 'ct': ('ct',), 'hs': ('hue', 'sat')}
    result = {}
    for light_id, light in lights.items():
        s = light['state']
        mode = s.get('colormode')
        result[light_id] = {k: s.get(k) for k in ('on', 'bri', 'colormode') + keys.get(mode, ())}
    return result


_IGNORED = ('alert', 'transitiontime', 'effect')
_MODE = {'xy': 'xy', 'ct': 'ct', 'hue': 'hs', 'sat': 'hs'}


class FakeBridge:
    """Stands in for hue.Bridge. Writes always "succeed", like the real bridge, but a chosen share
    of them (group and light writes counted together) can be silently dropped: they never reach
    the bulbs. `lights` is what the bulbs really show; `reported` is what a read returns. With
    report_sent=True a dropped write still shows up in reads (the bridge reporting what it sent).

    drop_share: 0.0-1.0. With seed=None the drops are evenly spread and exact
    (e.g. 0.25 drops every 4th write); with a seed they are random but repeatable.
    stuck: light IDs that take group commands but never a light write.
    """

    def __init__(self, groups=None, any_on=True, drop_share=0.0, seed=None,
                 unauthorized=False, error=None, fail_on=(), lights=None, members=None,
                 report_sent=False, stuck=(), lights_error=False,
                 signal_lights=None, signal_error=False):
        self.groups = groups if groups is not None else {'1': {'name': 'Office', 'type': 'Room'}}
        self.drop_share = drop_share
        self._rng = random.Random(seed) if seed is not None else None
        self.unauthorized = unauthorized
        self.error = error            # bridge error description returned for every write
        self.fail_on = set(fail_on)   # indices of set_group calls that raise (network error)
        self.lights = lights if lights is not None else default_lights()
        if not any_on:
            for light in self.lights.values():
                light['state']['on'] = False
        self.members = list(members) if members is not None else list(self.lights)
        self.reported = copy.deepcopy(self.lights)
        self.report_sent = report_sent
        self.stuck = set(stuck)
        self.lights_error = lights_error  # get_lights returns a bridge error list
        # v2 signaling: {v1 light ID: v2 ID} of lights that support it (default: every light); signal_error
        # makes the v2 calls raise
        self.signal_lights = signal_lights if signal_lights is not None else {i: f'v2-{i}' for i in self.lights}
        self.signal_error = signal_error
        self.signaled = []            # every (v2 ID, duration ms, xy) asked for
        self.sent = []                # every (group_id, state) asked for
        self.light_sent = []          # every (light_id, state) asked for
        self.applied = []             # group commands that reached the lights
        self.dropped = []             # writes silently lost (group or light)
        self.state = {}               # last applied group value per key
        self.reads = 0
        self.writes = 0
        self.registered = False

    def _drop_next(self):
        self.writes += 1
        if self._rng is not None:
            return self._rng.random() < self.drop_share
        n = self.writes
        return int(n * self.drop_share) > int((n - 1) * self.drop_share)

    @staticmethod
    def _apply(light_state, state):
        for key, value in state.items():
            if key not in _IGNORED:
                light_state[key] = list(value) if isinstance(value, list) else value
                if key in _MODE:
                    light_state['colormode'] = _MODE[key]

    def _apply_to(self, light_id, state, dropped):
        if not dropped:
            self._apply(self.lights[light_id]['state'], state)
        if not dropped or self.report_sent:
            self._apply(self.reported[light_id]['state'], state)

    def get_group(self, group_id=None):
        self.reads += 1
        if self.unauthorized:
            return [{'error': {'type': 1, 'description': 'unauthorized user'}}]
        if group_id is None:
            return self.groups
        on = [self.lights[i]['state']['on'] for i in self.members]
        return {'name': 'Office', 'lights': list(self.members),
                'state': {'any_on': any(on), 'all_on': bool(on) and all(on)},
                'action': dict(self.state)}

    def get_lights(self):
        self.reads += 1
        if self.unauthorized or self.lights_error:
            return [{'error': {'type': 1, 'description': 'unauthorized user'}}]
        return copy.deepcopy(self.reported)

    def set_group(self, group_id, state):
        index = len(self.sent)
        self.sent.append((group_id, dict(state)))
        if index in self.fail_on:
            raise OSError("bridge unreachable")
        if self.error:
            return [[{'error': {'type': 7, 'description': self.error}}]]
        dropped = self._drop_next()
        if dropped:
            self.dropped.append((group_id, dict(state)))
        else:
            self.applied.append((group_id, dict(state)))
            self.state.update(state)
        for light_id in self.members:
            if self.lights[light_id]['state']['on']:  # off bulbs ignore group colour commands
                self._apply_to(light_id, state, dropped)
        return [[{'success': {f'/groups/{group_id}/action/{k}': v}} for k, v in state.items()]]

    def set_light(self, light_id, state):
        self.light_sent.append((light_id, dict(state)))
        if self.error:
            return [{'error': {'type': 7, 'description': self.error}}]
        if not self.lights[light_id]['state']['on']:
            return [{'error': {'type': 201, 'description': 'parameter, bri, is not modifiable. Device is set to off.'}}]
        dropped = self._drop_next() or light_id in self.stuck
        if dropped:
            self.dropped.append((light_id, dict(state)))
        self._apply_to(light_id, state, dropped)
        return [{'success': {f'/lights/{light_id}/state/{k}': v}} for k, v in state.items()]

    def get_signal_lights(self):
        if self.signal_error:
            raise OSError("v2 unreachable")
        return dict(self.signal_lights)

    def signal_light(self, v2_id, duration_ms, xy):
        if self.signal_error:
            raise OSError("v2 unreachable")
        self.signaled.append((v2_id, duration_ms, xy))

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
