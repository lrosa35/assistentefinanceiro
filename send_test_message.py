import json
import asyncio
from telegram import Bot


def load_config():
    with open("config.json", "r", encoding="utf-8") as f:
        return json.load(f)


async def main():
    cfg = load_config()
    bot = Bot(token=cfg["token"])
    await bot.send_message(chat_id=cfg["chat_id"], text="Teste: bot ativo. Envie /start e status.")
    print("Enviado!")


if __name__ == "__main__":
    asyncio.run(main())

