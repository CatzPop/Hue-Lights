import os
import time
import settings
import hue

BRIDGE_IP = settings.require("BRIDGE_IP")

current_folder = os.path.dirname(os.path.abspath(__file__))
HUE_KEY_PATH = os.path.join(current_folder, '.python_hue')

print("==============================================")
print("  Philips Hue Bridge Registration")
print("==============================================")
print(f"Bridge IP: {BRIDGE_IP}")
print(f"Credentials will be saved to: {HUE_KEY_PATH}")
print("")
print(">> Press the button on your Hue bridge NOW,")
print(">> then press Enter to continue...")
input()

print("Attempting to connect to bridge...")
try:
    b = hue.Bridge(BRIDGE_IP, HUE_KEY_PATH)
    b.connect()  # reuses a saved key, otherwise registers and saves one
    print("")
    print("SUCCESS! Bridge registered and credentials saved.")
    print("You can now start the main app normally.")
except Exception as e:
    print(f"FAILED: {e}")
    print("")
    print("Make sure you pressed the button within the last 30 seconds and try again.")
