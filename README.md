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
3. Start it:
   ```bash
   python app.py
   ```
   On the first run it asks you to **press the button on your Hue bridge** and waits until you do, then saves the key to `.python_hue`. (You can also pair ahead of time with `python setup_hue.py`.)
4. The console lists your rooms/zones with their IDs. If `GROUP_ID` isn't one of them you'll see a warning; set it to the right ID and restart.

## Customizing
In `lights.py`:
- `EFFECTS`: the color for each alert type (Hue `hue` is 0–65535, `sat`/`bri` are 0–254/255)
- `PULSE_COUNT`, `PULSE_DELAY`, `COOLDOWN_DURATION`: how long and how often the lights flash
- After an alert each light goes back to the brightness and colour it had before (`RESTORE_*` settings)

## Hosting on Pelican
This repo includes its own Pelican egg (`PLCN_v3` format): [`egg-hue-lights.json`](egg-hue-lights.json).

1. Admin → Eggs → **Import** and choose `egg-hue-lights.json`.
2. Create a server with the **Hue Lights** egg and fill in its variables:
   - **Streamlabs Token**, **Hue Bridge IP**, **Hue Group ID**
   - **Git Repo Address** / **Branch**: leave as-is unless you use your own fork
   - **Auto Update**: `1` pulls the latest code on every restart
3. Start the server. On first start the console asks you to **press the button on your Hue bridge** and waits until you do (or upload an existing `.python_hue` to skip this).
4. The console lists your rooms/zones with their IDs. Set **Hue Group ID** to the one you want and restart.
5. It's ready when the console shows `Connected to Streamlabs`.

The install script keeps files that aren't part of the repo (`config.py`, `.python_hue`, `followers.json`), so reinstalling won't wipe them. The server has to be able to reach your Hue bridge on your local network.

## Files you should never commit
`config.py`, `.python_hue` and `followers.json` are gitignored. They contain your token, your bridge key and your follower list.

## License
MIT – see [LICENSE](LICENSE).
