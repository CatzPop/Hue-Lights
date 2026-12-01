import os
import queue
import threading
import time

# --- CONFIG ---
# BRIDGE_IP and GROUP_ID are read in app.main() and passed in, so importing
# this module has no side effects (no settings read, no network).
current_folder = os.path.dirname(os.path.abspath(__file__))
HUE_KEY_PATH = os.path.join(current_folder, '.python_hue')

# Seconds between each pulse - keep at 1.5+ so the bridge isn't overwhelmed
PULSE_DELAY = 1.5
# Number of pulses per alert
PULSE_COUNT = 1
# Cooldown between alerts (seconds)
COOLDOWN_DURATION = 1

# Restore after an alert: each light gets its saved state back, then is read back; lights that don't
# match are resent up to RESTORE_TRIES times, and every light gets one final resend (the bridge may
# report the state it sent rather than what the bulb did).
RESTORE_TRANSITION = 4   # deciseconds
RESTORE_SETTLE = 0.8     # seconds to wait before reading back (covers the transition)
RESTORE_TRIES = 3
# Read-back slack: the bridge rounds xy and bulbs adjust values slightly
TOLERANCE = {'xy': 0.01, 'bri': 2, 'ct': 2, 'hue': 150, 'sat': 2}

EFFECTS = {
    'follow':       {'hue': 33000, 'sat': 255, 'bri': 254, 'transitiontime': 4},
    'subscription': {'hue': 50000, 'sat': 255, 'bri': 254, 'transitiontime': 4},
    'bits':         {'hue': 45000, 'sat': 255, 'bri': 254, 'transitiontime': 4},
    'raid':         {'hue': 0,     'sat': 255, 'bri': 254, 'transitiontime': 4},
    'donation':     {'hue': 25500, 'sat': 255, 'bri': 254, 'transitiontime': 4},
    # Flashed once on startup, after connecting to Streamlabs, to show the app is running
    'startup':      {'hue': 8000,  'sat': 255, 'bri': 254, 'transitiontime': 4},
}

def hue_to_xy(hue):
    """CIE xy of a fully saturated, full brightness Hue hue value (0-65535), for v2 colours."""
    h = hue / 65535 * 6
    c = 1 - abs(h % 2 - 1)
    r, g, bl = [(1, c, 0), (c, 1, 0), (0, 1, c), (0, c, 1), (c, 0, 1), (1, 0, c)][int(h) % 6]
    r, g, bl = [((v + 0.055) / 1.055) ** 2.4 if v > 0.04045 else v / 12.92 for v in (r, g, bl)]
    x = r * 0.664511 + g * 0.154324 + bl * 0.162028
    y = r * 0.283881 + g * 0.668433 + bl * 0.047685
    z = r * 0.000088 + g * 0.072310 + bl * 0.986039
    total = x + y + z
    return round(x / total, 4), round(y / total, 4)

def get_bridge(bridge_ip, key_path=HUE_KEY_PATH):
    import hue  # needs requests; imported here so importing lights stays side-effect free
    b = hue.Bridge(bridge_ip, key_path)
    b.connect()
    return b

# How often to retry while waiting for the bridge button to be pressed (seconds)
PAIRING_RETRY_DELAY = 5

def _is_unauthorized(response):
    """True if the bridge rejected our saved key (Hue API error type 1)."""
    return (isinstance(response, list) and response and isinstance(response[0], dict)
            and response[0].get('error', {}).get('type') == 1)

def pair_bridge(bridge_ip, key_path=HUE_KEY_PATH, connect=get_bridge, sleep=time.sleep):
    """Connect to the bridge, pairing on first run if there's no saved key yet.
    Blocks until the bridge button is pressed (or the bridge is reachable).
    Re-pairs if the bridge rejects the saved key (e.g. after a bridge reset)."""
    import hue
    if not os.path.exists(key_path):
        print("==============================================")
        print("[Lights] No Hue bridge key found (first run).")
        print(f"[Lights] >> Press the button on your Hue bridge ({bridge_ip}) now. <<")
        print("==============================================")
    while True:
        try:
            b = connect(bridge_ip, key_path)
            if _is_unauthorized(b.get_group()):
                print("[Lights] The bridge rejected the saved key.")
                print(f"[Lights] >> Press the button on your Hue bridge ({bridge_ip}) to re-pair. <<")
                # Overwrites .python_hue only once the button is pressed
                b.register_app()
                continue  # reconnect with a fresh Bridge so the new key is used
            print(f"[Lights] Connected to Hue bridge at {bridge_ip}.")
            return b
        except hue.RegistrationError:
            print(f"[Lights] Waiting for the bridge button to be pressed... (retrying in {PAIRING_RETRY_DELAY}s)")
        except hue.HueError as e:
            print(f"[Lights] Could not reach the Hue bridge at {bridge_ip}: {e} (retrying in {PAIRING_RETRY_DELAY}s)")
        sleep(PAIRING_RETRY_DELAY)

def print_groups(b, group_id):
    """List the bridge's rooms/zones with their IDs and check group_id is one of them."""
    try:
        groups = b.get_group()
    except Exception as e:
        print(f"[Lights] Could not list rooms/zones: {e}")
        return
    if not isinstance(groups, dict):
        print(f"[Lights] Could not list rooms/zones: {groups}")
        return
    print("[Lights] Rooms/zones on your bridge (use the ID as GROUP_ID):")
    for gid, g in sorted(groups.items(), key=lambda kv: int(kv[0])):
        marker = "  <-- selected" if int(gid) == group_id else ""
        print(f"[Lights]   ID {gid}: {g.get('name', '?')} ({g.get('type', '?')}){marker}")
    if str(group_id) not in groups and group_id != 0:
        print(f"[Lights] WARNING: GROUP_ID {group_id} was not found on the bridge. "
              f"Set GROUP_ID to one of the IDs above.")

def set_group(b, group_id, state):
    """Send a state to group_id (paced by hue.Bridge) and print any errors the bridge returns."""
    _print_errors(b.set_group(group_id, state) or [])

def set_light(b, light_id, state):
    """Send a state to one light (paced by hue.Bridge) and print any errors the bridge returns."""
    _print_errors([b.set_light(light_id, state)])

def _print_errors(responses):
    for response in responses:
        for item in response if isinstance(response, list) else [response]:
            if isinstance(item, dict) and 'error' in item:
                error = item['error']
                text = error.get('description', error) if isinstance(error, dict) else error
                print(f"[Lights] Bridge error: {text}")

def _restore_state(light_state):
    """What to send back to one light: bri plus the attributes of its colour mode only (sending xy
    and ct together would let one override the other). None for lights that are off (the flash
    leaves them alone), unreachable (writes fail) or have nothing to restore (on/off plugs)."""
    if not light_state.get('on') or light_state.get('reachable') is False:
        return None
    restore = {}
    if 'bri' in light_state:
        restore['bri'] = light_state['bri']
    mode = light_state.get('colormode')
    if mode == 'xy' and 'xy' in light_state:
        restore['xy'] = list(light_state['xy'])
    elif mode == 'ct' and 'ct' in light_state:
        restore['ct'] = light_state['ct']
    elif mode == 'hs' and 'hue' in light_state and 'sat' in light_state:
        restore['hue'], restore['sat'] = light_state['hue'], light_state['sat']
    return restore or None

def snapshot(b, group_id):
    """Read the group (members, any_on) and the lights' states once, before the flash.
    Returns (any_on, {light_id: state to restore}). Raises on any odd or error reply."""
    group = b.get_group(group_id)
    any_on = group['state']['any_on']
    members = [str(i) for i in group['lights']]
    all_lights = b.get_lights()
    saved = {}
    for light_id in members:
        restore = _restore_state(all_lights[light_id]['state'])
        if restore is not None:
            saved[light_id] = restore
    return any_on, saved

def _matches(current, wanted):
    """True if a read-back light state has every value we sent, within TOLERANCE."""
    for key, value in wanted.items():
        have = current.get(key)
        if key == 'xy':
            if (not isinstance(have, (list, tuple)) or len(have) != 2
                    or any(abs(h - w) > TOLERANCE['xy'] for h, w in zip(have, value))):
                return False
        elif not isinstance(have, (int, float)) or abs(have - value) > TOLERANCE.get(key, 0):
            return False
    return True

def _send_restores(b, saved, light_ids):
    for light_id in light_ids:
        try:
            set_light(b, light_id, dict(saved[light_id], transitiontime=RESTORE_TRANSITION))
        except Exception as e:
            print(f"[Lights] ERROR restoring light {light_id}: {e}")

def restore(b, saved, sleep=time.sleep):
    """Send each light its saved state, read back, resend only the ones that don't match (up to
    RESTORE_TRIES times), then resend every light once more. Returns (light IDs not confirmed by
    the last read-back, number of mismatch resends)."""
    order = sorted(saved, key=lambda i: (len(i), i))
    pending, resent = list(order), 0
    for attempt in range(RESTORE_TRIES + 1):
        if attempt:
            resent += len(pending)
        _send_restores(b, saved, pending)
        sleep(RESTORE_SETTLE)
        try:
            current = b.get_lights()
            pending = [i for i in pending if not _matches(current[i]['state'], saved[i])]
        except Exception as e:
            print(f"[Lights] Could not read back light state ({e}).")
            break
        if not pending:
            break
    # The read-back may show what the bridge sent rather than what the bulb did
    _send_restores(b, saved, order)
    return pending, resent

def make_effects(colours):
    """EFFECTS with each alert type's hue replaced by colours[type] (types not in colours keep theirs)."""
    return {name: dict(effect, hue=colours.get(name, effect['hue'])) for name, effect in EFFECTS.items()}

def _signal(b, saved, effect, pulse_count, sleep):
    """Flash the lights in `saved` with the v2 `signaling` effect; the bridge flashes and restores them.
    Returns True when every light was signaled, False when the caller should use the pulse path
    (nothing sent, or a light failed: those signaled so far finish on their own)."""
    try:
        v2_ids = b.get_signal_lights()
    except Exception as e:
        print(f"[Lights] Signaling unavailable ({e}). Using the pulse flash.")
        return False
    if not saved or any(i not in v2_ids for i in saved):
        print("[Lights] Some lights don't support signaling. Using the pulse flash.")
        return False
    xy = hue_to_xy(effect['hue'])
    duration = int(PULSE_DELAY * 1000 * pulse_count)
    for light_id in sorted(saved, key=lambda i: (len(i), i)):
        try:
            b.signal_light(v2_ids[light_id], duration, xy)
        except Exception as e:
            print(f"[Lights] Signaling light {light_id} failed ({e}). Using the pulse flash.")
            return False
    sleep(duration / 1000)
    return True

def trigger_effect(b, group_id, event_type, sleep=time.sleep, effects=None,
                   pulse_count=PULSE_COUNT, cooldown=COOLDOWN_DURATION, flash_mode='pulse'):
    effects = EFFECTS if effects is None else effects
    if event_type not in effects:
        print(f"[Lights] Alert type '{event_type}' has no configured effect. Skipping.")
        return

    # Off lights mean the user is asleep: never turn them on for an alert.
    # If we can't read the state, skip too rather than risk waking them (or not restoring).
    try:
        lights_on, saved = snapshot(b, group_id)
    except Exception as e:
        print(f"[Lights] Could not read light state ({e}). Skipping alert: {event_type}")
        return
    if not lights_on:
        print(f"[Lights] Lights are off. Skipping alert: {event_type}")
        return

    print(f"[Lights] Triggering alert: {event_type}")

    if flash_mode == 'signaling' and _signal(b, saved, effects[event_type], pulse_count, sleep):
        sleep(cooldown)
        return

    try:
        # Set the alert color first
        set_group(b, group_id, effects[event_type])
        sleep(0.5)

        # Use the bridge's native single-pulse alert (select) for each pulse.
        # 'select' is a single breath cycle handled entirely by the bridge hardware
        # so it's rock solid and doesn't depend on our timing.
        for i in range(pulse_count):
            set_group(b, group_id, {'alert': 'select'})
            sleep(PULSE_DELAY)

    except Exception as e:
        print(f"[Lights] ERROR triggering effect: {e}")
    finally:
        try:
            # Stop any ongoing alert
            set_group(b, group_id, {'alert': 'none'})
        except Exception as e:
            print(f"[Lights] ERROR stopping the alert: {e}")
        sleep(0.3)
        try:
            # Put every light back the way it was before the flash
            failed, resent = restore(b, saved, sleep)
            note = f", {resent} resent" if resent else ""
            if failed:
                print(f"[Lights] Restored {len(saved) - len(failed)}/{len(saved)} lights after: {event_type}"
                      f"{note}; not confirmed: {', '.join(failed)}")
            else:
                print(f"[Lights] Restored {len(saved)} lights after: {event_type}{note}")
        except Exception as e:
            print(f"[Lights] ERROR restoring lights: {e}")

        sleep(cooldown)

# Flood control. Same-type alerts waiting in the queue merge into one flash, and a same-type alert
# that arrives just after its flash started merges into that flash (a gift bomb arrives as a burst:
# the worker takes the first one at once, the rest would otherwise flash a second time).
MERGE_WINDOW = 10   # seconds after a flash starts during which same-type alerts merge into it
MAX_WAITING = 10    # backstop: alerts beyond this many waiting are dropped

class AlertQueue:
    """The alert queue between the socket thread and the worker (queue.Queue surface: put, get,
    get_nowait, empty, task_done, unfinished_tasks). put never blocks: it merges or drops."""

    def __init__(self, max_waiting=MAX_WAITING, merge_window=MERGE_WINDOW, clock=time.monotonic):
        self.max_waiting = max_waiting
        self.merge_window = merge_window
        self._clock = clock
        self._cond = threading.Condition()
        self._waiting = []      # [alert, merged count], oldest first
        self._running = None    # (alert, start time) between get and task_done
        self._taken = 0         # items handed out by get and not yet task_done

    def put(self, alert):
        """Queue an alert. Returns False if it merged into another alert or was dropped."""
        with self._cond:
            if self._running and self._running[0] == alert \
                    and self._clock() - self._running[1] < self.merge_window:
                print(f"[Lights] Merged {alert} into the flash already running.")
                return False
            for item in self._waiting:
                if item[0] == alert:
                    item[1] += 1
                    print(f"[Lights] Merged {alert} into the waiting alert ({item[1]} merged).")
                    return False
            if len(self._waiting) >= self.max_waiting:
                print(f"[Lights] Queue full ({self.max_waiting} waiting). Dropped alert: {alert}")
                return False
            self._waiting.append([alert, 1])
            self._cond.notify()
            return True

    def _take(self):
        alert, _ = self._waiting.pop(0)
        self._running = (alert, self._clock())
        self._taken += 1
        return alert

    def get(self):
        with self._cond:
            while not self._waiting:
                self._cond.wait()
            return self._take()

    def get_nowait(self):
        with self._cond:
            if not self._waiting:
                raise queue.Empty
            return self._take()

    def empty(self):
        with self._cond:
            return not self._waiting

    def task_done(self):
        with self._cond:
            self._taken -= 1
            self._running = None

    @property
    def unfinished_tasks(self):
        with self._cond:
            return len(self._waiting) + self._taken

def alert_worker(alert_queue, b, group_id, sleep=time.sleep, effects=None,
                 pulse_count=PULSE_COUNT, cooldown=COOLDOWN_DURATION, flash_mode='pulse'):
    print("[Lights] Alert worker started.")
    while True:
        event_type = alert_queue.get()
        try:
            trigger_effect(b, group_id, event_type, sleep, effects, pulse_count, cooldown, flash_mode)
        except Exception as e:
            print(f"[Lights] Unhandled error in alert worker: {e}")
        finally:
            alert_queue.task_done()
