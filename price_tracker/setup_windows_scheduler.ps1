<#
.SYNOPSIS
  Windows 11 一鍵安裝／移除「筆電 #2 每日自動追蹤與先導卡編排」排程工作 (v2.8)
.EXAMPLE
  .\setup_windows_scheduler.ps1 -Install -Hour 9
  .\setup_windows_scheduler.ps1 -Install -Hour 9 -Live -InputFile laptops_template.csv -WebhookUrl https://discord.com/api/webhooks/... -WebhookFormat discord
  .\setup_windows_scheduler.ps1 -RunNow
  .\setup_windows_scheduler.ps1 -Uninstall
#>
param(
  [switch]$Install,
  [switch]$Uninstall,
  [switch]$RunNow,
  [switch]$Live,
  [int]$Hour = 9,
  [string]$InputFile = "laptops_template.csv",
  [string]$WebhookUrl = "",
  [ValidateSet("generic", "discord", "telegram")]
  [string]$WebhookFormat = "generic",
  [string]$TelegramChatId = "",
  [string]$TaskName = "Laptop2_Daily_PriceTracker"
)

$ErrorActionPreference = "Stop"
$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$PythonExe = (Get-Command python -ErrorAction SilentlyContinue).Source
if (-not $PythonExe) {
  throw "找不到 python 指令，請確認已安裝 Python 3.12 並加入 PATH。"
}

$RunnerScript = Join-Path $ScriptDir "run_daily_local.py"
$InputPath = Join-Path $ScriptDir $InputFile
$WorkDir = Join-Path $ScriptDir "daily_run"
$LiveFlag = if ($Live) { "--live" } else { "" }
$WebhookFlag = if ($WebhookUrl) { "--webhook-url `"$WebhookUrl`" --webhook-format $WebhookFormat" } else { "" }
$TgFlag = if ($TelegramChatId) { "--telegram-chat-id `"$TelegramChatId`"" } else { "" }
$ArgsStr = "`"$RunnerScript`" -i `"$InputPath`" --work-dir `"$WorkDir`" $LiveFlag $WebhookFlag $TgFlag".Trim()

if ($Uninstall) {
  Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false -ErrorAction SilentlyContinue
  Write-Host "[OK] 已移除排程工作：$TaskName" -ForegroundColor Green
  exit 0
}

if ($Install) {
  $Action = New-ScheduledTaskAction -Execute $PythonExe -Argument $ArgsStr -WorkingDirectory $ScriptDir
  $Trigger = New-ScheduledTaskTrigger -Daily -At ("{0:D2}:00" -f $Hour)
  $Settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
  Register-ScheduledTask -TaskName $TaskName -Action $Action -Trigger $Trigger -Settings $Settings -Force | Out-Null
  Write-Host "[OK] 已安裝每日 $($Hour):00 排程：$TaskName（來源：$InputFile｜模式：$(if ($Live) {'LIVE'} else {'MOCK'})｜通知：$WebhookFormat）" -ForegroundColor Green
}

if ($RunNow) {
  Write-Host "[RUN] 立即執行：$PythonExe $ArgsStr" -ForegroundColor Cyan
  $ExecArgs = @($RunnerScript, "-i", $InputPath, "--work-dir", $WorkDir)
  if ($Live) { $ExecArgs += "--live" }
  if ($WebhookUrl) { $ExecArgs += @("--webhook-url", $WebhookUrl, "--webhook-format", $WebhookFormat) }
  if ($TelegramChatId) { $ExecArgs += @("--telegram-chat-id", $TelegramChatId) }
  & $PythonExe @ExecArgs
  if ($LASTEXITCODE -ne 0) { throw "執行失敗，ExitCode=$LASTEXITCODE" }
  Write-Host "[OK] 執行完成，結果已輸出至 $WorkDir\latest（可開啟 index_live.html）" -ForegroundColor Green
}

if (-not ($Install -or $Uninstall -or $RunNow)) {
  Write-Host "用法：.\setup_windows_scheduler.ps1 [-Install [-Hour 9] [-Live] [-InputFile laptops_template.csv] [-WebhookUrl https://...] [-WebhookFormat discord|telegram]] [-RunNow] [-Uninstall]" -ForegroundColor Yellow
}
