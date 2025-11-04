Guia para rodar o bot 24/7 no Android (sem servidor)

Este caminho usa Termux + Termux:Boot para executar seu bot Python no próprio telefone, iniciando automaticamente no boot e mantendo o processo ativo em background.

Por que esta opção?
- É a forma mais simples e confiável para manter um bot de Telegram (long polling) 24/7 no Android sem reescrever tudo em Kotlin/Java.
- Evita os obstáculos de empacotar Python em um APK (que exigem Linux + toolchains e ainda assim sofrem com restrições de execução em background do Android).

Passo a passo

1) Instalar apps (via F‑Droid)
- Instale F‑Droid (https://f-droid.org/).
- Pelo F‑Droid, instale:
  - Termux
  - Termux:Boot
  - Termux:API (opcional, para adquirir wakelock com facilidade)

2) Preparar o Termux
Abra o Termux e rode:

```
pkg update -y && pkg upgrade -y
pkg install -y python git tmux
pip install --upgrade pip
```

3) Trazer o projeto para o telefone
Se o projeto estiver no Git, faça:

```
cd ~
git clone <URL_DO_SEU_REPO> assistente_financeiro
cd assistente_financeiro
```

Se não estiver no Git, copie a pasta para o seu telefone (por USB/adb) e depois, no Termux:

```
cd ~/storage/shared/ASSISTENTE_FINANCEIRO
```

4) Instalar dependências Python

```
pip install -r requirements.txt
```

5) Configurar o bot
Crie o `config.json` (ou edite o existente) com seu token e chat_id.

6) Testar manualmente

```
python bot.py
```

Se o bot responder no Telegram, encerre com Ctrl+C e siga.

7) Executar em background com tmux

```
tmux new -s finbot
# dentro do tmux:
python bot.py
# para destacar da sessão e deixar rodando:
Ctrl+b, depois d
tmux ls   # deve listar a sessão finbot ativa
```

8) Iniciar automaticamente no boot (Termux:Boot)
Crie o script `~/.termux/boot/finbot.sh` com o conteúdo abaixo:

```
#!/data/data/com.termux/files/usr/bin/bash
# Aguarda a inicialização concluir
sleep 10
export HOME="/data/data/com.termux/files/home"
cd "$HOME/assistente_financeiro" 2>/dev/null || cd "$HOME"

# Mantém o aparelho acordado (requer Termux:API)
which termux-wake-lock >/dev/null 2>&1 && termux-wake-lock || true

# Garante uma sessão única tmux chamada finbot
if ! tmux has-session -t finbot 2>/dev/null; then
  tmux new -d -s finbot "python bot.py >> bot.log 2>&1"
fi
```

Depois, conceda permissão de execução:

```
chmod +x ~/.termux/boot/finbot.sh
```

Importante: abra o app “Termux:Boot” pelo menos uma vez após criar o script, para o Android registrar o receiver de boot.

9) Otimizações de bateria
- Nas configurações do Android, desative a otimização de bateria para o Termux e para o Termux:Boot.
- Mantenha o Termux com permissão de execução em background.

10) Logs e manutenção
- Os logs ficam em `bot.log` na pasta do projeto.
- Para entrar na sessão e ver o output em tempo real:

```
tmux attach -t finbot
```

Planos alternativos (APK nativo)
- Kivy/Buildozer: gera APK com Python embutido, mas exige Linux (Ubuntu), Android SDK/NDK e maior esforço. Além disso, para rodar 24/7 é necessário criar um Foreground Service, o que foge do fluxo padrão do Kivy.
- Portar para Kotlin/Java: reescrever a lógica do bot e rodar como serviço nativo com WorkManager/Foreground Service. É o caminho mais “Android puro”, mas é um projeto novo.

Recomendação
Para uso pessoal e simples, Termux + Termux:Boot é a rota mais estável e rápida para colocar seu bot 24/7 no celular, sem servidor externo.

Empacotar como APK (clique para gerar)

Pré‑requisitos (opções):
- Windows + Docker Desktop: use `android/build_android_with_docker.ps1`.
- WSL/Ubuntu (ou Linux nativo): use `android/build_android_wsl.sh`.

Passos gerais:
- Edite `config.json` com o seu token e chat_id antes do build (o token ficará embutido no APK; uso pessoal).
- Rodar build:
  - Windows PowerShell: `./android/build_android_with_docker.ps1`
  - Linux/WSL: `bash android/build_android_wsl.sh`
- O APK gerado fica em `android/bin/` (arquivo `*.apk`).

O que o APK faz:
- App Kivy simples abre e inicia um serviço Python (foreground) com o bot (long‑polling do Telegram).
- O serviço permanece rodando com notificação persistente; é possível usar o app para iniciar/parar o serviço.
- Permissões: `INTERNET`, `FOREGROUND_SERVICE`, `WAKE_LOCK`.

Observações:
- Para iniciar no boot, o caminho mais confiável continua sendo Termux:Boot. Implementar auto‑start no boot dentro de um APK requer ajustes extras no AndroidManifest e um BroadcastReceiver Java. Se quiser, posso estender o projeto com esse receiver.

