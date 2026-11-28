import json
import os

DATA_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "followers.json")

# -----------------------------------------------------------------------
# Follower persistence
# Loaded once into memory at startup. Written to disk whenever a new
# follower is added so the list survives restarts.
# -----------------------------------------------------------------------

def load_followers():
    if os.path.exists(DATA_FILE):
        try:
            with open(DATA_FILE, "r") as f:
                data = json.load(f)
                if isinstance(data, list):
                    return set(data)
                print("[Handlers] followers.json had unexpected format. Starting fresh.")
        except (json.JSONDecodeError, ValueError) as e:
            print(f"[Handlers] Could not parse followers.json ({e}). Starting fresh.")
    return set()

def save_followers(followers):
    try:
        with open(DATA_FILE, "w") as f:
            json.dump(sorted(list(followers)), f, indent=2)
    except OSError as e:
        print(f"[Handlers] Could not save followers.json: {e}")

# In-memory set, loaded once at startup
seen_followers = load_followers()
print(f"[Handlers] Loaded {len(seen_followers)} known followers.")

# -----------------------------------------------------------------------
# Event handlers
# Each handler receives the raw Streamlabs event dict and the alert queue.
# -----------------------------------------------------------------------

def handle_follow(data, alert_queue):
    try:
        username = data['message'][0].get('name')
    except (KeyError, IndexError, TypeError):
        username = None

    if not username:
        print(f"[Handlers] Follow event received but couldn't parse username. Raw: {data}")
        return

    if username in seen_followers:
        print(f"[Handlers] Follow from '{username}' skipped (already seen).")
        return

    print(f"[Handlers] New follower: {username}")
    seen_followers.add(username)
    save_followers(seen_followers)
    alert_queue.put('follow')

def handle_sub(data, alert_queue):
    try:
        username = data['message'][0].get('name', 'unknown')
    except (KeyError, IndexError, TypeError):
        username = 'unknown'
    print(f"[Handlers] New subscription from: {username}")
    alert_queue.put('subscription')

def handle_bits(data, alert_queue):
    try:
        username = data['message'][0].get('name', 'unknown')
        amount = data['message'][0].get('amount', '?')
    except (KeyError, IndexError, TypeError):
        username, amount = 'unknown', '?'
    print(f"[Handlers] Bits received from {username}: {amount}")
    alert_queue.put('bits')

def handle_raid(data, alert_queue):
    try:
        username = data['message'][0].get('name', 'unknown')
        raiders = data['message'][0].get('raiders', '?')
    except (KeyError, IndexError, TypeError):
        username, raiders = 'unknown', '?'
    print(f"[Handlers] Raid from {username} with {raiders} raiders!")
    alert_queue.put('raid')

def handle_donation(data, alert_queue):
    try:
        username = data['message'][0].get('name', 'unknown')
        amount = data['message'][0].get('amount', '?')
        currency = data['message'][0].get('currency', '')
    except (KeyError, IndexError, TypeError):
        username, amount, currency = 'unknown', '?', ''
    print(f"[Handlers] Donation from {username}: {amount} {currency}")
    alert_queue.put('donation')
