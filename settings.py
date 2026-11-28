import os

try:
    import config
except ImportError:
    config = None


def require(name, cast=str):
    """Read a setting from an environment variable, falling back to config.py."""
    value = os.environ.get(name)
    if value is None or value.strip() == "":
        value = getattr(config, name, None)
    if value is None or str(value).strip() == "":
        raise SystemExit(f"[Settings] Missing '{name}'. Set it as an environment variable "
                         f"(e.g. a Pelican egg variable) or in config.py.")
    return cast(str(value).strip())
