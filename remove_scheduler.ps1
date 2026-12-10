$TaskName = "DailyTodoReminder"
if (Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue) {
    Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
    Write-Host "已移除 Windows 排程工作：$TaskName"
} else {
    Write-Host "找不到排程工作：$TaskName"
}
