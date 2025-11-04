import json
import os
import unicodedata
from dataclasses import dataclass
from datetime import date, timedelta, datetime
import calendar
from typing import List, Optional, Tuple, Dict, Any


STORAGE_PATH = "storage.json"


@dataclass
class Account:
    nome: str
    vencimento_dia: int
    status_mes: str  # "pendente" | "pago" | "cancelado"
    adiar_ate: Optional[str]  # YYYY-MM-DD or None
    status_datahora: Optional[str] = None  # ISO datetime for last decisive status (pago/cancelado)
    recorrente: bool = True
    ultimo_dia_util: bool = False

    @staticmethod
    def from_dict(d: Dict[str, Any]) -> "Account":
        return Account(
            nome=d["nome"],
            vencimento_dia=int(d["vencimento_dia"]),
            status_mes=d.get("status_mes", "pendente"),
            adiar_ate=d.get("adiar_ate"),
            status_datahora=d.get("status_datahora"),
            recorrente=bool(d.get("recorrente", True)),
            ultimo_dia_util=bool(d.get("ultimo_dia_util", False)),
        )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "nome": self.nome,
            "vencimento_dia": self.vencimento_dia,
            "status_mes": self.status_mes,
            "adiar_ate": self.adiar_ate,
            "status_datahora": self.status_datahora,
            "recorrente": self.recorrente,
            "ultimo_dia_util": self.ultimo_dia_util,
        }


def _today() -> date:
    return date.today()


def _parse_date(s: Optional[str]) -> Optional[date]:
    if not s:
        return None
    return date.fromisoformat(s)


def _format_date(d: date) -> str:
    return d.isoformat()


def load_storage(path: str = STORAGE_PATH, auto_month_reset: bool = True) -> List[Account]:
    if not os.path.exists(path):
        return []
    with open(path, "r", encoding="utf-8") as f:
        raw = json.load(f)
    accounts = [Account.from_dict(item) for item in raw]
    if auto_month_reset:
        if ensure_month_rollover(accounts, _today()):
            save_storage(accounts, path)
    return accounts


def save_storage(accounts: List[Account], path: str = STORAGE_PATH) -> None:
    with open(path, "w", encoding="utf-8") as f:
        json.dump([a.to_dict() for a in accounts], f, ensure_ascii=False, indent=2)


def ensure_month_rollover(accounts: List[Account], today: date) -> bool:
    """If it is the first day of the month, reset all accounts for the new month.

    Returns True if any change was made (and should be saved).
    """
    if today.day != 1:
        return False
    changed = False
    # Remove itens nao recorrentes no inicio do mes
    keep: List[Account] = []
    for a in accounts:
        if not a.recorrente:
            changed = True
            continue
        keep.append(a)
    # Resetar estados para o novo mes
    for a in keep:
        if a.status_mes != "pendente" or a.adiar_ate is not None or a.status_datahora is not None:
            a.status_mes = "pendente"
            a.adiar_ate = None
            a.status_datahora = None
            changed = True
    # Aplicar lista filtrada
    if len(keep) != len(accounts):
        accounts[:] = keep
        changed = True
    return changed


def normalize(text: str) -> str:
    text = text.lower()
    text = unicodedata.normalize("NFD", text)
    text = "".join(ch for ch in text if unicodedata.category(ch) != "Mn")
    return text


def find_account_by_name(accounts: List[Account], query: str) -> Optional[Account]:
    q = normalize(query)
    # Try exact then substring
    for a in accounts:
        if normalize(a.nome) == q:
            return a
    for a in accounts:
        if q in normalize(a.nome):
            return a
    return None


def _charge_start_day(vencimento_dia: int) -> int:
    if vencimento_dia <= 10:
        return max(1, vencimento_dia - 2)
    return 10


def _last_business_day(year: int, month: int) -> int:
    last = calendar.monthrange(year, month)[1]
    d = date(year, month, last)
    while d.weekday() >= 5:
        d -= timedelta(days=1)
    return d.day


def _effective_due_day(a: Account, ref: date) -> int:
    return _last_business_day(ref.year, ref.month) if a.ultimo_dia_util else a.vencimento_dia


def should_charge(a: Account, today: Optional[date] = None) -> bool:
    if today is None:
        today = _today()
    if a.status_mes in ("pago", "cancelado"):
        return False
    if a.adiar_ate:
        ad = _parse_date(a.adiar_ate)
        if ad and today < ad:
            return False
    start_day = _charge_start_day(_effective_due_day(a, today))
    # Remind every day starting from start_day, including after due date, until paid
    return today.day >= start_day


def _now_iso() -> str:
    return datetime.now().replace(microsecond=0).isoformat()


def mark_paid(a: Account) -> None:
    a.status_mes = "pago"
    a.adiar_ate = None
    a.status_datahora = _now_iso()


def mark_cancelled(a: Account) -> None:
    a.status_mes = "cancelado"
    a.adiar_ate = None
    a.status_datahora = _now_iso()


def snooze(a: Account, days: int = 2, today: Optional[date] = None) -> None:
    if today is None:
        today = _today()
    new_date = today + timedelta(days=days)
    a.adiar_ate = _format_date(new_date)


def keep_reminding(a: Account) -> None:
    # No state change
    return


def get_accounts_to_remind(today: Optional[date] = None, path: str = STORAGE_PATH) -> List[Account]:
    accounts = load_storage(path)
    if today is None:
        today = _today()
    return [a for a in accounts if should_charge(a, today)]


def reset_month(accounts: List[Account]) -> None:
    for a in accounts:
        a.status_mes = "pendente"
        a.adiar_ate = None
        a.status_datahora = None


def set_pending(a: Account) -> None:
    a.status_mes = "pendente"
    a.adiar_ate = None
    a.status_datahora = None


def status_summary_pretty(accounts: List[Account], today: Optional[date] = None) -> str:
    if today is None:
        today = _today()
    lines = []
    for a in accounts:
        header = f"{a.nome} - Dia {a.vencimento_dia}: "
        # Formata data/hora no padrÃƒÂ£o BR: DD/MM/AAAA HH:MM
        def br_datetime(iso_s: Optional[str]) -> Optional[str]:
            if not iso_s:
                return None
            try:
                dt = datetime.fromisoformat(iso_s)
                return dt.strftime("%d/%m/%Y %H:%M")
            except Exception:
                return iso_s

        if a.status_mes == "pago":
            when = br_datetime(a.status_datahora)
            lines.append(header + (f"Pago âœ…Å“â€¦ em {when}" if when else "Pago âœ…Å“â€¦"))
        elif a.status_mes == "cancelado":
            when = br_datetime(a.status_datahora)
            lines.append(header + (f"Cancelado ðŸš«Å¸Å¡Â« em {when}" if when else "Cancelado ðŸš«Å¸Å¡Â«"))
        else:
            suffix = ""
            if a.adiar_ate:
                try:
                    ad = _parse_date(a.adiar_ate)
                    if ad:
                        suffix = f" (Adiado AteƒÂ© {ad.strftime('%d/%m')})"
                except Exception:
                    pass
            lines.append(header + f"Pendente âš ï¸{suffix}")
    return "\n".join(lines) if lines else "Nenhuma conta cadastrada."


def status_summary_clean(accounts: List[Account], today: Optional[date] = None) -> str:
    """Versao estável do status com emojis via escape e datas BR.
    Mantem uma linha por conta para compatibilidade.
    """
    if today is None:
        today = _today()
    out: List[str] = []
    for a in accounts:
        header = f"{a.nome} - Dia {a.vencimento_dia}: "

        def br(iso_s: Optional[str]) -> Optional[str]:
            if not iso_s:
                return None
            try:
                return datetime.fromisoformat(iso_s).strftime("%d/%m/%Y %H:%M")
            except Exception:
                return iso_s

        if a.status_mes == "pago":
            tail = f" em {br(a.status_datahora)}" if br(a.status_datahora) else ""
            out.append(header + f"Pago \u2705{tail}")
        elif a.status_mes == "cancelado":
            tail = f" em {br(a.status_datahora)}" if br(a.status_datahora) else ""
            out.append(header + f"Cancelado \u26D4{tail}")
        else:
            extra = ""
            if a.adiar_ate:
                try:
                    extra = " (Adiado ate " + date.fromisoformat(a.adiar_ate).strftime("%d/%m") + ")"
                except Exception:
                    extra = f" (Adiado ate {a.adiar_ate})"
            out.append(header + f"Pendente \u26A0\ufe0f{extra}")
    return "\n".join(out) if out else "Nenhuma conta cadastrada."


def _rule_and_start(vencimento_dia: int) -> Tuple[str, int]:
    start = _charge_start_day(vencimento_dia)
    rule = "A" if vencimento_dia <= 10 else "B"
    return rule, start


def agenda_summary(accounts: List[Account]) -> str:
    if not accounts:
        return "Nenhuma conta cadastrada. Use 'adicionar conta <nome> <dia>'."
    lines = ["Agenda de Contas:"]
    # Ordena por dia de vencimento, depois nome
    for a in sorted(accounts, key=lambda x: (x.vencimento_dia, normalize(x.nome))):
        rule, start = _rule_and_start(a.vencimento_dia)
        status = "Pago âœ…Å“â€¦" if a.status_mes == "pago" else "Pendente"
        extra = ""
        if a.adiar_ate:
            try:
                ad = _parse_date(a.adiar_ate)
                if ad:
                    extra = f" (Adiado AteƒÂ© {ad.strftime('%d/%m')})"
            except Exception:
                pass
        lines.append(
            f"- {a.nome}: vence dia {a.vencimento_dia} | Regra {rule} (inicia {start}) | {status}{extra}"
        )
    lines.append("")
    lines.append("Dicas de ediÃƒÂ§ÃƒÂ£o:")
    lines.append("- adicionar conta <nome> <dia>")
    lines.append("- excluir conta <nome>")
    lines.append("- vencimento <nome> <novo_dia>")
    lines.append("- renomear <nome_atual> <novo_nome>")
    return "\n".join(lines)


def agenda_summary_clean(accounts: List[Account]) -> str:
    """Resumo da agenda com emojis e acentuação via escapes, evitando caracteres quebrados."""
    if not accounts:
        return "Nenhuma conta cadastrada. Use 'adicionar conta <nome> <dia>'."

    lines: List[str] = ["Agenda de Contas:"]
    for a in sorted(accounts, key=lambda x: (x.vencimento_dia, normalize(x.nome))):
        rule, start = _rule_and_start(a.vencimento_dia)
        status = "Pago \u2705" if a.status_mes == "pago" else ("Cancelado \u26D4" if a.status_mes == "cancelado" else "Pendente \u26A0\ufe0f")
        extra = ""
        if a.adiar_ate:
            try:
                ad = _parse_date(a.adiar_ate)
                if ad:
                    extra = " (Adiado at\u00e9 " + ad.strftime("%d/%m") + ")"
            except Exception:
                pass
        lines.append(
            f"- {a.nome}: vence dia {a.vencimento_dia} | Regra {rule} (inicia {start}) | {status}{extra}"
        )

    lines.append("")
    lines.append("Dicas de edi\u00e7\u00e3o:")
    lines.append("- adicionar conta <nome> <dia>")
    lines.append("- excluir conta <nome>")
    lines.append("- vencimento <nome> <novo_dia>")
    lines.append("- renomear <nome_atual> <novo_nome>")
    return "\n".join(lines)


def add_account(accounts: List[Account], name: str, due_day: int) -> str:
    if not (1 <= due_day <= 31):
        return "Dia de vencimento invÃƒÂ¡lido. Use 1..31."
    if find_account_by_name(accounts, name):
        return "JÃƒÂ¡ existe uma conta com esse nome."
    accounts.append(Account(nome=name, vencimento_dia=due_day, status_mes="pendente", adiar_ate=None))
    save_storage(accounts)
    return f"Ã¢Å¾â€¢ Conta adicionada: {name} (vence dia {due_day})."


def delete_account(accounts: List[Account], name: str) -> str:
    acc = find_account_by_name(accounts, name)
    if not acc:
        return "NÃƒÂ£o encontrei essa conta para excluir."
    accounts.remove(acc)
    save_storage(accounts)
    return f"Ã°Å¸â€”â€˜Ã¯Â¸Â Conta removida: {acc.nome}."


def update_due_day(accounts: List[Account], name: str, due_day: int) -> str:
    if not (1 <= due_day <= 31):
        return "Dia de vencimento invÃƒÂ¡lido. Use 1..31."
    acc = find_account_by_name(accounts, name)
    if not acc:
        return "NÃƒÂ£o encontrei essa conta para atualizar o vencimento."
    acc.vencimento_dia = due_day
    save_storage(accounts)
    return f"Ã¢Å“ÂÃ¯Â¸Â Vencimento atualizado: {acc.nome} agora vence no dia {due_day}."


def rename_account(accounts: List[Account], old_name: str, new_name: str) -> str:
    if not new_name.strip():
        return "Novo nome invÃƒÂ¡lido."
    acc = find_account_by_name(accounts, old_name)
    if not acc:
        return "NÃƒÂ£o encontrei essa conta para renomear."
    if find_account_by_name(accounts, new_name):
        return "JÃƒÂ¡ existe uma conta com esse novo nome."
    old = acc.nome
    acc.nome = new_name.strip()
    save_storage(accounts)
    return f"Ã¢Å“ÂÃ¯Â¸Â Conta renomeada: '{old}' Ã¢â€ â€™ '{acc.nome}'."


def apply_command_text(text: str, path: str = STORAGE_PATH) -> str:
    """Processa comandos de texto: 'paguei X', 'adiar X 2', 'status', 'reset mes'.
    Retorna a mensagem de resposta apropriada.
    """
    t = normalize(text.strip())
    accounts = load_storage(path)

    if t == "status":
        return status_summary_clean(accounts)

    # Sinônimos: "status contas", "status faturas", "status agenda"
    if t in ("status contas", "status faturas", "status de contas", "status das contas"):
        return status_summary_clean(load_storage(STORAGE_PATH))
    if t in ("status agenda", "status da agenda", "status dos eventos"):
        return status_summary_clean(load_storage("storage_agenda.json"))

    if t == "agenda":
        return agenda_summary_clean(accounts)

    if t == "reset mes" or t == "reset mÃƒÂªs":
        reset_month(accounts)
        save_storage(accounts, path)
        return "Ã°Å¸â€â€ž Novo mÃƒÂªs iniciado. Todas as contas voltaram para Pendente."

    if t.startswith("paguei "):
        name = text.strip()[len("paguei ") :].strip()
        acc = find_account_by_name(accounts, name)
        if not acc:
            return "NÃƒÂ£o encontrei essa conta para marcar como paga."
        mark_paid(acc)
        save_storage(accounts, path)
        return f"Ã¢Å“â€¦ {acc.nome} marcado como Pago âœ…ste mÃƒÂªs."

    if t.startswith("adiar "):
        rest = text.strip()[len("adiar ") :].strip()
        # Expect format: "<nome> 2" but we'll ignore the number and always 2
        if rest.endswith(" 2"):
            name = rest[:-2].strip()
        else:
            # If user omitted the 2, still snooze 2
            name = rest
        acc = find_account_by_name(accounts, name)
        if not acc:
            return "NÃƒÂ£o encontrei essa conta para adiar."
        snooze(acc, days=2)
        save_storage(accounts, path)
        return f"Ã¢ÂÂ¸ Vou te lembrar de {acc.nome} de novo em 2 dias."

    if t in ("gerar excel", "gerar planilha", "excel"):
        path_out = generate_excel(accounts)
        return f"Ã°Å¸â€œâ€ž RelatÃƒÂ³rio gerado: {path_out}"

    # CRUD de contas
    if t.startswith("adicionar conta ") or t.startswith("adicionar ") or t.startswith("add "):
        # Formatos aceitos: "adicionar conta <nome> <dia>" | "adicionar <nome> <dia>" | "add <nome> <dia>"
        raw = text.strip()
        for pref in ("adicionar conta ", "adicionar ", "add "):
            if raw.lower().startswith(pref):
                payload = raw[len(pref):].strip()
                break
        else:
            payload = ""
        parts = payload.rsplit(" ", 1)
        if len(parts) != 2:
            return "Uso: adicionar conta <nome> <dia>"
        name, day_s = parts[0].strip(), parts[1].strip()
        try:
            day = int(day_s)
        except ValueError:
            return "Dia invÃƒÂ¡lido. Informe um nÃƒÂºmero de 1 a 31."
        msg = add_account(accounts, name, day)
        return msg

    if t.startswith("excluir conta ") or t.startswith("remover conta ") or t.startswith("deletar conta ") or t.startswith("excluir ") or t.startswith("remover ") or t.startswith("deletar ") or t.startswith("del "):
        raw = text.strip()
        for pref in ("excluir conta ", "remover conta ", "deletar conta ", "excluir ", "remover ", "deletar ", "del "):
            if raw.lower().startswith(pref):
                name = raw[len(pref):].strip()
                break
        else:
            name = ""
        if not name:
            return "Uso: excluir conta <nome>"
        return delete_account(accounts, name)

    if t.startswith("vencimento ") or t.startswith("set "):
        # Formatos: "vencimento <nome> <novo_dia>" | "set <nome> <novo_dia>"
        raw = text.strip()
        for pref in ("vencimento ", "set "):
            if raw.lower().startswith(pref):
                payload = raw[len(pref):].strip()
                break
        else:
            payload = ""
        parts = payload.rsplit(" ", 1)
        if len(parts) != 2:
            return "Uso: vencimento <nome> <novo_dia>"
        name, day_s = parts[0].strip(), parts[1].strip()
        try:
            day = int(day_s)
        except ValueError:
            return "Dia invÃƒÂ¡lido. Informe um nÃƒÂºmero de 1 a 31."
        return update_due_day(accounts, name, day)

    if t.startswith("renomear "):
        # Formato: "renomear <nome_atual> <novo_nome>"
        raw = text.strip()[len("renomear "):].strip()
        parts = raw.split(" ", 1)
        if len(parts) != 2:
            return "Uso: renomear <nome_atual> <novo_nome>"
        old, new = parts[0].strip(), parts[1].strip()
        return rename_account(accounts, old, new)

    return (
        "Comando nÃƒÂ£o reconhecido. Use 'status', 'reset mes',\n"
        "'paguei <nome>', 'adiar <nome> 2', 'agenda',\n"
        "'adicionar conta <nome> <dia>', 'excluir conta <nome>',\n"
        "'vencimento <nome> <novo_dia>', 'renomear <nome_atual> <novo_nome>'."
    )


def apply_numeric_for_account(choice: str, account_name: str, path: str = STORAGE_PATH) -> str:
    accounts = load_storage(path)
    acc = find_account_by_name(accounts, account_name)
    if not acc:
        return "NÃƒÂ£o encontrei a conta referida na mensagem."
    ch = choice.strip()
    if ch == "1":
        mark_paid(acc)
        save_storage(accounts, path)
        return f"Ã¢Å“â€¦ {acc.nome} marcada como paga este mÃƒÂªs. NÃƒÂ£o vou mais lembrar dessa conta atÃƒÂ© o prÃƒÂ³ximo mÃƒÂªs."
    elif ch == "2":
        snooze(acc, days=2)
        save_storage(accounts, path)
        return f"Ã¢ÂÂ¸ Ok. Vou te lembrar de {acc.nome} de novo daqui a 2 dias."
    elif ch == "3":
        # No change
        return "Ã¢Å¡Â  Beleza. Continuo te lembrando dessa conta."
    elif ch == "4":
        mark_cancelled(acc)
        save_storage(accounts, path)
        return f"Ã°Å¸Å¡Â« {acc.nome} cancelada para este mÃƒÂªs. Vou lembrar novamente no prÃƒÂ³ximo mÃƒÂªs."
    else:
        return "Resposta invÃƒÂ¡lida. Use 1, 2 ou 3."


# Excel export
def generate_excel(accounts: List[Account], output_path: str = "relatorio_contas.xlsx") -> str:
    try:
        from openpyxl import Workbook
    except Exception:
        raise RuntimeError("A biblioteca 'openpyxl' nÃƒÂ£o estÃƒÂ¡ instalada. Rode: pip install openpyxl")
    wb = Workbook()
    ws = wb.active
    ws.title = "Contas"
    ws.append(["Nome Conta", "Dia Vencimento", "Data Vencimento", "Status", "Data/Hora Status", "Adiado AteƒÂ©"])
    today = _today()
    year, month = today.year, today.month
    last_day = calendar.monthrange(year, month)[1]
    for a in sorted(accounts, key=lambda x: (x.vencimento_dia, normalize(x.nome))):
        due_day = min(max(1, a.vencimento_dia), last_day)
        due_date = date(year, month, due_day)
        ws.append([
            a.nome,
            a.vencimento_dia,
            due_date.strftime("%d/%m/%Y"),
            a.status_mes,
            a.status_datahora or "",
            a.adiar_ate or "",
        ])
    # Meta
    meta = wb.create_sheet("Meta")
    meta.append(["Gerado Em", datetime.now().replace(microsecond=0).isoformat(sep=" ")])

    wb.save(output_path)
    return output_path




