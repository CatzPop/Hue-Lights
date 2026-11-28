# Hue Lights – Streamlabs Alerts for Philips Hue

Flashes a Philips Hue room/zone when you get stream alerts through Streamlabs: follows, subs, bits, raids and donations. Each alert type has its own color. Alerts are queued so they never overlap, and repeat follows from the same user are ignored.

## Requirements
- Python 3.8+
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
   - `GROUP_ID`: the Hue room/zone to flash
3. Register with your bridge (one time only): run `python setup_hue.py`, press the button on the bridge, then press Enter. This saves a `.python_hue` key file.
4. Start it:
   ```bash
   python app.py
   ```

## Customizing
In `lights.py`:
- `EFFECTS`: the color for each alert type (Hue `hue` is 0–65535, `sat`/`bri` are 0–254/255)
- `PULSE_COUNT`, `PULSE_DELAY`, `COOLDOWN_DURATION`: how long and how often the lights flash
- `DEFAULT_WHITE`: the state the lights go back to after an alert

## Hosting on Pelican
This repo includes its own Pelican egg (`PLCN_v3` format): [`egg-hue-lights.json`](egg-hue-lights.json).

1. Admin → Eggs → **Import** and choose `egg-hue-lights.json`.
2. Create a server with the **Hue Lights** egg and fill in its variables:
   - **Streamlabs Token**, **Hue Bridge IP**, **Hue Group ID**
   - **Git Repo Address** / **Branch**: leave as-is unless you use your own fork
   - **Auto Update**: `1` pulls the latest code on every restart
3. Register with the bridge: upload an existing `.python_hue`, or run `python setup_hue.py` once.
4. Start the server. It's ready when the console shows `Connected to Streamlabs`.

The install script keeps files that aren't part of the repo (`config.py`, `.python_hue`, `followers.json`), so reinstalling won't wipe them. The server has to be able to reach your Hue bridge on your local network.

## Files you should never commit
`config.py`, `.python_hue` and `followers.json` are gitignored. They contain your token, your bridge key and your follower list.

## License
MIT – see [LICENSE](LICENSE).
