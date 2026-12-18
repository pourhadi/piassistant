"""Load local Homebridge settings and handle the terminal red-alert light."""
import json
import os
import sys
from pathlib import Path
from urllib.parse import quote, urlsplit


class ConfigError(Exception):
    pass


def load_settings():
    path = Path.home() / ".config" / "piassistant" / "homebridge.json"
    try:
        with path.open(encoding="utf-8") as config:
            if os.fstat(config.fileno()).st_mode & 0o077:
                raise ConfigError("Homebridge settings must be private (chmod 600).")
            data = json.load(config)
    except FileNotFoundError:
        raise ConfigError("Homebridge is not configured.") from None
    except (ValueError, OSError):
        raise ConfigError("Homebridge settings could not be read.") from None
    try:
        url, username, password = (data[key] for key in ("url", "username", "password"))
        if not all(isinstance(v, str) and v.strip() for v in (url, username, password)):
            raise ValueError
        url = url.rstrip("/")
        parts = urlsplit(url)
        if (parts.scheme not in ("http", "https") or not parts.hostname
                or parts.username is not None or parts.query or parts.fragment
                or parts.path or any(c.isspace() for c in url)):
            raise ValueError
        _ = parts.port
    except (KeyError, TypeError, ValueError):
        raise ConfigError("Homebridge settings need a valid URL, username, and password.") from None
    return url, username, password


def set_alert_light(http, url, username, password):
    login = http.post(url + "/api/auth/login",
                      json={"username": username, "password": password},
                      timeout=5, allow_redirects=False)
    if login.status_code != 201:
        return False
    token = login.json().get("access_token")
    if not token:
        return False
    options = dict(headers={"Authorization": "Bearer " + token},
                   timeout=5, allow_redirects=False)
    reply = http.get(url + "/api/accessories", **options)
    if reply.status_code != 200:
        return False
    matches = [
        (accessory, service)
        for accessory in reply.json()
        if accessory.get("displayName", "").casefold() == "govee floor lamp"
        for service in accessory.get("services", [])
        if "Lightbulb" in service.get("type", "")
    ]
    if len(matches) != 1:
        return False
    accessory, service = matches[0]
    types = {c["type"] for c in service.get("characteristics", [])}
    if not {"On", "Hue"} <= types:
        return False
    target = url + "/api/accessories/" + quote(accessory["uniqueId"], safe="")
    for name, value in (("On", True), ("Hue", 0)):
        reply = http.put(target, json={"characteristicType": name, "value": value}, **options)
        if reply.status_code != 200:
            return False
    return True


def main():
    try:
        settings = load_settings()
    except ConfigError as error:
        print(error, file=sys.stderr)
        return 2
    try:
        import requests
        if set_alert_light(requests, *settings):
            return 0
    except Exception:
        pass
    # Avoid logging request URLs, headers or bodies.
    print("Homebridge red-alert light could not be confirmed.", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
