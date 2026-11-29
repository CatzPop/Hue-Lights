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
# -----------------------------------------------------------------------

def handle_follow(data, alert_queue, seen_followers, path=DATA_FILE):
    try:
        username = data['message'][0].get('name')
    except (KeyError, IndexError, TypeError, AttributeError):
        username = None

    if not username:
        print(f"[Handlers] Follow event received but couldn't parse username. Raw: {data}")
        return

    if username in seen_followers:
        print(f"[Handlers] Follow from '{username}' skipped (already seen).")
        return

    print(f"[Handlers] New follower: {username}")
    seen_followers.add(username)
    save_followers(seen_followers, path)
    alert_queue.put('follow')

def handle_sub(data, alert_queue):
    try:
        username = data['message'][0].get('name', 'unknown')
    except (KeyError, IndexError, TypeError, AttributeError):
        username = 'unknown'
    print(f"[Handlers] New subscription from: {username}")
    alert_queue.put('subscription')

def handle_bits(data, alert_queue):
    try:
        username = data['message'][0].get('name', 'unknown')
        amount = data['message'][0].get('amount', '?')
    except (KeyError, IndexError, TypeError, AttributeError):
        username, amount = 'unknown', '?'
    print(f"[Handlers] Bits received from {username}: {amount}")
    alert_queue.put('bits')

def handle_raid(data, alert_queue):
    try:
        username = data['message'][0].get('name', 'unknown')
        raiders = data['message'][0].get('raiders', '?')
    except (KeyError, IndexError, TypeError, AttributeError):
        username, raiders = 'unknown', '?'
    print(f"[Handlers] Raid from {username} with {raiders} raiders!")
    alert_queue.put('raid')

def handle_donation(data, alert_queue):
    try:
        username = data['message'][0].get('name', 'unknown')
        amount = data['message'][0].get('amount', '?')
        currency = data['message'][0].get('currency', '')
    except (KeyError, IndexError, TypeError, AttributeError):
        username, amount, currency = 'unknown', '?', ''
    print(f"[Handlers] Donation from {username}: {amount} {currency}")
    alert_queue.put('donation')
