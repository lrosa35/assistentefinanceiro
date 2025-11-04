#!/data/data/com.termux/files/usr/bin/bash
set -euo pipefail

echo "[INFO] Atualizando pacotes"
pkg update -y
pkg install -y python

echo "[INFO] Instalando dependências Python"
pip install --upgrade pip
pip install python-telegram-bot==21.6 schedule openpyxl

CFG="config.json"
if [ ! -f "$CFG" ]; then
  echo "Informe seu token do Telegram Bot:"
  read -r TOKEN
  echo "Informe seu chat_id (número):"
  read -r CHATID
  cat > "$CFG" <<JSON
{
  "token": "${TOKEN}",
  "chat_id": ${CHATID},
  "reminder_times": ["11:00", "20:00"]
}
JSON
  echo "[OK ] config.json criado"
else
  echo "[INFO] config.json já existe; mantendo"
fi

echo "[OK ] Concluído. Para rodar:\n  python bot.py\n  python scheduler.py  # loop contínuo\n  # ou agendar chamadas de: python scheduler.py --now"
