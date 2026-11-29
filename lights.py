import os
import time

# --- CONFIG ---
# BRIDGE_IP and GROUP_ID are read in app.main() and passed in, so importing
# this module has no side effects (no settings read, no phue needed).
current_folder = os.path.dirname(os.path.abspath(__file__))
HUE_KEY_PATH = os.path.join(current_folder, '.python_hue')

# Seconds between each pulse - keep at 1.5+ so the bridge isn't overwhelmed
PULSE_DELAY = 1.5
# Number of pulses per alert
PULSE_COUNT = 3
# Cooldown between alerts (seconds)
COOLDOWN_DURATION = 3

DEFAULT_WHITE = {'hue': 0, 'sat': 0, 'bri': 254, 'transitiontime': 10}

EFFECTS = {
    'follow':       {'hue': 33000, 'sat': 255, 'bri': 254, 'transitiontime': 4},
    'subscription': {'hue': 50000, 'sat': 255, 'bri': 254, 'transitiontime': 4},
    'bits':         {'hue': 45000, 'sat': 255, 'bri': 254, 'transitiontime': 4},
    'raid':         {'hue': 0,     'sat': 255, 'bri': 254, 'transitiontime': 4},
    'donation':     {'hue': 25500, 'sat': 255, 'bri': 254, 'transitiontime': 4},
    # Flashed once on startup, after connecting to Streamlabs, to show the app is running
    'startup':      {'hue': 8000,  'sat': 255, 'bri': 254, 'transitiontime': 4},
}

def get_bridge(bridge_ip, key_path=HUE_KEY_PATH):
    from phue import Bridge
    b = Bridge(bridge_ip, config_file_path=key_path)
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
    try:
        from phue import PhueRegistrationException
    except ImportError:  # only so tests can run without phue installed
        class PhueRegistrationException(Exception):
            pass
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
        except ImportError:
            raise  # phue not installed: crash at startup like before, don't retry forever
        except PhueRegistrationException:
            print(f"[Lights] Waiting for the bridge button to be pressed... (retrying in {PAIRING_RETRY_DELAY}s)")
        except Exception as e:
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
    """Send a state to group_id and print any errors the bridge returns
    (phue only logs them, so they'd otherwise be invisible)."""
    for response in b.set_group(group_id, state) or []:
        for item in response if isinstance(response, list) else [response]:
            if isinstance(item, dict) and 'error' in item:
                print(f"[Lights] Bridge error: {item['error'].get('description', item['error'])}")

def trigger_effect(b, group_id, event_type, sleep=time.sleep):
    if event_type not in EFFECTS:
        print(f"[Lights] Alert type '{event_type}' has no configured effect. Skipping.")
        return

    # Off lights mean the user is asleep: never turn them on for an alert.
    # If we can't read the state, skip too rather than risk waking them.
    try:
        state = b.get_group(group_id)
        lights_on = state['state']['any_on']
    except Exception as e:
        print(f"[Lights] Could not read light state ({e}). Skipping alert: {event_type}")
        return
    if not lights_on:
        print(f"[Lights] Lights are off. Skipping alert: {event_type}")
        return

    print(f"[Lights] Triggering alert: {event_type}")

    try:
        # Set the alert color first
        set_group(b, group_id, EFFECTS[event_type])
        sleep(0.5)

        # Use the bridge's native single-pulse alert (select) for each pulse.
        # 'select' is a single breath cycle handled entirely by the bridge hardware
        # so it's rock solid and doesn't depend on our timing.
        for i in range(PULSE_COUNT):
            set_group(b, group_id, {'alert': 'select'})
            sleep(PULSE_DELAY)

    except Exception as e:
        print(f"[Lights] ERROR triggering effect: {e}")
    finally:
        try:
            # Stop any ongoing alert and reset to white
            set_group(b, group_id, {'alert': 'none'})
            sleep(0.3)
            set_group(b, group_id, DEFAULT_WHITE)
            sleep(0.5)
            set_group(b, group_id, DEFAULT_WHITE)
            print(f"[Lights] Reset to white after: {event_type}")
        except Exception as e:
            print(f"[Lights] ERROR resetting to white: {e}")

        sleep(COOLDOWN_DURATION)

def alert_worker(alert_queue, b, group_id, sleep=time.sleep):
    print("[Lights] Alert worker started.")
    while True:
        event_type = alert_queue.get()
        try:
            trigger_effect(b, group_id, event_type, sleep)
        except Exception as e:
            print(f"[Lights] Unhandled error in alert worker: {e}")
        finally:
            alert_queue.task_done()
