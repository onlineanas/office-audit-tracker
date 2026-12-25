# Removes the program. Your data and backups stay.
$ErrorActionPreference = 'Stop'
$App  = Join-Path $env:ProgramFiles 'AuditTracker'
$Data = Join-Path $env:ProgramData 'AuditTracker'
$Task = 'Audit Tracker'
if (Get-ScheduledTask -TaskName $Task -ErrorAction SilentlyContinue) {
    Disable-ScheduledTask -TaskName $Task | Out-Null
    Stop-ScheduledTask -TaskName $Task
    Unregister-ScheduledTask -TaskName $Task -Confirm:$false
}
Get-CimInstance Win32_Process -Filter "Name='python.exe'" | Where-Object { $_.ExecutablePath -eq (Join-Path $App 'runtime\python.exe') } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
Start-Sleep 2
Get-NetFirewallRule -DisplayName $Task -ErrorAction SilentlyContinue | Remove-NetFirewallRule
$crt = Join-Path $Data 'certificate.crt'
if (Test-Path $crt) {
    $thumb = (New-Object Security.Cryptography.X509Certificates.X509Certificate2($crt)).Thumbprint
    Remove-Item "Cert:\LocalMachine\Root\$thumb" -ErrorAction SilentlyContinue
}
Remove-Item (Join-Path ([Environment]::GetFolderPath('CommonDesktopDirectory')) 'Audit Tracker.url') -ErrorAction SilentlyContinue
if (Test-Path $App) { Remove-Item $App -Recurse -Force }
Write-Host "The program was removed. Your data and backups are still in $Data" -ForegroundColor Green
