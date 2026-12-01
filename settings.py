import os

try:
    import config
except ImportError:
    config = None

# Optional settings: name -> (default, type, lowest, highest). Defaults match the original behaviour.
# Colours are Hue hue values (0-65535: 0 red, ~8000 orange, 25500 green, ~45000 blue, ~50000 purple).
OPTIONAL = {
    'COLOR_FOLLOW':       (33000, int, 0, 65535),
    'COLOR_SUBSCRIPTION': (50000, int, 0, 65535),
    'COLOR_BITS':         (45000, int, 0, 65535),
    'COLOR_RAID':         (0,     int, 0, 65535),
    'COLOR_DONATION':     (25500, int, 0, 65535),
    'COLOR_STARTUP':      (8000,  int, 0, 65535),
    'PULSE_COUNT':        (1,     int, 1, 10),
    'COOLDOWN_SECONDS':   (1,     float, 0, 60),
}

# Optional settings with a fixed list of values: name -> (default, allowed)
CHOICES = {
    'FLASH_MODE': ('pulse', ('pulse', 'signaling')),
}

TOKEN_PLACEHOLDER = "PASTE_YOUR_TOKEN_HERE"


def _raw(name):
    """The setting as a stripped string (environment variable first, then config.py), or None if unset or blank."""
    value = os.environ.get(name)
    if value is None or value.strip() == "":
        value = getattr(config, name, None)
    if value is None or str(value).strip() == "":
        return None
    return str(value).strip()


def _missing(name):
    return (f"Missing '{name}'. Set it as an environment variable "
            f"(e.g. a Pelican egg variable) or in config.py.")


def require(name, cast=str):
    """Read a setting from an environment variable, falling back to config.py."""
    value = _raw(name)
    if value is None:
        raise SystemExit(f"[Settings] {_missing(name)}")
    return cast(value)


def _number(name, value, kind, lowest, highest):
    """Parse value as kind within [lowest, highest]. Returns (number, None) or (None, error message)."""
    word = "a whole number" if kind is int else "a number"
    try:
        number = kind(value)
    except ValueError:
        return None, f"'{name}' must be {word} from {lowest} to {highest}, got '{value}'."
    if not lowest <= number <= highest:  # also rejects nan and inf
        return None, f"'{name}' must be from {lowest} to {highest}, got '{value}'."
    return number, None


def optional(name, default, cast=str, lowest=None, highest=None):
    """Like require, but returns default when the setting is unset or blank.
    Numbers (int/float) are range-checked when lowest and highest are given."""
    value = _raw(name)
    if value is None:
        return default
    if cast in (int, float) and lowest is not None and highest is not None:
        number, error = _number(name, value, cast, lowest, highest)
        if error:
            raise SystemExit(f"[Settings] {error}")
        return number
    return cast(value)


def load():
    """Read and check every setting at once. Returns a dict of values; on any problem, exits with one
    line per bad setting (the token's value is never printed)."""
    values, errors = {}, []

    for name in ('STREAMLABS_TOKEN', 'BRIDGE_IP'):
        values[name] = _raw(name)
        if values[name] is None:
            errors.append(_missing(name))
    if values['STREAMLABS_TOKEN'] == TOKEN_PLACEHOLDER:
        errors.append("'STREAMLABS_TOKEN' is still the example placeholder. Paste your Socket API token.")

    group = _raw('GROUP_ID')
    if group is None:
        errors.append(_missing('GROUP_ID'))
    else:
        values['GROUP_ID'], error = _number('GROUP_ID', group, int, 0, 10 ** 6)
        if error:
            errors.append(error)

    for name, (default, kind, lowest, highest) in OPTIONAL.items():
        value = _raw(name)
        if value is None:
            values[name] = default
            continue
        values[name], error = _number(name, value, kind, lowest, highest)
        if error:
            errors.append(error)

    for name, (default, allowed) in CHOICES.items():
        value = _raw(name)
        value = default if value is None else value.lower()
        values[name] = value
        if value not in allowed:
            errors.append(f"'{name}' must be one of {', '.join(allowed)}, got '{value}'.")

    if errors:
        raise SystemExit("\n".join(f"[Settings] {e}" for e in errors))
    return values
