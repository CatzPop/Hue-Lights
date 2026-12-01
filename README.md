# Hue Lights – Streamlabs Alerts for Philips Hue

Flashes a Philips Hue room/zone when you get stream alerts through Streamlabs: follows, subs, bits, raids and donations. Each alert type has its own color. On startup the lights flash orange once it's connected, so you know it's working. Alerts are queued so they never overlap; a burst of the same alert type (like a gift bomb) flashes once, and repeat follows from the same user are ignored. Resubs flash like new subs. If the lights are off, alerts are skipped so they never wake anyone up.

## Quick start (Pelican panel)
1. **[Download the egg](https://raw.githubusercontent.com/CatzPop/Hue-Lights/main/egg-hue-lights.json)** (right-click → Save link as…).
2. In your panel: **Admin → Eggs → Import**, and pick the file you downloaded.
3. Create a server with the **Hue Lights** egg and fill in your **Streamlabs Token** and **Hue Bridge IP**.
4. Start it and **press the button on your Hue bridge** when the console asks.
5. Set **Hue Group ID** to your room's ID from the list the console shows, then restart.

No files to upload and no coding. Details are in [Hosting on Pelican](#hosting-on-pelican) below.

## Requirements
- Python 3.10+
- A Philips Hue bridge on the same network as the machine running this
- A Streamlabs account (Socket API token)

## Setup
1. Clone and install:
   ```bash
   git clone https://github.com/CatzPop/Hue-Lights.git
   cd Hue-Lights
   pip install -r requirements.txt
   ```
2. Copy `config.example.py` to `config.py` and fill in the values below (or set them as environment variables with the same names):
   - `STREAMLABS_TOKEN`: Streamlabs Dashboard → Settings → API Settings → API Tokens → Socket API Token
   - `BRIDGE_IP`: your Hue bridge's local IP
   - `GROUP_ID`: the Hue room/zone to flash (leave it at `1` if you don't know it yet; the app lists the IDs on startup)
   - Optional: colours, pulse count and cooldown (see [Customizing](#customizing))
3. Start it:
   ```bash
   python app.py
   ```
   On the first run it asks you to **press the button on your Hue bridge** and waits until you do, then saves the key to `.python_hue`. (You can also pair ahead of time with `python setup_hue.py`.)
4. The console lists your rooms/zones with their IDs. If `GROUP_ID` isn't one of them you'll see a warning; set it to the right ID and restart.

## Customizing
Optional settings, set like the others (environment/egg variable or `config.py`). Leave one out or blank to keep its default. The app checks every setting on startup and stops with one line per bad value.

| Setting | Default | Meaning |
|---|---|---|
| `COLOR_FOLLOW` | `33000` | Follow colour |
| `COLOR_SUBSCRIPTION` | `50000` | Sub and resub colour |
| `COLOR_BITS` | `45000` | Bits colour |
| `COLOR_RAID` | `0` | Raid colour |
| `COLOR_DONATION` | `25500` | Donation colour |
| `COLOR_STARTUP` | `8000` | Colour flashed once on startup |
| `PULSE_COUNT` | `1` | Pulses per alert (1–10) |
| `COOLDOWN_SECONDS` | `1` | Pause after each alert (0–60 seconds) |
| `FLASH_MODE` | `pulse` | `pulse` or `signaling`. `signaling` has the bridge flash each light itself (Hue's own timing; the light returns by itself). It falls back to `pulse` if a light doesn't support it or the bridge errors |

Colours are Hue hue values from 0 to 65535: 0 red, 8000 orange, 25500 green, 45000 blue, 50000 purple. After an alert each light goes back to the brightness and colour it had before. The pulse speed is fixed so the bridge doesn't drop commands.

## Hosting on Pelican
This repo includes its own Pelican egg (`PLCN_v3` format): [`egg-hue-lights.json`](egg-hue-lights.json).

1. Admin → Eggs → **Import** and choose `egg-hue-lights.json`.
2. Create a server with the **Hue Lights** egg and fill in its variables:
   - **Streamlabs Token**, **Hue Bridge IP**, **Hue Group ID**
   - Optional: the alert **Colours**, **Pulse Count**, **Cooldown Seconds** and **Flash Mode** (see [Customizing](#customizing))
   - **Git Repo Address** / **Branch**: leave as-is unless you use your own fork
   - **Auto Update**: `1` pulls the latest code on every restart

   If you already imported the egg, import it again to get new variables; the panel doesn't update it on its own.
3. Start the server. On first start the console asks you to **press the button on your Hue bridge** and waits until you do (or upload an existing `.python_hue` to skip this).
4. The console lists your rooms/zones with their IDs. Set **Hue Group ID** to the one you want and restart.
5. It's ready when the console shows `Connected to Streamlabs`.

The install script keeps files that aren't part of the repo (`config.py`, `.python_hue`, `followers.json`), so reinstalling won't wipe them. The server has to be able to reach your Hue bridge on your local network.

## Files you should never commit
`config.py`, `.python_hue` and `followers.json` are gitignored. They contain your token, your bridge key and your follower list.

## License
MIT – see [LICENSE](LICENSE).
