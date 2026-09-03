"""
Entry point used on Railway.

Runs both the Telegram bot (long-polling) and the FastAPI web panel
inside the SAME process, so they share one filesystem / SQLite DB /
persistent volume. This is important: Railway volumes are attached
per-service, so if the bot and the web panel ran as two separate
Railway services they would NOT see the same database file.

Locally you can still run them separately with `python main.py` and
`uvicorn webpanel.app:app` if you prefer - this file is only needed
for the combined single-service Railway deployment.
"""
from __future__ import annotations
import asyncio
import logging
import os

import uvicorn

from main import main as run_bot
from webpanel.app import app as webpanel_app

logger = logging.getLogger(__name__)


async def run_webpanel() -> None:
    port = int(os.environ.get("PORT", "8080"))
    config = uvicorn.Config(
        webpanel_app,
        host="0.0.0.0",
        port=port,
        log_level="info",
    )
    server = uvicorn.Server(config)
    logger.info("Starting web panel on 0.0.0.0:%s", port)
    await server.serve()


async def main() -> None:
    await asyncio.gather(
        run_bot(),
        run_webpanel(),
    )


if __name__ == "__main__":
    asyncio.run(main())
