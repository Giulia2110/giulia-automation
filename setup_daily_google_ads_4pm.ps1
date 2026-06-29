$taskName = "GoogleAdsDailySpend4PM"
$workDir = "C:\Users\giuli\GitHub\giulia-automation"
$python = "C:\Users\giuli\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"
$script = "monitor_google_ads_api.py"

$inner = "Set-Location -LiteralPath '$workDir'; & '$python' '$script' check"
$arg = '-NoProfile -ExecutionPolicy Bypass -Command "' + $inner + '"'

$action = New-ScheduledTaskAction -Execute "powershell.exe" -Argument $arg
$trigger = New-ScheduledTaskTrigger -Daily -At 16:00
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries

Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger -Settings $settings -Description "Invia ogni giorno la spesa Google Ads via email" -Force
Write-Output "Task '$taskName' creato/aggiornato."
