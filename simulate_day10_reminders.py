import json
import asyncio
import datetime as dt
from telegram import Bot, InlineKeyboardButton, InlineKeyboardMarkup
import billing_logic as bl


def load_config():
    with open("config.json", "r", encoding="utf-8") as f:
        return json.load(f)


def build_text(a: bl.Account) -> str:
    return f"[Teste dia 10] {a.nome} - Dia {a.vencimento_dia}\nJa pagou?"


def build_kb(a: bl.Account) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("1) Sim", callback_data=f"yes|{a.nome}"),
            InlineKeyboardButton("2) Adiar 2 Dias", callback_data=f"snooze|{a.nome}"),
            InlineKeyboardButton("3) Não", callback_data=f"no|{a.nome}"),
            InlineKeyboardButton("4) Cancelar Este Mês", callback_data=f"cancel|{a.nome}"),
        ]
    ])


async def main():
    cfg = load_config()
    bot = Bot(token=cfg["token"])
    today = dt.date.today().replace(day=10)
    accounts = bl.get_accounts_to_remind(today=today)
    if not accounts:
        await bot.send_message(chat_id=cfg["chat_id"], text="[Teste dia 10] Nenhuma conta a lembrar.")
        return
    for a in accounts:
        await bot.send_message(chat_id=cfg["chat_id"], text=build_text(a), reply_markup=build_kb(a))
    print(f"Enviadas {len(accounts)} mensagens de teste.")


if __name__ == "__main__":
    asyncio.run(main())
