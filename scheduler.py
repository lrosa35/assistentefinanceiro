"""
Agendador dos lembretes (11:00 e 20:00 por padrão).

Opções de uso:
- Loop contínuo (usa a lib schedule):
    pip install schedule
    python scheduler.py

- Executar lembretes imediatamente (para uso com Agendador de Tarefas do Windows):
    python scheduler.py --now

Para agendar no Windows (Task Scheduler):
- Crie duas tarefas diárias, uma às 11:00 e outra às 20:00,
  chamando o Python com: python scheduler.py --now

Importante: configure seu config.json com token, chat_id e (opcional) reminder_times.
"""

import argparse
import json
import os
import time

import bot as bot_module


CONFIG_PATH = "config.json"


def load_config(path: str = CONFIG_PATH) -> dict:
    if not os.path.exists(path):
        raise FileNotFoundError(
            f"Arquivo {path} não encontrado. Copie config.json.example para {path} e preencha o token e chat_id."
        )
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def run_now() -> None:
    bot_module.send_due_reminders_now()


def run_loop() -> None:
    try:
        import schedule
    except ImportError:
        raise SystemExit(
            "A biblioteca 'schedule' não está instalada. Rode: pip install schedule"
        )

    cfg = load_config()
    times = cfg.get("reminder_times", ["11:00", "20:00"]) or ["11:00", "20:00"]

    for t in times:
        schedule.every().day.at(t).do(run_now)

    print("Agendador iniciado. Lembretes em:", ", ".join(times))
    while True:
        schedule.run_pending()
        time.sleep(1)


def main() -> None:
    parser = argparse.ArgumentParser(description="Scheduler de lembretes")
    parser.add_argument("--now", action="store_true", help="Enviar lembretes imediatamente e sair")
    args = parser.parse_args()

    if args.now:
        run_now()
    else:
        run_loop()


if __name__ == "__main__":
    main()

