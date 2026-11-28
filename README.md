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

## Hosting on Pelican / Pterodactyl
Use the generic Python egg:
- Git Repo Address: `https://github.com/CatzPop/Hue-Lights.git`, Branch: `main`
- App py file: `app.py`, Requirements file: `requirements.txt`
- Auto Update: `1` (pulls the latest code on every restart)

Instead of uploading a `config.py`, you can add these as egg variables (Admin → Eggs → your Python egg → Variables). Pelican passes them to the app as environment variables:

| Name | Environment variable | Rules |
|---|---|---|
| Streamlabs Token | `STREAMLABS_TOKEN` | `required\|string` (turn off "Users can view") |
| Hue Bridge IP | `BRIDGE_IP` | `required\|string` |
| Hue Group ID | `GROUP_ID` | `required\|integer` |

Environment variables take priority over `config.py`. Then run `python setup_hue.py` once (or upload an existing `.python_hue`) to register with the bridge. The server has to be able to reach your Hue bridge on your local network.

## Files you should never commit
`config.py`, `.python_hue` and `followers.json` are gitignored. They contain your token, your bridge key and your follower list.

## License
MIT – see [LICENSE](LICENSE).
