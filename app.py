import threading
import settings
import handlers
import lights


def make_event_handlers(seen_followers, followers_path=handlers.DATA_FILE):
    """Map Streamlabs event types to handlers; each takes (data, alert_queue)."""
    def handle_follow(data, alert_queue):
        handlers.handle_follow(data, alert_queue, seen_followers, followers_path)

    return {
        'follow':       handle_follow,
        'subscription': handlers.handle_sub,
        'resub':        handlers.handle_sub,
        'bits':         handlers.handle_bits,
        'raid':         handlers.handle_raid,
        'donation':     handlers.handle_donation,
    }


def register_socket_handlers(sio, alert_queue, event_handlers):
    """Attach the Streamlabs socket callbacks to a socketio.Client (or a test fake)."""
    startup_flashed = False

    @sio.on('connect')
    def on_connect():
        nonlocal startup_flashed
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
        if event_type in event_handlers:
            event_handlers[event_type](data, alert_queue)
        else:
            print(f"[Socket] Unhandled event type: '{event_type}'")


def main():
    import socketio

    # --- CONFIG ---
    # Checks every setting first and exits with one line per problem.
    config = settings.load()
    bridge_ip = config["BRIDGE_IP"]
    group_id = config["GROUP_ID"]
    streamlabs_token = config["STREAMLABS_TOKEN"]
    effects = lights.make_effects({name: config[f"COLOR_{name.upper()}"] for name in lights.EFFECTS})
    flash = {'effects': effects, 'pulse_count': config["PULSE_COUNT"], 'cooldown': config["COOLDOWN_SECONDS"],
             'flash_mode': config["FLASH_MODE"]}

    seen_followers = handlers.init_followers()
    socket_url = f"https://sockets.streamlabs.com?token={streamlabs_token}"

    # --- HUE BRIDGE ---
    # Pairs on first run (press the bridge button) and lists rooms/zones with their IDs.
    bridge = lights.pair_bridge(bridge_ip)
    lights.print_groups(bridge, group_id)

    # --- QUEUE & WORKER ---
    alert_queue = lights.AlertQueue()
    worker_thread = threading.Thread(target=lights.alert_worker, args=(alert_queue, bridge, group_id),
                                     kwargs=flash, daemon=True)
    worker_thread.start()

    # --- SOCKET ---
    sio = socketio.Client(reconnection=True, reconnection_attempts=0, reconnection_delay=5)
    register_socket_handlers(sio, alert_queue, make_event_handlers(seen_followers))

    print("[App] Starting Streamlabs Hue Alert System...")
    # retry=True: keep retrying if Streamlabs/the network is down at startup
    sio.connect(socket_url, transports=['websocket'], retry=True)
    sio.wait()


if __name__ == '__main__':
    main()
