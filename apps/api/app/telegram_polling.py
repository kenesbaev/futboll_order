"""Local Telegram long-polling bridge for development.

Telegram cannot deliver webhooks to 127.0.0.1. This process reads updates with
getUpdates and forwards them to the same FastAPI webhook handler used in
production. Production should use Telegram's HTTPS webhook instead.
"""

import asyncio
import logging

import httpx

from app.config import get_settings

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
)
logger = logging.getLogger("stadiongo.telegram")
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)


async def run() -> None:
    settings = get_settings()
    if not settings.telegram_bot_token:
        raise RuntimeError("TELEGRAM_BOT_TOKEN is not configured")

    telegram_api = f"https://api.telegram.org/bot{settings.telegram_bot_token}"
    webhook_url = f"{settings.api_public_url.rstrip('/')}/api/v1/auth/telegram/webhook"
    headers: dict[str, str] = {}
    if settings.telegram_webhook_secret:
        headers["X-Telegram-Bot-Api-Secret-Token"] = settings.telegram_webhook_secret

    offset: int | None = None
    async with httpx.AsyncClient(timeout=httpx.Timeout(35, connect=10)) as client:
        me_response = await client.get(f"{telegram_api}/getMe")
        me_response.raise_for_status()
        username = me_response.json()["result"]["username"]
        logger.info("Polling started for @%s; forwarding to %s", username, webhook_url)

        while True:
            try:
                params: dict[str, str | int] = {
                    "timeout": 25,
                    "allowed_updates": '["message"]',
                }
                if offset is not None:
                    params["offset"] = offset
                response = await client.get(f"{telegram_api}/getUpdates", params=params)
                response.raise_for_status()
                updates = response.json().get("result", [])

                for update in updates:
                    delivery = await client.post(webhook_url, json=update, headers=headers)
                    delivery.raise_for_status()
                    offset = int(update["update_id"]) + 1
            except httpx.ReadTimeout:
                continue
            except httpx.HTTPError as exc:
                logger.warning("Telegram polling HTTP error: %s", type(exc).__name__)
                await asyncio.sleep(2)
            except (KeyError, TypeError, ValueError) as exc:
                logger.warning("Telegram polling payload error: %s", type(exc).__name__)
                await asyncio.sleep(2)


if __name__ == "__main__":
    try:
        asyncio.run(run())
    except KeyboardInterrupt:
        logger.info("Polling stopped")
