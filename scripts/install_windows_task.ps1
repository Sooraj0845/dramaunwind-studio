# Registers a zero-cost Windows Task Scheduler job to run the pipeline tick every hour while the PC is on.
param(
    [string]$ProjectDir = "D:\dramaunwind-studio"
)

$PythonExe = Join-Path $ProjectDir ".venv\Scripts\python.exe"
if (-not (Test-Path $PythonExe)) {
    Write-Error "Virtual environment python not found at $PythonExe. Create .venv first."
    exit 1
}

$Action = New-ScheduledTaskAction -Execute $PythonExe -Argument "-m app.scheduler.runner --once" -WorkingDirectory $ProjectDir
$Trigger = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(2) -RepetitionInterval (New-TimeSpan -Hours 1)
$Settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable

Register-ScheduledTask -TaskName "DramaUnwindStudioAutomation" -Action $Action -Trigger $Trigger -Settings $Settings -Description "Zero-budget DramaUnwind Studio YouTube automation runner" -Force
Write-Output "Registered Windows Task 'DramaUnwindStudioAutomation' (runs hourly while PC is powered on)."
