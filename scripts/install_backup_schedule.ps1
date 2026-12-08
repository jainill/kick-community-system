param([int]$Hour = 3, [int]$Minute = 0, [int]$RetentionDays = 0)
$ErrorActionPreference = 'Stop'
if ($Hour -lt 0 -or $Hour -gt 23 -or $Minute -lt 0 -or $Minute -gt 59) { throw 'Invalid local time.' }
if ($RetentionDays -ne 0 -and $RetentionDays -lt 7) { throw 'Retention must be zero or at least seven days.' }
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root '.venv\Scripts\python.exe'
$script = Join-Path $PSScriptRoot 'kcms_database_backup.py'
if (!(Test-Path $python) -or !(Test-Path $script)) { throw 'Project backup utility missing.' }
$action = New-ScheduledTaskAction -Execute $python -Argument ('"' + $script + '" --scheduled --retention-days ' + $RetentionDays) -WorkingDirectory $root
$trigger = New-ScheduledTaskTrigger -Daily -At ([datetime]::Today.AddHours($Hour).AddMinutes($Minute))
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Hours 2)
$principal = New-ScheduledTaskPrincipal -UserId ([System.Security.Principal.WindowsIdentity]::GetCurrent().Name) -LogonType Interactive -RunLevel Limited
Register-ScheduledTask -TaskName 'KCMS-DailyDatabaseBackup' -Action $action -Trigger $trigger -Settings $settings -Principal $principal -Force | Out-Null
Write-Host 'Daily backup task configured (current user must be logged in; PC must be available).'
