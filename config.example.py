# OPTIONAL if you set these as environment variables instead (e.g. Pelican egg variables).
# Environment variables take priority over this file.
#
# Copy this file to config.py and paste your Streamlabs Socket API token below.
# You can find/regenerate it at:
# streamlabs.com/dashboard -> Settings -> API Settings -> Socket API Token

STREAMLABS_TOKEN = "PASTE_YOUR_TOKEN_HERE"

# Local IP address of your Philips Hue bridge.
# Find it in the Hue app (Settings -> My Hue System -> Bridge) or at https://discovery.meethue.com
BRIDGE_IP = "192.168.1.100"

# ID of the Hue room/zone (group) that should flash on alerts.
# List your groups at http://<BRIDGE_IP>/api/<username>/groups (username is in .python_hue)
GROUP_ID = 1

# --- Optional (leave out to keep the defaults shown) ---
# Alert colours as Hue hue values, 0-65535 (0 red, 8000 orange, 25500 green, 45000 blue, 50000 purple).
# COLOR_FOLLOW = 33000
# COLOR_SUBSCRIPTION = 50000   # subs and resubs
# COLOR_BITS = 45000
# COLOR_RAID = 0
# COLOR_DONATION = 25500
# COLOR_STARTUP = 8000         # flashed once on startup
# How many times the lights pulse per alert (1-10)
# PULSE_COUNT = 1
# Pause after each alert before the next one starts, in seconds (0-60)
# COOLDOWN_SECONDS = 1
# "pulse" (default): set the colour, pulse the room, restore each light. "signaling": the bridge flashes each light
# itself (v2 API, Hue's own timing, the light returns by itself). Lights without support use "pulse".
# FLASH_MODE = "pulse"
