"""
Makes web-panel settings apply to the live bot process without a restart.

The web panel used to write changes to a local .env file and then call
`systemctl restart vpnbot` (see old scripts/vpnbot.service). That only
worked on a VPS with systemd. On Railway there is no systemd and no
persistent .env reload, so those settings silently did nothing.

Now every setting the panel exposes is written straight into the
`bot_settings` SQLite table (the same table the price/referral/trial
toggles already used successfully). This module periodically reads that
table and patches the values directly onto the shared `cfg` object, so
every part of the bot that reads `cfg.xxx` picks up the new value on its
very next use - no restart needed.

The only two settings that genuinely can't be hot-swapped without
recreating the aiogram Bot object are BOT_TOKEN and the SOCKS5 proxy
(they're baked into the Bot's network session). main.py watches for
those two specifically and transparently rebuilds the Bot/Dispatcher
when they change - still without a process restart.
"""
from __future__ import annotations
import asyncio
import logging

import database as db
from config import cfg, _int_list, _parse_inbounds, _parse_cards

logger = logging.getLogger(__name__)

# key in bot_settings -> (attribute on cfg, normalizer)
_STR_KEYS = {
    "panel_url": "panel_url",
    "panel_path": "panel_path",
    "panel_api_token": "panel_api_token",
    "sub_base_url": "sub_base_url",
    "proxy_host": "proxy_host",
    "proxy_port": "proxy_port",
    "required_channel_invite": "required_channel_invite",
    "card_number": "card_number",
    "bot_token": "bot_token",
}
_STRIP_SLASH = {"panel_url", "panel_path", "sub_base_url"}

_INT_KEYS = {
    "required_channel_id": "required_channel_id",
    "log_channel_id": "log_channel_id",
    "inbound_id": "inbound_id",
}


async def refresh_once() -> None:
    for setting_key, attr in _STR_KEYS.items():
        raw = await db.get_setting(setting_key, "")
        if raw == "":
            continue
        if setting_key in _STRIP_SLASH:
            raw = raw.rstrip("/")
        setattr(cfg, attr, raw)

    for setting_key, attr in _INT_KEYS.items():
        raw = await db.get_setting(setting_key, "")
        if raw == "":
            continue
        try:
            setattr(cfg, attr, int(raw))
        except ValueError:
            logger.warning("runtime_config: bad int for %s=%r", setting_key, raw)

    admin_ids_raw = await db.get_setting("admin_ids", "")
    if admin_ids_raw != "":
        cfg.admin_ids = _int_list(admin_ids_raw)

    inbounds_raw = await db.get_setting("inbounds", "")
    if inbounds_raw != "":
        cfg.inbounds = _parse_inbounds(inbounds_raw, str(cfg.inbound_id))

    cards_raw = await db.get_setting("cards", "")
    if cards_raw != "":
        cfg.cards = _parse_cards(cards_raw)


async def refresh_loop(interval: float = 5.0) -> None:
    while True:
        try:
            await refresh_once()
        except Exception:
            logger.exception("runtime_config: refresh failed")
        await asyncio.sleep(interval)
