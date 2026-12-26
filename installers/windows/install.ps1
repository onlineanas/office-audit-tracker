# Installs or upgrades the Audit Tracker. Start it with Install-Windows.bat.
param([switch]$Unattended)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

$Source  = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$App     = Join-Path $env:ProgramFiles 'AuditTracker'
$Data    = Join-Path $env:ProgramData 'AuditTracker'
$Runtime = Join-Path $App 'runtime'
$Python  = Join-Path $Runtime 'python.exe'
$Task    = 'Audit Tracker'

# The official Python package from nuget.org, checked against this fingerprint before use.
# It is a private copy: any Python already on this PC is left alone.
$PyVersion = '3.13.17'
$PySha256  = 'DCE409744B088F94C6E37BA41F8100C384C27E029E843237364C602D30D475E5'

function Step($text) { Write-Host "`n==> $text" -ForegroundColor Green }
function Run($exe) {
    # Windows PowerShell treats anything a program writes to stderr as an error, so judge by exit code only.
    $ErrorActionPreference = 'Continue'
    & $exe @args 2>&1 | ForEach-Object { "$_" } | Out-Host
    if ($LASTEXITCODE -ne 0) { throw "$exe failed with code $LASTEXITCODE" }
}

$me = New-Object Security.Principal.WindowsPrincipal([Security.Principal.WindowsIdentity]::GetCurrent())
if (-not $me.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) { throw 'Start Install-Windows.bat instead, and choose Yes when Windows asks.' }
if (-not [Environment]::Is64BitOperatingSystem) { throw 'A 64-bit Windows is needed.' }

try {
    $upgrade = Test-Path (Join-Path $Data 'tracker.db')
    if (Get-ScheduledTask -TaskName $Task -ErrorAction SilentlyContinue) {
        Step 'Stopping the running tracker'
        Disable-ScheduledTask -TaskName $Task | Out-Null
        Stop-ScheduledTask -TaskName $Task
        Get-CimInstance Win32_Process -Filter "Name='python.exe'" | Where-Object { $_.ExecutablePath -eq $Python } |
            ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
        Start-Sleep 2
    }
    if ($upgrade -and (Test-Path $Python)) {
        Step 'Backing up your data before the upgrade'
        Run $Python (Join-Path $App 'manage.py') --data $Data backup
    }

    New-Item -ItemType Directory -Force $App, $Data | Out-Null
    $have = if (Test-Path $Python) { (& $Python -c 'import platform; print(platform.python_version())') } else { '' }
    if ($have -ne $PyVersion) {
        $zip = Join-Path $env:TEMP "audit-tracker-python-$PyVersion.zip"
        $local = Join-Path $Source "installers\windows\python.$PyVersion.nupkg"     # the setup file brings it along
        if (Test-Path $local) { Step "Unpacking the included Python $PyVersion"; Copy-Item $local $zip -Force }
        else { Step "Downloading Python $PyVersion (about 20 MB)"; Invoke-WebRequest "https://api.nuget.org/v3-flatcontainer/python/$PyVersion/python.$PyVersion.nupkg" -OutFile $zip -UseBasicParsing }
        if ((Get-FileHash $zip -Algorithm SHA256).Hash -ne $PySha256) { Remove-Item $zip; throw 'The Python download is damaged or was changed. Nothing was installed. Try again.' }
        $unpack = Join-Path $App 'unpack'
        Remove-Item $unpack, $Runtime -Recurse -Force -ErrorAction SilentlyContinue
        Expand-Archive $zip $unpack
        Move-Item (Join-Path $unpack 'tools') $Runtime
        Remove-Item $unpack, $zip -Recurse -Force
    }

    Step 'Installing the tracker'
    Remove-Item (Join-Path $App 'app') -Recurse -Force -ErrorAction SilentlyContinue
    Copy-Item (Join-Path $Source 'app') $App -Recurse
    Copy-Item (Join-Path $Source 'manage.py'), (Join-Path $Source 'requirements.txt'), (Join-Path $PSScriptRoot 'tracker.bat') $App -Force
    $wheels = Join-Path $Source 'installers\windows\wheels'
    $from = if (Test-Path $wheels) { @('--no-index', '--find-links', $wheels) } else { @() }
    Run $Python -m pip install --disable-pip-version-check --no-warn-script-location --only-binary=:all: --require-hashes -q -r (Join-Path $App 'requirements.txt') @from
    Run $Python -m compileall -q (Join-Path $App 'app')

    Step 'Protecting the data folder'
    # Only Windows itself, administrators and the tracker's own low-privilege account can open it.
    Run icacls $Data /inheritance:r /grant '*S-1-5-18:(OI)(CI)F' '*S-1-5-32-544:(OI)(CI)F' '*S-1-5-19:(OI)(CI)M' /Q
    Run $Python (Join-Path $App 'manage.py') --data $Data check
    if (-not $upgrade) {
        # A new installation moves to a free port when another program already uses the usual one.
        $busy = @(Get-NetTCPConnection -State Listen -ErrorAction SilentlyContinue | ForEach-Object LocalPort)
        $file = Join-Path $Data 'config.json'
        $new = Get-Content $file -Raw | ConvertFrom-Json
        if ($busy -contains $new.port) { $new.port = 9443, 10443, 18443, 28443 | Where-Object { $busy -notcontains $_ } | Select-Object -First 1 }
        if ($busy -contains $new.http_redirect_port) { $new.http_redirect_port = 0 }
        [IO.File]::WriteAllText($file, ($new | ConvertTo-Json))
    }
    $crt = Join-Path $Data 'certificate.crt'
    if (-not (Test-Path $crt)) { Run $Python (Join-Path $App 'manage.py') --data $Data new-certificate }
    Import-Certificate -FilePath $crt -CertStoreLocation Cert:\LocalMachine\Root | Out-Null

    Step 'Setting it to start with Windows'
    $action = New-ScheduledTaskAction -Execute $Python -Argument "`"$(Join-Path $App 'manage.py')`" --data `"$Data`" run" -WorkingDirectory $App
    # The second trigger brings it back within a minute if it ever stops.
    $triggers = @((New-ScheduledTaskTrigger -AtStartup), (New-ScheduledTaskTrigger -Once -At (Get-Date).Date -RepetitionInterval (New-TimeSpan -Minutes 1)))
    $settings = New-ScheduledTaskSettingsSet -ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
    $who = New-ScheduledTaskPrincipal -UserId 'NT AUTHORITY\LOCAL SERVICE' -LogonType ServiceAccount
    Register-ScheduledTask -TaskName $Task -Action $action -Trigger $triggers -Settings $settings -Principal $who -Force | Out-Null

    Step 'Letting office computers connect'
    $cfg = Get-Content (Join-Path $Data 'config.json') -Raw | ConvertFrom-Json
    $ports = @($cfg.port) + @($cfg.http_redirect_port | Where-Object { $_ })
    Get-NetFirewallRule -DisplayName $Task -ErrorAction SilentlyContinue | Remove-NetFirewallRule
    New-NetFirewallRule -DisplayName $Task -Direction Inbound -Action Allow -Protocol TCP -LocalPort $ports -Program $Python -Profile Domain, Private | Out-Null

    $scheme = if ($cfg.https) { 'https' } else { 'http' }
    $url = "${scheme}://$($env:COMPUTERNAME.ToLower()):$($cfg.port)"
    Set-Content (Join-Path ([Environment]::GetFolderPath('CommonDesktopDirectory')) 'Audit Tracker.url') "[InternetShortcut]`r`nURL=$url" -Encoding ASCII

    Step 'Starting'
    Start-ScheduledTask -TaskName $Task
    $ok = $false
    foreach ($i in 1..60) {
        try { $c = New-Object Net.Sockets.TcpClient('127.0.0.1', $cfg.port); $c.Close(); $ok = $true; break } catch { Start-Sleep 1 }
    }
    if (-not $ok) { throw "The tracker did not start. See $Data\logs\app.log" }

    Write-Host "`nReady. Open $url on this PC or any office computer." -ForegroundColor Green
    $first = Join-Path $Data 'FIRST-LOGIN.txt'
    if ((Test-Path $first) -and -not $Unattended) {    # an unattended run is logged, and passwords stay out of logs
        Write-Host ''; Get-Content $first | Select-Object -First 2 | Out-Host; Write-Host "(also in $first until you change it)" }
    if (Get-NetConnectionProfile -ErrorAction SilentlyContinue | Where-Object NetworkCategory -eq 'Public') {
        Write-Host "`nOther computers cannot connect yet: Windows treats this network as Public." -ForegroundColor Yellow
        Write-Host 'Open Settings > Network & internet > your connection, and choose Private network.' -ForegroundColor Yellow
    }
    if (-not $Unattended) { Start-Process $url }
}
catch {
    Write-Host "`nInstallation stopped: $($_.Exception.Message)" -ForegroundColor Red
    if (Get-ScheduledTask -TaskName $Task -ErrorAction SilentlyContinue) { Enable-ScheduledTask -TaskName $Task | Out-Null }
    exit 1
}
