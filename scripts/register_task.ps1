# Register a Windows scheduled task that runs GitHub Radar every day.
# Usage:  powershell -ExecutionPolicy Bypass -File scripts\register_task.ps1 [-Time 07:00]
# Remove: Unregister-ScheduledTask -TaskName "GitHub Radar" -Confirm:$false
param([string]$Time = "07:00")

$root = Split-Path -Parent $PSScriptRoot
$exe = Join-Path $root ".venv\Scripts\github-radar.exe"
$logDir = Join-Path $root "logs"
if (-not (Test-Path $exe)) { throw "Not found: $exe. Run: python -m venv .venv; .venv\Scripts\pip install -e ." }
New-Item -ItemType Directory -Force $logDir | Out-Null

# cmd.exe redirection keeps the UTF-8 output as is.
$cmdLine = "/c `"`"$exe`" run >> `"$logDir\radar.log`" 2>&1`""
$action = New-ScheduledTaskAction -Execute "cmd.exe" -Argument $cmdLine -WorkingDirectory $root
$trigger = New-ScheduledTaskTrigger -Daily -At $Time
# StartWhenAvailable: if the computer was off at the set time, run once it is back on.
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -ExecutionTimeLimit (New-TimeSpan -Hours 1) `
    -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries

Register-ScheduledTask -TaskName "GitHub Radar" -Action $action -Trigger $trigger -Settings $settings `
    -Description "Daily GitHub tools report written to $root\reports" -Force | Out-Null
Write-Output "Registered 'GitHub Radar' to run daily at $Time. Reports: $root\reports"
