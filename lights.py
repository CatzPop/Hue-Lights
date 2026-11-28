import os
import time
from phue import Bridge, PhueRegistrationException
import settings

# --- CONFIG ---
current_folder = os.path.dirname(os.path.abspath(__file__))
HUE_KEY_PATH = os.path.join(current_folder, '.python_hue')
BRIDGE_IP = settings.require("BRIDGE_IP")
GROUP_ID = settings.require("GROUP_ID", int)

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

def get_bridge():
    b = Bridge(BRIDGE_IP, config_file_path=HUE_KEY_PATH)
    b.connect()
    return b

# How often to retry while waiting for the bridge button to be pressed (seconds)
PAIRING_RETRY_DELAY = 5

def pair_bridge():
    """Connect to the bridge, pairing on first run if there's no saved key yet.
    Blocks until the bridge button is pressed (or the bridge is reachable)."""
    if not os.path.exists(HUE_KEY_PATH):
        print("==============================================")
        print("[Lights] No Hue bridge key found (first run).")
        print(f"[Lights] >> Press the button on your Hue bridge ({BRIDGE_IP}) now. <<")
        print("==============================================")
    while True:
        try:
            b = get_bridge()
            print(f"[Lights] Connected to Hue bridge at {BRIDGE_IP}.")
            return b
        except PhueRegistrationException:
            print(f"[Lights] Waiting for the bridge button to be pressed... (retrying in {PAIRING_RETRY_DELAY}s)")
        except Exception as e:
            print(f"[Lights] Could not reach the Hue bridge at {BRIDGE_IP}: {e} (retrying in {PAIRING_RETRY_DELAY}s)")
        time.sleep(PAIRING_RETRY_DELAY)

def print_groups(b):
    """List the bridge's rooms/zones with their IDs and check GROUP_ID is one of them."""
    try:
        groups = b.get_group()
    except Exception as e:
        print(f"[Lights] Could not list rooms/zones: {e}")
        return
    print("[Lights] Rooms/zones on your bridge (use the ID as GROUP_ID):")
    for gid, g in sorted(groups.items(), key=lambda kv: int(kv[0])):
        marker = "  <-- selected" if int(gid) == GROUP_ID else ""
        print(f"[Lights]   ID {gid}: {g.get('name', '?')} ({g.get('type', '?')}){marker}")
    if str(GROUP_ID) not in groups and GROUP_ID != 0:
        print(f"[Lights] WARNING: GROUP_ID {GROUP_ID} was not found on the bridge. "
              f"Set GROUP_ID to one of the IDs above.")

def trigger_effect(event_type):
    if event_type not in EFFECTS:
        print(f"[Lights] Alert type '{event_type}' has no configured effect. Skipping.")
        return

    print(f"[Lights] Triggering alert: {event_type}")
    b = None

    try:
        b = get_bridge()

        # Set the alert color first
        b.set_group(GROUP_ID, EFFECTS[event_type])
        time.sleep(0.5)

        # Use the bridge's native single-pulse alert (select) for each pulse.
        # 'select' is a single breath cycle handled entirely by the bridge hardware
        # so it's rock solid and doesn't depend on our timing.
        for i in range(PULSE_COUNT):
            b.set_group(GROUP_ID, {'alert': 'select'})
            time.sleep(PULSE_DELAY)

    except Exception as e:
        print(f"[Lights] ERROR triggering effect: {e}")
    finally:
        if b is not None:
            try:
                # Stop any ongoing alert and reset to white
                b.set_group(GROUP_ID, {'alert': 'none'})
                time.sleep(0.3)
                b.set_group(GROUP_ID, DEFAULT_WHITE)
                time.sleep(0.5)
                b.set_group(GROUP_ID, DEFAULT_WHITE)
                print(f"[Lights] Reset to white after: {event_type}")
            except Exception as e:
                print(f"[Lights] ERROR resetting to white: {e}")

        time.sleep(COOLDOWN_DURATION)

def alert_worker(alert_queue):
    print("[Lights] Alert worker started.")
    while True:
        event_type = alert_queue.get()
        try:
            trigger_effect(event_type)
        except Exception as e:
            print(f"[Lights] Unhandled error in alert worker: {e}")
        finally:
            alert_queue.task_done()
