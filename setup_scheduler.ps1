$ErrorActionPreference = "Stop"

$TaskName = "DailyTodoReminder"
$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$RemindScript = Join-Path $ScriptDir "remind.py"

$PythonW = (Get-Command pythonw.exe -ErrorAction SilentlyContinue).Source
if (-not $PythonW) {
    $Python = (Get-Command python.exe -ErrorAction SilentlyContinue).Source
    if (-not $Python) {
        Write-Error "找不到 pythonw.exe 或 python.exe，請確認 Python 已加入 PATH。"
        exit 1
    }
    $PythonW = $Python
}

$Action = New-ScheduledTaskAction -Execute $PythonW -Argument "`"$RemindScript`" notify" -WorkingDirectory $ScriptDir
$TriggerDaily = New-ScheduledTaskTrigger -Daily -At 09:00
$TriggerLogon = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
$Settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable

Register-ScheduledTask -TaskName $TaskName -Action $Action -Trigger $TriggerDaily, $TriggerLogon -Settings $Settings -User $env:USERNAME -Description "本機行程／待辦／續約到期提醒小工具" -Force -ErrorAction Stop | Out-Null

Write-Host "已成功建立 Windows 排程工作：$TaskName"
Write-Host "觸發時機：每天 09:00 與每次登入時（背景靜默執行）。"
