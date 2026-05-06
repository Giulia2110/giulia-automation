$ErrorActionPreference = "Stop"

$projectDir = "C:\Users\giuli\GitHub\giulia-automation"
$pythonExe = "C:\Users\giuli\AppData\Local\Programs\Python\Python312\python.exe"
$taskName = "ShopifyPartnerAdsDailyCheck11AM"
$scriptPath = Join-Path $projectDir "monitor_partner_ads.py"
$logPath = Join-Path $projectDir "logs\partner_ads_check.log"

New-Item -ItemType Directory -Path (Join-Path $projectDir "logs") -Force | Out-Null

$taskRun = "`"$pythonExe`" `"$scriptPath`" check >> `"$logPath`" 2>&1"

schtasks /Create /TN $taskName /SC DAILY /ST 11:00 /TR $taskRun /F | Out-Null
Write-Host "Task creato/aggiornato: $taskName (ogni giorno alle 11:00)."
