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
