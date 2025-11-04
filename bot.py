"""
Bot de cobranÃ§a financeira pessoal via Telegram.

Como configurar:
- Instale dependÃªncias: pip install python-telegram-bot==20.7
- Crie o arquivo config.json a partir de config.json.example e preencha:
  {
    "token": "SEU_TOKEN_DO_BOT",
    "chat_id": 123456789,
    "reminder_times": ["11:00", "20:00"]
  }

Como descobrir seu chat_id:
- Rode este bot: python bot.py
- No Telegram, envie /id para o seu bot; ele responde com seu chat_id
  (ou envie qualquer mensagem e veja o log no console se habilitado).

ExecuÃ§Ã£o para receber mensagens e comandos:
- python bot.py

Para apenas disparar lembretes agora (sem receber mensagens), use o scheduler.py
com --now ou agende pelo Agendador de Tarefas do Windows.
"""

import asyncio
import json
import os
import sys
from typing import Dict, Optional

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, Bot
from telegram.ext import ApplicationBuilder, ContextTypes, CommandHandler, MessageHandler, CallbackQueryHandler, ConversationHandler, filters

import billing_logic as bl


CONFIG_PATH = "config.json"


# Controle de instância única (Windows)
_LOCK_HANDLE = None
_LOCK_SOCK = None
_LOCK_MUTEX = None

def _acquire_single_instance_lock(lock_name: str = "bot.lock", port: int = 53923) -> bool:
    """Tenta bloquear um arquivo local para garantir instância única.
    Em Windows usa msvcrt.locking em 1 byte. Mantém o handle aberto no processo.
    Retorna True se o lock for obtido; False se já existir outra instância.
    """
    global _LOCK_HANDLE
    # 0) Mutex do Windows (mais robusto)
    try:
        import ctypes
        from ctypes import wintypes as _wt
        global _LOCK_MUTEX
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        CreateMutexW = kernel32.CreateMutexW
        CreateMutexW.argtypes = [ctypes.c_void_p, _wt.BOOL, _wt.LPCWSTR]
        CreateMutexW.restype = _wt.HANDLE
        _LOCK_MUTEX = CreateMutexW(None, False, "Global\\ASSISTENTE_FINANCEIRO_BOT_MUTEX")
        ERROR_ALREADY_EXISTS = 183
        last_err = ctypes.get_last_error()
        if last_err == ERROR_ALREADY_EXISTS or _LOCK_MUTEX == 0:
            return False
        return True
    except Exception:
        pass

    # 1) Tentativa de lock por socket (porta local fixa)
    try:
        import socket
        global _LOCK_SOCK
        _LOCK_SOCK = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        _LOCK_SOCK.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        _LOCK_SOCK.bind(("127.0.0.1", port))
        _LOCK_SOCK.listen(1)
        # Sucesso: mantemos o socket aberto durante o processo
        return True
    except Exception:
        pass

    # 2) Fallback: lock por arquivo
    try:
        lock_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), lock_name)
        _LOCK_HANDLE = open(lock_path, "a+")
        # Garante pelo menos 1 byte para travar e posiciona no início
        try:
            _LOCK_HANDLE.seek(0)
            if _LOCK_HANDLE.tell() == 0 and _LOCK_HANDLE.read(1) == "":
                _LOCK_HANDLE.write("0")
                _LOCK_HANDLE.flush()
            _LOCK_HANDLE.seek(0)
        except Exception:
            pass
        try:
            import msvcrt  # type: ignore
            msvcrt.locking(_LOCK_HANDLE.fileno(), msvcrt.LK_NBLCK, 1)
            return True
        except Exception:
            return False
    except Exception:
        # Em último caso, não bloqueia (evita travar uso normal)
        return True


def load_config(path: str = CONFIG_PATH) -> dict:
    if not os.path.exists(path):
        raise FileNotFoundError(
            f"Arquivo {path} nÃ£o encontrado. Copie config.json.example para {path} e preencha o token e chat_id."
        )
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


# Mapeia chat_id -> Ãºltimo nome de conta lembrada (para interpretar respostas 1/2/3)
last_prompt_account_by_chat: Dict[int, str] = {}
# Estados de conversa da Agenda
CHOOSING, ADD_NAME, ADD_DAY, ADD_REC, DEL_NAME, DUE_NAME, DUE_DAY, RENAME_OLD, RENAME_NEW, PEND_NAME = range(10)


def _build_reminder_text(a: bl.Account) -> str:
    return f"{a.nome} - Dia {a.vencimento_dia}\\nJ\u00e1 pagou?"


def _build_keyboard_clean(a: bl.Account) -> InlineKeyboardMarkup:
    # Versão com acentuação estável via escapes
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("1) Sim", callback_data=f"yes|{a.nome}"),
            InlineKeyboardButton("2) Adiar 2 Dias", callback_data=f"snooze|{a.nome}"),
            InlineKeyboardButton("3) N\u00e3o", callback_data=f"no|{a.nome}"),
            InlineKeyboardButton("4) Cancelar Este M\u00eas", callback_data=f"cancel|{a.nome}"),
        ]
    ])

def _build_keyboard(a: bl.Account) -> InlineKeyboardMarkup:
    # Usamos callback_data no formato "act|<nome>" (nome curto esperado)
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("1) Sim", callback_data=f"yes|{a.nome}"),
            InlineKeyboardButton("2) Adiar 2 Dias", callback_data=f"snooze|{a.nome}"),
            InlineKeyboardButton("3) Nao£o", callback_data=f"no|{a.nome}"),
            InlineKeyboardButton("4) Cancelar Este Mesªs", callback_data=f"cancel|{a.nome}"),
        ]
    ])


def _parse_account_from_prompt_text(text: str) -> Optional[str]:
    if not text:
        return None
    first_line = text.splitlines()[0].strip()
    # Remove " (NN)" no fim, se existir
    if first_line.endswith(")") and " (" in first_line:
        try:
            base = first_line.rsplit(" (", 1)[0]
            return base.strip()
        except Exception:
            return first_line
    return first_line


async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text(
        "OlÃ¡! Vou te lembrar das contas duas vezes por dia.\n"
        "Comandos: /id ou digite 'agenda' para abrir o menu."
    )


async def cmd_id(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat_id = update.effective_chat.id if update.effective_chat else None
    await update.message.reply_text(f"Seu chat_id: {chat_id}")

async def cmd_start2(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    msg = (
        "Ol\u00e1! Vou te lembrar das contas duas vezes por dia.\n"
        "Comandos: /id ou digite 'agenda' para abrir o menu."
    )
    await update.message.reply_text(msg)


async def cmd_where(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Exibe caminhos reais dos arquivos carregados para diagnosticar instância."""
    try:
        bot_path = os.path.abspath(__file__)
    except Exception:
        bot_path = "(indisponivel)"
    try:
        bl_path = os.path.abspath(getattr(bl, "__file__", "billing_logic.py"))
    except Exception:
        bl_path = "(indisponivel)"
    # Checagem de formato: detecta se a string de status inclui emojis (versao antiga)
    sample = bl.status_summary_clean([
        bl.Account(nome="__teste__", vencimento_dia=1, status_mes="pago", adiar_ate=None)
    ])
    fmt = "EMOJI" if ("✅" in sample or "⚠" in sample or "⛔" in sample) else "ASCII"
    msg = (
        "Arquivos em uso:\n"
        f"- bot.py: {bot_path}\n"
        f"- billing_logic.py: {bl_path}\n"
        f"Formato de status: {fmt}"
    )
    await update.message.reply_text(msg)

async def cmd_restart(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    cfg = load_config()
    auth_id = cfg.get("chat_id")
    if not update.effective_chat or update.effective_chat.id != auth_id:
        if update.message:
            await update.message.reply_text("Acesso negado.")
        return
    if update.message:
        await update.message.reply_text("Reiniciando…")
    await asyncio.sleep(0.5)
    os.execv(sys.executable, [sys.executable, os.path.abspath(__file__)])


async def on_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message:
        return
    text = (update.message.text or "").strip()
    chat_id = update.effective_chat.id if update.effective_chat else None

    # Respostas numÃ©ricas 1/2/3/4
    if text in {"1", "2", "3", "4"}:
        account_name: Optional[str] = None
        # Se for resposta Ã  prÃ³pria mensagem, extrai do texto original
        if update.message.reply_to_message and update.message.reply_to_message.text:
            account_name = _parse_account_from_prompt_text(update.message.reply_to_message.text)
        # Caso contrÃ¡rio, usa o Ãºltimo contexto do chat (melhor esforÃ§o)
        if not account_name and chat_id is not None:
            account_name = last_prompt_account_by_chat.get(chat_id)
        if not account_name:
            await update.message.reply_text(
                "N\u00e3o consegui identificar a conta. Responda usando 'paguei <nome>' ou 'adiar <nome> 2'."
            )
            return
        reply = bl.apply_numeric_for_account(text, account_name)
        await update.message.reply_text(reply)
        return

    # Se o usuario digitar apenas 'status', oferece selecao de modulo
    if text.lower() == "status":
        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton("Status Contas", callback_data="status_faturas")],
            [InlineKeyboardButton("Status Eventos", callback_data="status_agenda")],
        ])
        await update.message.reply_text("Qual status voc\u00ea deseja ver?", reply_markup=kb)
        return

    # Comandos de texto livres (paguei/adiar/status/reset mes)
    reply = bl.apply_command_text(text)
    await update.message.reply_text(reply)


async def on_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.callback_query:
        return
    q = update.callback_query
    data = q.data or ""
    # Atalhos de selecao de status vindos do teclado de "status"
    if data in ("status_faturas", "status_agenda"):
        path_in = "storage_agenda.json" if data == "status_agenda" else "storage.json"
        text = bl.status_summary_clean(bl.load_storage(path_in))
        await q.answer()
        await q.message.reply_text(text)
        return
    # Encaminha callbacks do menu (agenda_/mod_) para o handler da Agenda
    if data.startswith("agenda_") or data.startswith("mod_"):
        await on_agenda_choice(update, context)
        return
    # Formato esperado: "act|<nome>"
    act = None
    name = None
    if "|" in data:
        act, name = data.split("|", 1)
    else:
        act = data
    if not name:
        await q.answer()
        await q.message.reply_text("N\u00e3o consegui identificar a conta na a\u00e7\u00e3o.")
        return
    if act == "yes":
        resp = bl.apply_numeric_for_account("1", name)
    elif act == "snooze":
        resp = bl.apply_numeric_for_account("2", name)
    elif act == "no":
        resp = bl.apply_numeric_for_account("3", name)
    elif act == "cancel":
        resp = bl.apply_numeric_for_account("4", name)
    else:
        resp = "A\u00e7\u00e3o inv\u00e1lida."
    await q.answer()
    await q.message.reply_text(resp)
    if data == "status_faturas":
        text = bl.status_summary_clean(bl.load_storage("storage.json"))
        await q.message.reply_text(text)
        return
    if data == "status_agenda":
        text = bl.status_summary_clean(bl.load_storage("storage_agenda.json"))
        await q.message.reply_text(text)
        return


async def send_reminder_for_account(bot: Bot, chat_id: int, a: bl.Account) -> None:
    text = _build_reminder_text(a)
    await bot.send_message(chat_id=chat_id, text=text, reply_markup=_build_keyboard_clean(a))


async def send_due_reminders_now_async() -> None:
    cfg = load_config()
    token = cfg.get("token")
    chat_id = cfg.get("chat_id")
    if not token or not chat_id:
        raise RuntimeError("Preencha 'token' e 'chat_id' em config.json")
    bot = Bot(token=token)
    accounts = bl.get_accounts_to_remind()
    # Registrar Ãºltimo contexto de conta lembrada em memÃ³ria (melhor esforÃ§o)
    for a in accounts:
        await send_reminder_for_account(bot, chat_id, a)
        try:
            last_prompt_account_by_chat[int(chat_id)] = a.nome
        except Exception:
            pass


def send_due_reminders_now() -> None:
    asyncio.run(send_due_reminders_now_async())


async def agenda_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["module"] = None
    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton("Fatura", callback_data="mod_faturas")],
        [InlineKeyboardButton("Agenda", callback_data="mod_agenda")],
        [InlineKeyboardButton("Fechar", callback_data="agenda_cancel")],
    ])
    if update.message:
        await update.message.reply_text("Escolha uma A\u00e7\u00e3o:", reply_markup=kb)
    else:
        await update.callback_query.message.reply_text("Escolha uma A\u00e7\u00e3o:", reply_markup=kb)
    return CHOOSING

async def on_agenda_choice(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    data = q.data or ""

    if data == "mod_faturas":
        context.user_data["module"] = "faturas"
        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton("Adicionar Conta", callback_data="agenda_add")],
            [InlineKeyboardButton("Excluir Conta", callback_data="agenda_del")],
            [InlineKeyboardButton("Alterar Vencimento", callback_data="agenda_due")],
            [InlineKeyboardButton("Renomear Conta", callback_data="agenda_rename")],
            [InlineKeyboardButton("Voltar p/ Pendente", callback_data="agenda_pending")],
            [InlineKeyboardButton("Status Contas", callback_data="agenda_status")],
            [InlineKeyboardButton("Gerar Excel", callback_data="agenda_excel")],
            [InlineKeyboardButton("Voltar", callback_data="agenda_back")],
            [InlineKeyboardButton("Fechar", callback_data="agenda_cancel")],
        ])
        await q.message.reply_text("Fatura - Escolha uma A\u00e7\u00e3o:", reply_markup=kb)
        return CHOOSING

    if data == "mod_agenda":
        context.user_data["module"] = "agenda"
        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton("Adicionar Evento", callback_data="agenda_add")],
            [InlineKeyboardButton("Excluir Evento", callback_data="agenda_del")],
            [InlineKeyboardButton("Alterar Vencimento", callback_data="agenda_due")],
            [InlineKeyboardButton("Renomear Evento", callback_data="agenda_rename")],
            [InlineKeyboardButton("Voltar p/ Pendente", callback_data="agenda_pending")],
            [InlineKeyboardButton("Status Eventos", callback_data="agenda_status")],
            [InlineKeyboardButton("Gerar Excel", callback_data="agenda_excel")],
            [InlineKeyboardButton("Voltar", callback_data="agenda_back")],
            [InlineKeyboardButton("Fechar", callback_data="agenda_cancel")],
        ])
        await q.message.reply_text("Agenda - Escolha uma A\u00e7\u00e3o:", reply_markup=kb)
        return CHOOSING

    if data == "agenda_status":
        module = context.user_data.get("module") or "faturas"
        path_in = "storage_agenda.json" if module == "agenda" else "storage.json"
        text = bl.status_summary_clean(bl.load_storage(path_in))
        await q.message.reply_text(text)
        return CHOOSING

    if data == "agenda_excel":
        module = context.user_data.get("module") or "faturas"
        path_in = "storage_agenda.json" if module == "agenda" else "storage.json"
        accounts = bl.load_storage(path_in)
        import datetime as _dt
        stamp = _dt.datetime.now().strftime("%Y%m%d_%H%M%S")
        path = bl.generate_excel(accounts, output_path=f"relatorio_{module}_{stamp}.xlsx")
        with open(path, "rb") as f:
            await q.message.reply_document(document=f, filename=os.path.basename(path))
        return CHOOSING

    if data == "agenda_back":
        # volta ao menu principal de modulos
        return await agenda_menu(update, context)

    if data == "agenda_add":
        context.user_data["new_name"] = None
        label = "Evento" if context.user_data.get("module") == "agenda" else "Conta"
        # calcula ultimo dia do mes atual
        import calendar, datetime
        today = datetime.date.today()
        last_day = calendar.monthrange(today.year, today.month)[1]
        await q.message.reply_text(f"Informe o NOME da {label} a adicionar:")
        return ADD_NAME

    if data == "agenda_del":
        label = "Evento" if context.user_data.get("module") == "agenda" else "Conta"
        await q.message.reply_text(f"Informe o NOME da {label} a excluir:")
        return DEL_NAME

    if data == "agenda_due":
        label = "Evento" if context.user_data.get("module") == "agenda" else "Conta"
        await q.message.reply_text(f"Informe o NOME da {label} para alterar o vencimento:")
        return DUE_NAME

    if data == "agenda_rename":
        label = "Evento" if context.user_data.get("module") == "agenda" else "Conta"
        await q.message.reply_text(f"Informe o NOME ATUAL da {label}:")
        return RENAME_OLD

    if data == "agenda_pending":
        label = "Evento" if context.user_data.get("module") == "agenda" else "Conta"
        await q.message.reply_text(f"Informe o NOME da {label} para voltar ao status Pendente:")
        return PEND_NAME

    if data == "agenda_cancel":
        await q.message.reply_text("Agenda fechada.")
        return ConversationHandler.END

    return CHOOSING
    accounts = bl.load_storage()
    resp = bl.add_account(accounts, name, day)
    await update.message.reply_text(resp)
    return CHOOSING


async def on_add_name(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["new_name"] = update.message.text.strip()
    # informa ultimo dia valido do mes
    import calendar, datetime
    today = datetime.date.today()
    last_day = calendar.monthrange(today.year, today.month)[1]
    await update.message.reply_text(f"Informe o DIA de vencimento (1..{last_day}):")
    return ADD_DAY


async def on_add_day(update: Update, context: ContextTypes.DEFAULT_TYPE):
    import calendar, datetime
    raw = update.message.text.strip()
    # aceitar "ultimo dia util do mes" na criacao
    if bl.normalize(raw) == "ultimo dia util do mes":
        today = datetime.date.today()
        last = calendar.monthrange(today.year, today.month)[1]
        d = datetime.date(today.year, today.month, last)
        while d.weekday() >= 5:
            d -= datetime.timedelta(days=1)
        day = d.day
        context.user_data["new_day"] = day
        context.user_data["new_ultimo"] = True
    else:
        try:
            day = int(raw)
        except ValueError:
            await update.message.reply_text("Dia invalido. Digite um numero valido:")
            return ADD_DAY
        today = datetime.date.today()
        last_day = calendar.monthrange(today.year, today.month)[1]
        if not (1 <= day <= last_day):
            await update.message.reply_text(f"Dia invalido. Este mes vai ate {last_day}. Informe 1..{last_day}:")
            return ADD_DAY
        context.user_data["new_day"] = day
        context.user_data["new_ultimo"] = False
    name = context.user_data.get("new_name", "")
    # perguntar recorrencia
    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton("Sim", callback_data="rec_yes"), InlineKeyboardButton("N\u00e3o", callback_data="rec_no")]
    ])
    await update.message.reply_text("Este item e recorrente?", reply_markup=kb)
    return ADD_REC


async def on_add_recurrence(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    data = q.data
    rec = True if data == "rec_yes" else False
    name = context.user_data.get("new_name", "")
    day = context.user_data.get("new_day")
    module = context.user_data.get("module") or "faturas"
    path_in = "storage_agenda.json" if module == "agenda" else "storage.json"
    accounts = bl.load_storage(path_in)
    accounts.append(bl.Account(nome=name, vencimento_dia=int(day), status_mes="pendente", adiar_ate=None, recorrente=rec, ultimo_dia_util=bool(context.user_data.get("new_ultimo", False))))
    bl.save_storage(accounts, path_in)
    await q.message.reply_text(f"Adicionado: {name} - Dia {day} no modulo {module}. Recorrente: {'Sim' if rec else 'Nao'}.")
    return CHOOSING


async def start_add_conta_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["module"] = "faturas"
    await update.message.reply_text("Informe o NOME da Conta a adicionar:")
    return ADD_NAME


async def start_add_evento_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["module"] = "agenda"
    await update.message.reply_text("Informe o NOME da Evento a adicionar:")
    return ADD_NAME


async def on_del_name(update: Update, context: ContextTypes.DEFAULT_TYPE):
    name = update.message.text.strip()
    accounts = bl.load_storage()
    resp = bl.delete_account(accounts, name)
    await update.message.reply_text(resp)
    return CHOOSING


async def on_due_name(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["due_name"] = update.message.text.strip()
    import calendar, datetime
    today = datetime.date.today()
    last_day = calendar.monthrange(today.year, today.month)[1]
    await update.message.reply_text(f"Informe o NOVO dia de vencimento (1..{last_day}) ou escreva \"Ultimo dia util do mes\":")
    return DUE_DAY


async def on_due_day(update: Update, context: ContextTypes.DEFAULT_TYPE):
    import calendar, datetime
    raw = update.message.text.strip()
    if bl.normalize(raw) == "ultimo dia util do mes":
        module = context.user_data.get("module") or "faturas"
        path_in = "storage_agenda.json" if module == "agenda" else "storage.json"
        accounts = bl.load_storage(path_in)
        name = context.user_data.get("due_name", "")
        acc = bl.find_account_by_name(accounts, name)
        if not acc:
            await update.message.reply_text("N\u00e3o encontrei.")
            return CHOOSING
        today = datetime.date.today()
        last = calendar.monthrange(today.year, today.month)[1]
        d = datetime.date(today.year, today.month, last)
        while d.weekday() >= 5:
            d -= datetime.timedelta(days=1)
        acc.vencimento_dia = d.day
        if hasattr(acc, "ultimo_dia_util"):
            acc.ultimo_dia_util = True
        bl.save_storage(accounts, path_in)
        await update.message.reply_text(f"Vencimento atualizado para o ultimo dia util: dia {d.day}.")
        return CHOOSING
    try:
        day = int(raw)
    except ValueError:
        await update.message.reply_text("Dia invalido. Informe um numero valido.")
        return DUE_DAY
    today = datetime.date.today()
    last_day = calendar.monthrange(today.year, today.month)[1]
    if not (1 <= day <= last_day):
        await update.message.reply_text(f"Dia invalido. Este mes vai ate {last_day}. Informe 1..{last_day}:")
        return DUE_DAY
    module = context.user_data.get("module") or "faturas"
    path_in = "storage_agenda.json" if module == "agenda" else "storage.json"
    accounts = bl.load_storage(path_in)
    name = context.user_data.get("due_name", "")
    acc = bl.find_account_by_name(accounts, name)
    if not acc:
        await update.message.reply_text("N\u00e3o encontrei.")
        return CHOOSING
    acc.vencimento_dia = day
    if hasattr(acc, "ultimo_dia_util"):
        acc.ultimo_dia_util = False
    bl.save_storage(accounts, path_in)
    await update.message.reply_text(f"Vencimento atualizado: {acc.nome} - Dia {day}.")
    return CHOOSING


async def on_rename_old(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["old_name"] = update.message.text.strip()
    await update.message.reply_text("Informe o NOVO nome da conta:")
    return RENAME_NEW


async def on_rename_new(update: Update, context: ContextTypes.DEFAULT_TYPE):
    old = context.user_data.get("old_name", "")
    new = update.message.text.strip()
    accounts = bl.load_storage()
    resp = bl.rename_account(accounts, old, new)
    await update.message.reply_text(resp)
    return CHOOSING


async def on_pending_name(update: Update, context: ContextTypes.DEFAULT_TYPE):
    name = update.message.text.strip()
    accounts = bl.load_storage()
    acc = bl.find_account_by_name(accounts, name)
    if not acc:
        await update.message.reply_text("N\u00e3o encontrei.")
        return CHOOSING
    bl.set_pending(acc)
    bl.save_storage(accounts)
    await update.message.reply_text(f"{acc.nome} voltou para Pendente.")
    return CHOOSING

def main() -> None:
    # Garante que só uma instância rode por vez
    if not _acquire_single_instance_lock():
        # Mensagem curta no stdout e encerra
        print("Instancia ja em execucao; encerrando.")
        return
    cfg = load_config()
    token = cfg.get("token")
    if not token:
        raise RuntimeError("Preencha 'token' em config.json")

    app = ApplicationBuilder().token(token).build()

    app.add_handler(CommandHandler("start", cmd_start2))
    app.add_handler(CommandHandler("id", cmd_id))
    app.add_handler(CommandHandler("restart", cmd_restart))
    app.add_handler(CommandHandler("where", cmd_where))
    # 'agenda' é tratado pelo ConversationHandler como entry point
    # Conversa da agenda
    app.add_handler(ConversationHandler(
        entry_points=[
            MessageHandler(filters.Regex(r"(?i)^agenda$"), agenda_menu),
            MessageHandler(filters.Regex(r"(?i)^adicionar conta$"), start_add_conta_text),
            MessageHandler(filters.Regex(r"(?i)^adicionar evento$"), start_add_evento_text),
        ],
        states={
            CHOOSING: [CallbackQueryHandler(on_agenda_choice, pattern=r"^agenda_")],
            ADD_NAME: [MessageHandler(filters.TEXT & ~filters.COMMAND, on_add_name)],
            ADD_DAY: [MessageHandler(filters.TEXT & ~filters.COMMAND, on_add_day)],
            ADD_REC: [CallbackQueryHandler(on_add_recurrence, pattern=r"^rec_")],
            DEL_NAME: [MessageHandler(filters.TEXT & ~filters.COMMAND, on_del_name)],
            DUE_NAME: [MessageHandler(filters.TEXT & ~filters.COMMAND, on_due_name)],
            DUE_DAY: [MessageHandler(filters.TEXT & ~filters.COMMAND, on_due_day)],
            RENAME_OLD: [MessageHandler(filters.TEXT & ~filters.COMMAND, on_rename_old)],
            RENAME_NEW: [MessageHandler(filters.TEXT & ~filters.COMMAND, on_rename_new)],
            PEND_NAME: [MessageHandler(filters.TEXT & ~filters.COMMAND, on_pending_name)],
        },
        fallbacks=[CallbackQueryHandler(agenda_menu, pattern=r"^agenda_cancel$")],
        allow_reentry=True,
    ))
    app.add_handler(CallbackQueryHandler(on_callback))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_text))

    # Inicia polling para receber mensagens e comandos
    app.run_polling(close_loop=False)


if __name__ == "__main__":
    main()














