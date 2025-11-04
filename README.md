# Assistente Financeiro – Bot de Cobrança (Telegram)

Bot pessoal que roda localmente em Python e envia lembretes 2x por dia via Telegram para confirmar pagamento das suas contas mensais. Estado persistido em `storage.json`.

## Visão Geral
- Lembra às 11:00 e 20:00 (configurável).
- Regras de início:
  - Vencimento <= 10: começa 2 dias antes do vencimento.
  - Vencimento > 10: começa no dia 10.
  - Continua lembrando diariamente depois do vencimento até marcar como pago.
- Respostas rápidas: 1) Sim, 2) Adiar 2 dias, 3) Não.
- Comandos: `status`, `reset mes`, `paguei <nome>`, `adiar <nome> 2`.
  - Gestão de agenda: `agenda`, `adicionar conta <nome> <dia>`, `excluir conta <nome>`, `vencimento <nome> <novo_dia>`, `renomear <nome_atual> <novo_nome>`.
- Reset automático no dia 1 do mês: tudo volta para "pendente" (e limpa adiamentos).

## Requisitos
- Python 3.10+ (testado com 3.13).
- Dependências Python:
  - `python-telegram-bot==20.7`
  - `schedule`

Instale:
```
pip install python-telegram-bot==20.7 schedule
```

## Configuração
1) Copie `config.json.example` para `config.json` e preencha:
```json
{
  "token": "COLOQUE_SEU_TOKEN_AQUI",
  "chat_id": 123456789,
  "reminder_times": ["11:00", "20:00"]
}
```
- `token`: crie um bot com o BotFather e copie o token.
- `chat_id`: seu ID de chat (veja abaixo como obter).

2) Descobrir seu `chat_id`:
- Rode o bot: `python bot.py`.
- No Telegram, envie `/id` ao seu bot. Ele responde com o seu `chat_id`.

## Como Rodar (PC/Windows)
- Receber e responder mensagens/comandos (modo polling):
```
python bot.py
```
- Enviar lembretes automaticamente:
  - Loop contínuo com a biblioteca `schedule`:
    ```
    python scheduler.py
    ```
    O processo permanece rodando e dispara nos horários de `reminder_times`.
  - Agendador de Tarefas do Windows (recomendado):
    1. Abra o Agendador de Tarefas.
    2. Crie duas tarefas diárias: uma às 11:00 e outra às 20:00.
    3. Ação: Iniciar um programa.
       - Programa/script: caminho do `python.exe`.
       - Adicionar argumentos: `scheduler.py --now`
       - Iniciar em: caminho da pasta do projeto.
    4. Marque "Executar estando o usuário conectado ou não" se quiser rodar em background.

## Como Usar
- O bot envia uma mensagem por conta quando estiver pendente e no período de cobrança:
  - Mensagem exemplo: "Aluguel (18)\nJá pagou?\n1) Sim\n2) Adiar 2 dias\n3) Não".
  - Botões inline para 1/2/3 ou responda com o número como **resposta** à mensagem.
- Comandos de texto (a qualquer momento):
  - `status` → resumo de todas as contas.
  - `agenda` → lista completa da agenda (vencimento, regra A/B e início, status/adiamento).
  - `reset mes` → zera tudo para pendente (novo mês).
  - `paguei <nome>` → marca conta como paga (ex.: `paguei nubank`).
  - `adiar <nome> 2` → adia 2 dias (ex.: `adiar aluguel 2`).
  - `adicionar conta <nome> <dia>` → cria nova conta (dia 1..31).
  - `excluir conta <nome>` → remove uma conta.
  - `vencimento <nome> <novo_dia>` → altera o dia de vencimento.
  - `renomear <nome_atual> <novo_nome>` → renomeia a conta.

## Rodar no Celular
- Observação: Não é necessário rodar no celular; rodando no PC você já recebe tudo no Telegram do celular.
- Android (Termux):
  1. Instale o Termux na Play Store/F-Droid.
  2. No Termux:
     ```
     pkg update && pkg install python git
     pip install python-telegram-bot==20.7 schedule
     ```
  3. Copie a pasta do projeto para o Termux (ou `git clone`).
  4. Configure `config.json` (token e chat_id) e rode:
     - `python bot.py` (receber comandos) e/ou
     - `python scheduler.py` (loop contínuo) ou use um automatizador (Tasker) para chamar `python scheduler.py --now` nos horários desejados.
- iOS: Apps como Pyto/Pythonista podem rodar scripts simples, mas instalar libs externas pode ser limitado. Recomendamos manter rodando em PC/servidor doméstico.

## Arquivos
- `bot.py` – integra com Telegram, envia lembretes, lê respostas (1/2/3) e comandos.
- `scheduler.py` – dispara lembretes nos horários configurados; modo `--now` para agendador.
- `billing_logic.py` – regra de cobrança, persistência, comandos de negócio.
- `storage.json` – estado persistente (status e adiamentos).
- `config.json` – token/chat_id/horários (crie a partir de `config.json.example`).

## Dicas e Solução de Problemas
- Sem mensagens chegando:
  - Confirme `token` e `chat_id` no `config.json`.
  - Inicie uma conversa com seu bot no Telegram (clique em "Start").
  - Verifique se o horário do Windows está correto (fuso horário).
- Inline buttons não funcionam? Responda com 1/2/3 como **resposta** à mensagem do lembrete.
- Backup do `storage.json`: faça cópias periódicas se desejar histórico.

## Segurança
- Não compartilhe seu `token`.
- `storage.json` contém apenas estado local (sem senhas/valores). Mantenha-o em local seguro/backup.
