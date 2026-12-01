"""Minimal Hue bridge client (v1 REST API) on requests.

One keep-alive session, a timeout on every call, bridge errors returned to the
caller, and one pacer that every write goes through so commands never go out
faster than the bridge can handle. Reads and writes the same `.python_hue`
key file format phue used: {"<bridge ip>": {"username": "<key>"}}.
"""
import json
import os
import threading
import time

import requests
import urllib3

# (connect, read) seconds for every request, so a hung bridge can't block the worker forever
TIMEOUT = (3, 10)
# Minimum gap between writes (seconds). Hue guidance: about 1 group command per second
# (group commands are unacknowledged broadcasts) and about 10 light commands per second.
GROUP_GAP = 1.0
LIGHT_GAP = 0.1
DEVICE_TYPE = 'python_hue'  # same name phue registered with

# The v2 API is https on the bridge's self-signed certificate, so it can't be verified
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)


class HueError(Exception):
    """The bridge couldn't be reached or sent something that isn't JSON."""


class RegistrationError(HueError):
    """The link button on the bridge hasn't been pressed (Hue error 101)."""


class Pacer:
    """Waits so writes keep a minimum gap, measured from when the previous write finished."""

    def __init__(self, group_gap=GROUP_GAP, light_gap=LIGHT_GAP, clock=time.monotonic, sleep=time.sleep):
        self.group_gap = group_gap
        self.light_gap = light_gap
        self.clock = clock
        self.sleep = sleep
        self.lock = threading.Lock()
        self.last_any = None
        self.last_group = None

    def send(self, is_group, fn):
        """Run fn() once the gap since the previous write has passed. Returns fn()'s result."""
        with self.lock:
            now = self.clock()
            ready = now
            if self.last_any is not None:
                ready = max(ready, self.last_any + self.light_gap)
            # Every write waits out a group broadcast, not just the next group write
            if self.last_group is not None:
                ready = max(ready, self.last_group + self.group_gap)
            if ready > now:
                self.sleep(ready - now)
            try:
                return fn()
            finally:
                done = self.clock()
                self.last_any = done
                if is_group:
                    self.last_group = done


def load_username(key_path, bridge_ip):
    """The saved key for bridge_ip, or None if the file is missing, unreadable or has no key for it."""
    try:
        with open(key_path) as f:
            return json.load(f)[bridge_ip]['username']
    except (OSError, ValueError, KeyError, TypeError):
        return None


def save_username(key_path, bridge_ip, username):
    """Write the key file atomically (a crash mid-write can't leave a broken file)."""
    tmp = key_path + '.tmp'
    with open(tmp, 'w') as f:
        json.dump({bridge_ip: {'username': username}}, f)
    os.replace(tmp, key_path)


class Bridge:
    def __init__(self, ip, key_path, session=None, pacer=None, timeout=TIMEOUT):
        self.ip = ip
        self.key_path = key_path
        self.session = session if session is not None else requests.Session()
        self.pacer = pacer if pacer is not None else Pacer()
        self.timeout = timeout
        self.username = None

    def connect(self):
        """Use the saved key, or register (needs the bridge button) if there isn't one."""
        self.username = load_username(self.key_path, self.ip)
        if self.username is None:
            self.register_app()

    def _request(self, method, path, data=None):
        url = f'http://{self.ip}{path}'
        body = None if data is None else json.dumps(data)
        try:
            response = self.session.request(method, url, data=body, timeout=self.timeout)
            return response.json()
        except ValueError:  # body isn't JSON
            raise HueError(self._scrub(f'{method} {path}: bridge sent a non-JSON reply')) from None
        except requests.RequestException as e:
            # from None: the chained exception's text holds the URL, which holds the key
            raise HueError(self._scrub(f'{method} {path}: {e}')) from None

    def _request_v2(self, method, path, data=None):
        """One v2 call. Returns the reply's `data` list; raises HueError on any failure or v2 error."""
        url = f'https://{self.ip}/clip/v2{path}'
        body = None if data is None else json.dumps(data)
        try:
            response = self.session.request(method, url, data=body, timeout=self.timeout,
                                            headers={'hue-application-key': self.username or ''}, verify=False)
            reply = response.json()
        except ValueError:
            raise HueError(self._scrub(f'v2 {method} {path}: bridge sent a non-JSON reply')) from None
        except requests.RequestException as e:
            raise HueError(self._scrub(f'v2 {method} {path}: {e}')) from None
        if not isinstance(reply, dict):
            raise HueError(f'v2 {method} {path}: unexpected reply')
        if reply.get('errors'):
            first = reply['errors'][0]
            text = first.get('description', first) if isinstance(first, dict) else first
            raise HueError(self._scrub(f'v2 {method} {path}: {text}'))
        return reply.get('data') or []

    def _scrub(self, text):
        """Hide the bridge key: error messages end up in the server console."""
        return text.replace(self.username, '<key>') if self.username else text

    def _get(self, path):
        # A keep-alive connection can go stale while idle between alerts; reads are safe to retry once.
        try:
            return self._request('GET', path)
        except HueError:
            return self._request('GET', path)

    def _write(self, is_group, method, path, data):
        # Never retried: a resent 'select' would be an extra pulse.
        return self.pacer.send(is_group, lambda: self._request(method, path, data))

    def register_app(self):
        """Create a key on the bridge and save it. Raises RegistrationError if the button wasn't pressed."""
        result = self._write(False, 'POST', '/api', {'devicetype': DEVICE_TYPE})
        for item in result if isinstance(result, list) else [result]:
            if not isinstance(item, dict):
                continue
            if 'success' in item and isinstance(item['success'], dict) and 'username' in item['success']:
                self.username = item['success']['username']
                save_username(self.key_path, self.ip, self.username)
                return
            if 'error' in item:
                error = item['error'] if isinstance(item['error'], dict) else {}
                if error.get('type') == 101:
                    raise RegistrationError('the link button has not been pressed in the last 30 seconds')
                raise HueError(f"registration failed: {error.get('description', item['error'])}")
        raise HueError(f'registration failed: unexpected reply {result!r}')

    def get_group(self, group_id=None):
        """All groups (dict by ID), or one group. On a bridge error the error list is returned."""
        path = f'/api/{self.username}/groups' + ('' if group_id is None else f'/{group_id}')
        return self._get(path)

    def get_lights(self):
        """Every light (dict by ID, each with a 'state'). On a bridge error the error list is returned."""
        return self._get(f'/api/{self.username}/lights')

    def set_group(self, group_id, state):
        """Send a state to a group. Returns [reply], the same shape phue returned (errors included)."""
        return [self._write(True, 'PUT', f'/api/{self.username}/groups/{group_id}/action', state)]

    def set_light(self, light_id, state):
        """Send a state to one light. Returns the bridge's reply (errors included)."""
        return self._write(False, 'PUT', f'/api/{self.username}/lights/{light_id}/state', state)

    def _get_v2(self, path):
        # Same single retry as v1 reads
        try:
            return self._request_v2('GET', path)
        except HueError:
            return self._request_v2('GET', path)

    def get_signal_lights(self):
        """{v1 light ID: v2 light ID} for every light that supports the `on_off_color` signal. Raises HueError."""
        found = {}
        for light in self._get_v2('/resource/light'):
            try:
                v1 = str(light['id_v1']).rsplit('/', 1)[-1]
                if 'on_off_color' in light['signaling']['signal_values']:
                    found[v1] = light['id']
            except (KeyError, TypeError, AttributeError):
                continue  # no id_v1 or no signaling support
        return found

    def signal_light(self, v2_id, duration_ms, xy):
        """Flash one light with `on_off_color` for duration_ms; the bridge restores the light itself. Raises HueError."""
        body = {'signaling': {'signal': 'on_off_color', 'duration': int(duration_ms),
                              'colors': [{'xy': {'x': xy[0], 'y': xy[1]}}]}}
        self.pacer.send(False, lambda: self._request_v2('PUT', f'/resource/light/{v2_id}', body))
