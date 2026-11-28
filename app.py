import queue
import threading
import socketio
import settings
from handlers import handle_follow, handle_sub, handle_bits, handle_raid, handle_donation
from lights import alert_worker, pair_bridge, print_groups

# --- CONFIG ---
STREAMLABS_TOKEN = settings.require("STREAMLABS_TOKEN")
SOCKET_URL = f"https://sockets.streamlabs.com?token={STREAMLABS_TOKEN}"

# --- HUE BRIDGE ---
# Pairs on first run (press the bridge button) and lists rooms/zones with their IDs.
bridge = pair_bridge()
print_groups(bridge)

# --- QUEUE & WORKER ---
alert_queue = queue.Queue()
worker_thread = threading.Thread(target=alert_worker, args=(alert_queue, bridge), daemon=True)
worker_thread.start()

# --- SOCKET ---
sio = socketio.Client(reconnection=True, reconnection_attempts=0, reconnection_delay=5)

EVENT_HANDLERS = {
    'follow':       handle_follow,
    'subscription': handle_sub,
    'resub':        handle_sub,
    'bits':         handle_bits,
    'raid':         handle_raid,
    'donation':     handle_donation,
}

startup_flashed = False

@sio.on('connect')
def on_connect():
    global startup_flashed
    print("[Socket] Connected to Streamlabs.")
    # Flash once per (re)start so you can see it's working; not on every reconnect
    if not startup_flashed:
        startup_flashed = True
        alert_queue.put('startup')

@sio.on('connect_error')
def on_connect_error(data):
    print(f"[Socket] Could not connect to Streamlabs ({data}). Retrying...")

@sio.on('disconnect')
def on_disconnect():
    print("[Socket] Disconnected. Will attempt to reconnect...")

@sio.on('event')
def on_event(data):
    if not isinstance(data, dict):
        print(f"[Socket] Ignoring malformed event: {data!r}")
        return
    event_type = data.get('type')
    if event_type in EVENT_HANDLERS:
        EVENT_HANDLERS[event_type](data, alert_queue)
    else:
        print(f"[Socket] Unhandled event type: '{event_type}'")

if __name__ == '__main__':
    print("[App] Starting Streamlabs Hue Alert System...")
    # retry=True: keep retrying if Streamlabs/the network is down at startup
    sio.connect(SOCKET_URL, transports=['websocket'], retry=True)
    sio.wait()
