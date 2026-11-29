import json
import os

DATA_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "followers.json")

# -----------------------------------------------------------------------
# Follower persistence
# Loaded once into memory at startup (init_followers, called from app.main).
# Written to disk whenever a new follower is added so the list survives restarts.
# -----------------------------------------------------------------------

def load_followers(path=DATA_FILE):
    if os.path.exists(path):
        try:
            with open(path, "r") as f:
                data = json.load(f)
                if isinstance(data, list):
                    return set(data)
                print("[Handlers] followers.json had unexpected format. Starting fresh.")
        except (OSError, ValueError, TypeError) as e:
            print(f"[Handlers] Could not parse followers.json ({e}). Starting fresh.")
    return set()

def save_followers(followers, path=DATA_FILE):
    # Write to a temp file then swap it in, so a crash mid-write can't
    # corrupt the list (a corrupt file would reset it and re-alert everyone).
    tmp = path + ".tmp"
    try:
        with open(tmp, "w") as f:
            json.dump(sorted(followers), f, indent=2)
        os.replace(tmp, path)
    except OSError as e:
        print(f"[Handlers] Could not save followers.json: {e}")

def init_followers(path=DATA_FILE):
    """Load the in-memory follower set once at startup."""
    seen_followers = load_followers(path)
    print(f"[Handlers] Loaded {len(seen_followers)} known followers.")
    return seen_followers

# -----------------------------------------------------------------------
# Event handlers
# Each handler receives the raw Streamlabs event dict and the alert queue.
# handle_follow also gets the follower set (and its file) from app.main.
# Every item in 'message' is read; one alert is queued per event (the queue merges repeats).
# -----------------------------------------------------------------------

# Field holding the follower's user ID. A guess (Twitch follows are thought to send 'id'; '_id' is the
# Streamlabs event ID, different on every follow, so it must not be used). Check the server console.
FOLLOW_ID_FIELDS = ('id', 'user_id')
# followers.json stays a flat list of strings: names as before, user IDs with this prefix
# (Twitch names can't contain ':').
ID_PREFIX = 'id:'

def message_items(data):
    """The dict items of data['message'] (a single dict counts as one item). Never raises."""
    try:
        message = data['message']
    except (KeyError, IndexError, TypeError, AttributeError):
        return []
    if isinstance(message, dict):
        return [message]
    if not isinstance(message, list):
        return []
    return [item for item in message if isinstance(item, dict)]

def _text(value):
    """value as a non-empty string if it's a plain str or int, else None."""
    if isinstance(value, bool) or not isinstance(value, (str, int)):
        return None
    value = str(value).strip()
    return value or None

def _field(item, key, default):
    value = item.get(key, default)
    return value if isinstance(value, (str, int, float)) and not isinstance(value, bool) else default

def _follower_keys(item):
    """(name, id key or None) for one follow item; name is None if it can't be read."""
    name = _text(item.get('name'))
    for field in FOLLOW_ID_FIELDS:
        user_id = _text(item.get(field))
        if user_id:
            return name, ID_PREFIX + user_id
    return name, None

def handle_follow(data, alert_queue, seen_followers, path=DATA_FILE):
    new, changed, parsed = [], False, False
    for item in message_items(data):
        username, id_key = _follower_keys(item)
        if not username:
            continue
        parsed = True
        keys = {username} | ({id_key} if id_key else set())
        id_note = f" (user {id_key[len(ID_PREFIX):]})" if id_key else             f" (no user ID in payload; fields: {', '.join(sorted(map(str, item)))})"
        if keys & seen_followers:
            if not keys <= seen_followers:
                seen_followers.update(keys)  # e.g. an old name-only entry gets its ID
                changed = True
            print(f"[Handlers] Follow from '{username}' skipped (already seen){id_note}.")
            continue
        print(f"[Handlers] New follower: {username}{id_note}")
        seen_followers.update(keys)
        new.append(username)
        changed = True

    if not parsed:
        print(f"[Handlers] Follow event received but couldn't parse username. Raw: {data}")
        return
    if changed:
        save_followers(seen_followers, path)
    if new:
        alert_queue.put('follow')

def _items_or_unknown(data):
    """Every item, or one empty item so odd payloads still alert (as before)."""
    return message_items(data) or [{}]

def handle_sub(data, alert_queue):
    for item in _items_or_unknown(data):
        print(f"[Handlers] New subscription from: {_field(item, 'name', 'unknown')}")
    alert_queue.put('subscription')

def handle_bits(data, alert_queue):
    for item in _items_or_unknown(data):
        print(f"[Handlers] Bits received from {_field(item, 'name', 'unknown')}: {_field(item, 'amount', '?')}")
    alert_queue.put('bits')

def handle_raid(data, alert_queue):
    for item in _items_or_unknown(data):
        print(f"[Handlers] Raid from {_field(item, 'name', 'unknown')} with {_field(item, 'raiders', '?')} raiders!")
    alert_queue.put('raid')

def handle_donation(data, alert_queue):
    for item in _items_or_unknown(data):
        print(f"[Handlers] Donation from {_field(item, 'name', 'unknown')}: {_field(item, 'amount', '?')} "
              f"{_field(item, 'currency', '')}")
    alert_queue.put('donation')
