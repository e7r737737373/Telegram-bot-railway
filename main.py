from __future__ import annotations
import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.enums import ParseMode
from aiogram.fsm.storage.memory import MemoryStorage

from config import cfg
from database import init_db
from middlewares.membership import MembershipMiddleware
from handlers import admin, admin_extra, start, wallet, trial, purchase, services
import runtime_config

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)


def _build_bot() -> Bot:
    if cfg.proxy_enabled:
        session = AiohttpSession(proxy=f"socks5://{cfg.proxy_host}:{cfg.proxy_port}")
        logger.info("Using SOCKS5 proxy: %s:%s", cfg.proxy_host, cfg.proxy_port)
    else:
        session = AiohttpSession()
        logger.info("No proxy configured - connecting directly")

    return Bot(
        token=cfg.bot_token,
        session=session,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )


def _build_dispatcher() -> Dispatcher:
    storage = MemoryStorage()
    dp = Dispatcher(storage=storage)
    dp.message.middleware(MembershipMiddleware())
    dp.callback_query.middleware(MembershipMiddleware())
    dp.include_router(admin.router)
    dp.include_router(admin_extra.router)
    dp.include_router(start.router)
    dp.include_router(wallet.router)
    dp.include_router(trial.router)
    dp.include_router(purchase.router)
    dp.include_router(services.router)
    return dp


async def _run_bot_session() -> bool:
    """
    Runs one Bot/Dispatcher instance until it either crashes or the
    web panel changes BOT_TOKEN / proxy settings (the two things that
    can't be hot-patched onto a live aiogram Bot object).

    Returns True if it should be rebuilt and restarted (settings
    changed), False if it stopped for good.
    """
    bot = _build_bot()
    dp = _build_dispatcher()
    snapshot = (cfg.bot_token, cfg.proxy_host, cfg.proxy_port)

    from utils.reminder import reminder_loop
    from utils.payment_reminder import payment_reminder_loop

    reminder_task = asyncio.create_task(reminder_loop(bot))
    payment_task = asyncio.create_task(payment_reminder_loop(bot))
    polling_task = asyncio.create_task(
        dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())
    )

    async def watch_settings() -> None:
        while True:
            await asyncio.sleep(10)
            if (cfg.bot_token, cfg.proxy_host, cfg.proxy_port) != snapshot:
                return

    watch_task = asyncio.create_task(watch_settings())

    try:
        done, _pending = await asyncio.wait(
            {polling_task, watch_task}, return_when=asyncio.FIRST_COMPLETED
        )
        if watch_task in done:
            logger.info("Bot token/proxy changed from web panel - restarting bot session")
            return True
        if polling_task.exception():
            raise polling_task.exception()
        return False
    finally:
        for t in (reminder_task, payment_task, polling_task, watch_task):
            if not t.done():
                t.cancel()
        await asyncio.gather(
            reminder_task, payment_task, polling_task, watch_task,
            return_exceptions=True,
        )
        await bot.session.close()


async def main() -> None:
    await init_db()
    await runtime_config.refresh_once()
    asyncio.create_task(runtime_config.refresh_loop())

    logger.info("Starting bot")
    try:
        while True:
            should_restart = await _run_bot_session()
            if not should_restart:
                break
    finally:
        from services.panel import panel
        await panel.close()


if __name__ == "__main__":
    asyncio.run(main())
