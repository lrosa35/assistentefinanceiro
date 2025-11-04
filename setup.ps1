param(
  [string]$Token,
  [string]$ChatId,
  [switch]$AutoSchedule
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

function Write-Info($msg) { Write-Host "[INFO] $msg" -ForegroundColor Cyan }
function Write-Ok($msg) { Write-Host "[ OK ] $msg" -ForegroundColor Green }
function Write-Warn($msg) { Write-Host "[WARN] $msg" -ForegroundColor Yellow }

$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $ProjectRoot
Write-Info "Projeto: $ProjectRoot"

if (-not (Test-Path .venv)) {
  Write-Info "Criando venv em .venv"
  python -m venv .venv
} else {
  Write-Info "Venv já existe: .venv"
}

$Py = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $Py)) {
  throw "Python da venv não encontrado em $Py"
}

& $Py -m pip install --upgrade pip
& $Py -m pip install python-telegram-bot==21.6 schedule openpyxl
Write-Ok "Dependências instaladas"

$ConfigPath = Join-Path $ProjectRoot "config.json"
if (-not (Test-Path $ConfigPath)) {
  if (-not $Token) { $Token = Read-Host "Informe seu token do Telegram Bot" }
  if (-not $ChatId) { $ChatId = Read-Host "Informe seu chat_id (número)" }

  $cfg = @{ token = $Token; chat_id = [int64]$ChatId; reminder_times = @('11:00','20:00') }
  $json = $cfg | ConvertTo-Json -Depth 3
  $Utf8NoBom = New-Object System.Text.UTF8Encoding($false)
  [System.IO.File]::WriteAllText($ConfigPath, $json, $Utf8NoBom)
  Write-Ok "config.json criado"
} else {
  Write-Info "config.json já existe; mantendo"
}

if ($AutoSchedule.IsPresent) {
  $Scheduler = Join-Path $ProjectRoot "scheduler.py"
  $Task11 = "AssistenteFinanceiro_11"
  $Task20 = "AssistenteFinanceiro_20"

  function New-ReminderTask {
    param(
      [string]$Name,
      [string]$At
    )
    try {
      if (Get-Command Register-ScheduledTask -ErrorAction SilentlyContinue) {
        $action = New-ScheduledTaskAction -Execute $Py -Argument ('"' + $Scheduler + '" --now') -WorkingDirectory $ProjectRoot
        $trigger = New-ScheduledTaskTrigger -Daily -At $At
        $principal = New-ScheduledTaskPrincipal -UserId $env:UserName -LogonType Interactive -RunLevel Limited
        Register-ScheduledTask -TaskName $Name -Action $action -Trigger $trigger -Principal $principal -Force | Out-Null
      } else {
        # Fallback para schtasks com quoting simples
        $Cmd = '"' + $Py + '" ' + '"' + $Scheduler + '" --now'
        schtasks /Create /F /SC DAILY /ST $At /TN $Name /TR $Cmd | Out-Null
      }
    } catch {
      throw "Falha ao criar tarefa ${Name}: $($_.Exception.Message)"
    }
  }

  Write-Info "Criando tarefa 11:00 ($Task11)"
  New-ReminderTask -Name $Task11 -At "11:00"
  Write-Info "Criando tarefa 20:00 ($Task20)"
  New-ReminderTask -Name $Task20 -At "20:00"
  Write-Ok "Tarefas criadas"
} else {
  Write-Warn "Pulei criação no Agendador. Para criar automaticamente, rode: powershell -ExecutionPolicy Bypass -File setup.ps1 -AutoSchedule"
}

Write-Ok "Setup finalizado. Use: `n  powershell -NoProfile -Command `".venv\\Scripts\\python.exe bot.py`"`n  ou agende: scheduler.py --now"
