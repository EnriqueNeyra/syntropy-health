"""
User-editable instance settings persisted in ``app_settings``.

Secrets (client secrets, the password hash) are encrypted before storage.
Environment variables provide first-run defaults for credentials.
"""

from __future__ import annotations

import json
import logging
import re
import secrets
import time
from typing import Any, Callable, Optional
from zoneinfo import ZoneInfo

from app.core import config, security
from app.core.db import db, note_if_free, read

log = logging.getLogger("syntropy.settings")

# Platforms that authenticate via SMART on FHIR. Each has a production and a sandbox client ID: one from Settings or the
# environment (``env`` for production, ``sandbox_env`` for the vendor's sandbox), else Syntropy Health's own
# registration where there is one. Public clients' IDs aren't secret, but those registrations are Syntropy Labs', so only
# its release builds offer them (config.official_build()); a build from the source uses its own.
EHR_PLATFORMS: dict[str, dict[str, Any]] = {
    "epic": {"label": "Epic (MyChart)", "env": "EPIC_CLIENT_ID", "sandbox_env": "EPIC_SANDBOX_CLIENT_ID", "default_mode": "sandbox",
             "default_client_ids": {"sandbox": "280d55bb-e8a2-45b0-8a7b-2e3826ef5e9c",
                                    "production": "eb7944d2-58e9-4805-bae2-8c68fd70cfdf"}},
    # Oracle's Code Console and eCW's healow portal each issue one client ID, for the sandbox and production alike.
    "cerner": {"label": "Oracle Health (Cerner)", "env": "CERNER_CLIENT_ID", "sandbox_env": "CERNER_SANDBOX_CLIENT_ID",
               "default_client_ids": {"sandbox": "bdb450fd-487c-49cd-8ab9-117cc89d55d6",
                                      "production": "bdb450fd-487c-49cd-8ab9-117cc89d55d6"}},
    "athena": {"label": "athenahealth", "env": "ATHENA_CLIENT_ID", "sandbox_env": "ATHENA_SANDBOX_CLIENT_ID",
               "default_client_ids": {"sandbox": "0oa145t7o43Uco1k7298", "production": "0oa14c6ry32JpSFDP298"}},
    "healow": {"label": "eClinicalWorks (healow)", "env": "HEALOW_CLIENT_ID", "sandbox_env": "HEALOW_SANDBOX_CLIENT_ID",
               "default_client_ids": {"sandbox": "_OhOmZAdes002quTJLmoDt6ESQVyUItZvH7WuYuhFWQ",
                                      "production": "_OhOmZAdes002quTJLmoDt6ESQVyUItZvH7WuYuhFWQ"}},
    # Not registered yet: their health systems are listed but can't be connected until a client ID is set.
    "trubridge": {"label": "TruBridge", "env": "TRUBRIDGE_CLIENT_ID", "sandbox_env": "TRUBRIDGE_SANDBOX_CLIENT_ID"},
    "greenway": {"label": "Greenway", "env": "GREENWAY_CLIENT_ID", "sandbox_env": "GREENWAY_SANDBOX_CLIENT_ID"},
    "modmed": {"label": "ModMed", "env": "MODMED_CLIENT_ID", "sandbox_env": "MODMED_SANDBOX_CLIENT_ID"},
    "nextgen": {"label": "NextGen", "env": "NEXTGEN_CLIENT_ID", "sandbox_env": "NEXTGEN_SANDBOX_CLIENT_ID"},
    "practicefusion": {"label": "Practice Fusion", "env": "PRACTICEFUSION_CLIENT_ID",
                       "sandbox_env": "PRACTICEFUSION_SANDBOX_CLIENT_ID"},
    "medhost": {"label": "MEDHOST", "env": "MEDHOST_CLIENT_ID", "sandbox_env": "MEDHOST_SANDBOX_CLIENT_ID"},
    # A public test server: offered only in developer mode.
    "smart-health-it": {"label": "SMART Health IT", "env": "", "sandbox_env": "", "developer_only": True},
}

CONNECTION_MODES = ("simulated", "sandbox", "production")

# Client IDs of the Syntropy apps registered with Oura and WHOOP, offered by release builds only. Their secrets live
# only on the relay worker (see cloudflare-worker/), which performs the code exchange for these IDs. Google Health has
# no Syntropy app yet (its scopes need Google's restricted-scope review), so it needs your own OAuth client.
WEARABLES: dict[str, dict[str, str]] = {
    "oura": {"label": "Oura Ring", "id_env": "OURA_CLIENT_ID", "secret_env": "OURA_CLIENT_SECRET",
             "default_client_id": "386fc575-d55b-431e-acbe-5d1bd8da3036"},
    "whoop": {"label": "WHOOP", "id_env": "WHOOP_CLIENT_ID", "secret_env": "WHOOP_CLIENT_SECRET",
              "default_client_id": "91dbd202-060d-477e-a9b7-3aedd1def98c"},
    "google": {"label": "Google Health", "id_env": "GOOGLE_HEALTH_CLIENT_ID", "secret_env": "GOOGLE_HEALTH_CLIENT_SECRET",
               "default_client_id": ""},
}

SECRET_KEYS = {"auth.password_hash", "tls.key"}


def _is_secret(key: str) -> bool:
    """Encrypted at rest: the password hash, the network door's private key (app.core.tls), OAuth client secrets and AI
    provider API keys."""
    return key in SECRET_KEYS or key.endswith(".client_secret") or key.startswith("ai.key.")

DEFAULTS: dict[str, Any] = {
    "setup.completed": False,
    "people.adult_age": 18,     # when to suggest someone looked after gets their own sign-in (varies by place)
    "developer.mode": False,    # off: health systems connect for real; on: each platform's own mode (simulator, sandbox)
    "auth.required": True,
    "relay.redirect_uri": config.DEFAULT_RELAY_URL,
    "sync.ehr_interval_hours": 24,
    "sync.wearable_interval_hours": 4,
    "display.timezone": None,
    "display.units": None,      # "metric" or "us"; unset follows the browser's region
    "updates.check": True,      # ask GitHub once a day whether a newer release is out
    "updates.auto": False,      # and install it (the Mac and Windows apps, and the Linux installer's timer)
}


def _raw_get(key: str) -> Optional[str]:
    # A read, not a write transaction: settings are read several times on every request, and taking the write lock
    # for each made every request wait behind an iPhone upload or a sync.
    with read() as conn:
        row = conn.execute("SELECT value FROM app_settings WHERE key = ?", (key,)).fetchone()
    return row["value"] if row else None


def stored(key: str) -> bool:
    """Whether anything is kept under ``key``, readable or not (a secret whose key was lost reads as nothing)."""
    return _raw_get(key) is not None


def get(key: str, default: Any = None) -> Any:
    raw = _raw_get(key)
    if raw is None:
        return DEFAULTS.get(key, default)
    value = json.loads(raw)
    if _is_secret(key):
        return security.decrypt_json(value)
    return value


_PUT = ("INSERT INTO app_settings(key, value, updated_at) VALUES (?, ?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at")


def set(key: str, value: Any) -> None:  # noqa: A001 - mirrors dict API
    stored: Any = value
    if value is not None and _is_secret(key):
        stored = security.encrypt_json(value)
    with db() as conn:
        if value is None:
            conn.execute("DELETE FROM app_settings WHERE key = ?", (key,))
        else:
            conn.execute(_PUT, (key, json.dumps(stored), time.time()))


def change(key: str, make: Callable[[Any], Any]) -> Any:
    """What ``make`` turns it into, read and written in one step: two devices changing one list at the same moment both count.
    Not for secrets."""
    with db() as conn:
        row = conn.execute("SELECT value FROM app_settings WHERE key = ?", (key,)).fetchone()
        value = make(json.loads(row["value"]) if row else None)
        conn.execute(_PUT, (key, json.dumps(value), time.time()))
    return value


def note(key: str, value: Any) -> bool:
    """For what the app can do without, and no secret: left out (False) rather than waited for while something else is writing."""
    return note_if_free(_PUT, (key, json.dumps(value), time.time()))


_firsts: dict[str, Any] = {}


def first(key: str, value: Any) -> Any:
    """What ``key`` has, and the first time that's ``value`` from now on. Nobody waits for it to be written: while something else is
    writing it's remembered here, and goes in the next time it's asked for."""
    kept = get(key)
    if kept is None:
        kept = _firsts.setdefault(key, value)
        if note(key, kept):
            _firsts.pop(key, None)
    return kept


def delete_prefix_in(conn: Any, prefix: str) -> None:
    """Removes a key and every key under it (``prefix`` and ``prefix.*``), as part of a transaction."""
    conn.execute("DELETE FROM app_settings WHERE key = ? OR key LIKE ? ESCAPE '\\'",
                 (prefix, prefix.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + ".%"))


def timezone_name() -> str:
    return get("display.timezone") or config.timezone_name()


_unknown_zones: list[str] = []


def zone(name: Optional[str] = None) -> ZoneInfo:
    """The time zone to tell a day by: this one (a person's), else the server's. One this computer doesn't know, such as a
    newer one in a backup from another computer, is said in the log once, and the next in line stands in for it."""
    for one in (name, timezone_name()):
        if not one:
            continue
        try:
            return ZoneInfo(one)
        except (ValueError, OSError, KeyError):      # KeyError: ZoneInfoNotFoundError
            if one not in _unknown_zones:
                _unknown_zones.append(one)
                log.warning("This computer doesn't know the time zone %r: days are told by another one", one)
    return ZoneInfo("UTC")


SERVER_ID = "server.id"
_SERVER_ID_FORM = re.compile(r"^[0-9a-f]{32}$")


def server_id() -> str:
    """Which server this is, for the phone apps to tell it from another one answering at the same address: 32 hex
    characters, made the first time it's asked for. It's kept in the database, so it lasts through restarts and moves
    with a backup restored on another computer, along with the phones' tokens it vouches for."""
    current = get(SERVER_ID)
    if isinstance(current, str) and _SERVER_ID_FORM.match(current):
        return current
    with db() as conn:
        # Two requests asking at once both keep whichever was written first.
        conn.execute("INSERT OR IGNORE INTO app_settings(key, value, updated_at) VALUES (?, ?, ?)",
                     (SERVER_ID, json.dumps(secrets.token_hex(16)), time.time()))
        row = conn.execute("SELECT value FROM app_settings WHERE key = ?", (SERVER_ID,)).fetchone()
        kept = json.loads(row["value"])
        if not (isinstance(kept, str) and _SERVER_ID_FORM.match(kept)):
            kept = secrets.token_hex(16)
            conn.execute("UPDATE app_settings SET value = ?, updated_at = ? WHERE key = ?", (json.dumps(kept), time.time(), SERVER_ID))
    return kept


# ---------------------------------------------------------------------------
# EHR platform configuration
# ---------------------------------------------------------------------------

def developer_mode() -> bool:
    return bool(get("developer.mode"))


def set_developer_mode(on: bool) -> None:
    set("developer.mode", bool(on) or None)


def _client_id(platform: str, mode: str) -> tuple[str, Optional[str]]:
    """The client ID for one mode and where it came from (settings, env, default)."""
    if mode not in ("sandbox", "production"):
        return "", None
    meta = EHR_PLATFORMS[platform]
    env_name = meta["env"] if mode == "production" else meta["sandbox_env"]
    built_in = meta.get("default_client_ids", {}).get(mode, "") if config.official_build() else ""
    for value, source in ((get(f"platform.{platform}.{mode}_client_id"), "settings"),
                          (config.env(env_name) if env_name else "", "env"),
                          (built_in, "default")):
        if value := config.clean_credential(value):
            return value, source
    return "", None


def migrate_client_ids() -> None:
    """Before 1.2, one client ID served every mode; it moves to the mode it was saved for (a built-in ID is dropped).
    Left as it was, a sandbox ID outranked Syntropy's production one and sent health systems a test client."""
    for platform, meta in EHR_PLATFORMS.items():
        legacy = config.clean_credential(get(f"platform.{platform}.client_id"))
        if legacy and legacy not in meta.get("default_client_ids", {}).values():
            slot = "production" if get(f"platform.{platform}.mode") == "production" else "sandbox"
            if not get(f"platform.{platform}.{slot}_client_id"):
                set(f"platform.{platform}.{slot}_client_id", legacy)
        set(f"platform.{platform}.client_id", None)


def platform_config(platform: str, mode: Optional[str] = None) -> dict[str, Any]:
    """The platform's settings; ``mode`` picks the client ID for a mode other than the current one (a reconnect keeps
    its connection's mode). Outside developer mode every platform is in production."""
    meta = EHR_PLATFORMS.get(platform)
    if meta is None:
        raise KeyError(platform)
    developer = developer_mode()
    dev_mode = get(f"platform.{platform}.mode") or meta.get("default_mode", "simulated")
    mode = mode or (dev_mode if developer else "production")
    client_ids = {m: dict(zip(("client_id", "source"), _client_id(platform, m))) for m in ("sandbox", "production")}
    client_id, source = _client_id(platform, mode)
    if platform == "smart-health-it" and mode != "simulated":
        client_id, source = client_id or "syntropy-health", source or "default"
    developer_only = bool(meta.get("developer_only"))
    return {
        "platform": platform,
        "label": meta["label"],
        "mode": mode,
        "developer_mode": developer,
        "developer_mode_setting": dev_mode,
        "client_id": client_id,
        "client_id_source": source,
        "client_ids": client_ids,
        "developer_only": developer_only,
        # Whether choosing one of its health systems can start a sign-in.
        "available": mode == "simulated" or (bool(client_id) and (developer or not developer_only)),
        "production_ready": mode == "production" and bool(client_id),
        # Syntropy Health is registered with this platform, but this build is from the source and can't offer it.
        "needs_release_build": bool(meta.get("default_client_ids", {}).get(mode)) and not config.official_build(),
    }


def set_platform_config(platform: str, mode: Optional[str] = None, sandbox_client_id: Optional[str] = None,
                        production_client_id: Optional[str] = None) -> dict[str, Any]:
    """``mode`` is the platform's mode while developer mode is on."""
    if platform not in EHR_PLATFORMS:
        raise KeyError(platform)
    if mode is not None:
        if mode not in CONNECTION_MODES:
            raise ValueError(f"Unknown mode '{mode}'")
        set(f"platform.{platform}.mode", mode)
    for slot, value in (("sandbox", sandbox_client_id), ("production", production_client_id)):
        if value is not None:
            set(f"platform.{platform}.{slot}_client_id", value.strip() or None)
    return platform_config(platform)


def wearable_credentials(provider: str) -> dict[str, str]:
    meta = WEARABLES[provider]
    client_id = (config.clean_credential(get(f"wearable.{provider}.client_id"))
                 or config.clean_credential(config.env(meta["id_env"]))
                 or (meta["default_client_id"] if config.official_build() else ""))
    secret = config.clean_credential(get(f"wearable.{provider}.client_secret")) or config.clean_credential(config.env(meta["secret_env"]))
    return {"client_id": client_id, "client_secret": secret}


def set_wearable_credentials(provider: str, client_id: Optional[str] = None, client_secret: Optional[str] = None) -> None:
    if provider not in WEARABLES:
        raise KeyError(provider)
    if client_id is not None:
        set(f"wearable.{provider}.client_id", client_id.strip() or None)
    if client_secret is not None:
        set(f"wearable.{provider}.client_secret", client_secret.strip() or None)
