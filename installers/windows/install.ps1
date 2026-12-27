# Installs, repairs or upgrades the Audit Tracker. Start it with Install-Windows.bat.
# It looks at this PC first and adds only what is missing. With -CheckOnly it looks and changes nothing.
param([switch]$Unattended, [switch]$CheckOnly)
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

function Row($name, $text) { Write-Host ('  {0,-14} {1}' -f $name, $text) }
function Get-Checked($url, $file, $sha) {
    foreach ($try in 1..3) {
        try { Invoke-WebRequest $url -OutFile $file -UseBasicParsing } catch { Write-Host "The download did not work: $($_.Exception.Message)" }
        if ((Test-Path $file) -and (Get-FileHash $file -Algorithm SHA256).Hash -eq $sha) { return }
        Remove-Item $file -Force -ErrorAction SilentlyContinue
        Start-Sleep ($try * 3)
    }
    throw "Could not download $url. Nothing was changed. Check the internet connection and the clock of this PC, or use AuditTracker-Setup.exe, which has everything included."
}
function Test-PortFree($port) {
    # Looks at programs that use it, and at ports Windows itself keeps back (Hyper-V and WSL do that)
    if (Get-NetTCPConnection -State Listen -LocalPort $port -ErrorAction SilentlyContinue) { return $false }
    try { $l = New-Object Net.Sockets.TcpListener([Net.IPAddress]::Any, $port); $l.Start(); $l.Stop(); return $true } catch { return $false }
}

$me = New-Object Security.Principal.WindowsPrincipal([Security.Principal.WindowsIdentity]::GetCurrent())
if (-not $me.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) { throw 'Start Install-Windows.bat instead, and choose Yes when Windows asks.' }

try {
    Step 'Checking this PC'
    $os = Get-CimInstance Win32_OperatingSystem
    Row 'System' "$($os.Caption), build $($os.BuildNumber)"
    if (-not [Environment]::Is64BitOperatingSystem) { throw 'This is a 32-bit Windows. A 64-bit one is needed.' }
    if ([Environment]::OSVersion.Version.Major -lt 10) { throw 'Windows 10 or newer is needed.' }
    if (-not (Test-Path (Join-Path $Source 'manage.py'))) { throw 'The program files are missing. Extract the whole ZIP first, then start Install-Windows.bat from the extracted folder.' }
    $memory = [int]($os.TotalVisibleMemorySize / 1024)
    Row 'Memory' $(if ($memory -lt 1800) { "$memory MB. Little for Windows itself, so the PC may be slow" } else { "$memory MB, enough" })
    $free = [int]((Get-PSDrive $env:SystemDrive.TrimEnd(':')).Free / 1MB)
    if ($free -lt 700) { throw "Only $free MB is free on $env:SystemDrive. Free up at least 700 MB." }
    Row 'Disk' "$free MB free, enough"
    $upgrade = Test-Path (Join-Path $Data 'tracker.db')
    $now = (Select-String '^VERSION = "(.+)"' (Join-Path $Source 'app\config.py')).Matches[0].Groups[1].Value
    $oldFile = Join-Path $App 'app\config.py'
    $was = if (Test-Path $oldFile) { (Select-String '^VERSION = "(.+)"' $oldFile).Matches[0].Groups[1].Value } else { '' }
    Row 'Tracker' $(if ($was -and $was -eq $now) { "version $was is installed, will be checked and repaired. Your data is kept" } elseif ($was) { "version $was is installed, will become $now. Your data is kept" } elseif ($upgrade) { 'data from an earlier installation found, it is kept' } else { "not installed yet, version $now will be installed" })
    $have = ''
    if (Test-Path $Python) { try { $have = & $Python -c 'import platform, ssl, sqlite3; print(platform.python_version())' } catch { } }
    $bundle = Join-Path $Source "installers\windows\python.$PyVersion.nupkg"     # the setup file brings it along
    $wheels = Join-Path $Source 'installers\windows\wheels'
    Row 'Python' $(if ($have -eq $PyVersion) { "$have, the tracker's own copy, good" }
        else { "$(if ($have) { "$have is older" } else { 'the tracker needs its own copy' }), $PyVersion will be $(if (Test-Path $bundle) { 'unpacked from this setup' } else { 'downloaded (20 MB)' }). Any other Python on this PC is left alone" })
    Row 'Program parts' $(if (Test-Path $wheels) { 'included in this setup' } else { 'checked during the installation, only missing or older ones are downloaded' })
    $firewall = (Get-Service mpssvc -ErrorAction SilentlyContinue).Status -eq 'Running'
    Row 'Firewall' $(if ($firewall) { 'Windows Firewall, will be opened for the office network' } else { 'Windows Firewall is off or replaced by another program' })
    if ((Get-Service Schedule).Status -ne 'Running') { throw 'The Windows service Task Scheduler is switched off. It is needed to start the tracker with Windows.' }
    Row 'Web server' 'included. XAMPP, IIS or Docker are not needed'
    if ($CheckOnly) { Write-Host "`nOnly checked, nothing was changed."; exit 0 }

    # Downloads come first, while an installed tracker keeps running
    $zip = Join-Path $env:TEMP "audit-tracker-python-$PyVersion.zip"
    if ($have -ne $PyVersion) {
        if (Test-Path $bundle) {
            Copy-Item $bundle $zip -Force
            if ((Get-FileHash $zip -Algorithm SHA256).Hash -ne $PySha256) { Remove-Item $zip; throw 'This setup file is damaged. Nothing was changed. Download it again.' }
        }
        else { Step "Downloading Python $PyVersion (about 20 MB)"; Get-Checked "https://api.nuget.org/v3-flatcontainer/python/$PyVersion/python.$PyVersion.nupkg" $zip $PySha256 }
    }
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
    if ($have -ne $PyVersion) {
        Step "Unpacking Python $PyVersion"
        $unpack = Join-Path $App 'unpack'
        Remove-Item $unpack, $Runtime -Recurse -Force -ErrorAction SilentlyContinue
        Expand-Archive $zip $unpack
        Move-Item (Join-Path $unpack 'tools') $Runtime
        Remove-Item $unpack, $zip -Recurse -Force
    }

    Step 'Installing the tracker'
    # The parts first: pip keeps those that fit, and if a download fails the old program is still complete
    $from = if (Test-Path $wheels) { @('--no-index', '--find-links', $wheels) } else { @() }
    Run $Python -m pip install --disable-pip-version-check --no-warn-script-location --only-binary=:all: --require-hashes -q -r (Join-Path $Source 'requirements.txt') @from
    Remove-Item (Join-Path $App 'app') -Recurse -Force -ErrorAction SilentlyContinue
    Copy-Item (Join-Path $Source 'app') $App -Recurse
    Copy-Item (Join-Path $Source 'manage.py'), (Join-Path $Source 'requirements.txt'), (Join-Path $PSScriptRoot 'tracker.bat') $App -Force
    Run $Python -m compileall -q (Join-Path $App 'app')

    Step 'Protecting the data folder'
    # Only Windows itself, administrators and the tracker's own low-privilege account can open it.
    Run icacls $Data /inheritance:r /grant '*S-1-5-18:(OI)(CI)F' '*S-1-5-32-544:(OI)(CI)F' '*S-1-5-19:(OI)(CI)M' /Q
    Run $Python (Join-Path $App 'manage.py') --data $Data check
    if (-not $upgrade) {
        # A new installation moves to a free port when another program already uses the usual one.
        $file = Join-Path $Data 'config.json'
        $new = Get-Content $file -Raw | ConvertFrom-Json
        if (-not (Test-PortFree $new.port)) {
            $other = 9443, 10443, 18443, 28443 | Where-Object { Test-PortFree $_ } | Select-Object -First 1
            if (-not $other) { throw 'No free port was found for the tracker.' }
            Write-Host "Another program uses port $($new.port), so the tracker uses $other"
            $new.port = $other
        }
        if (-not (Test-PortFree $new.http_redirect_port)) { $new.http_redirect_port = 0 }
        [IO.File]::WriteAllText($file, ($new | ConvertTo-Json))
    }
    $crt = Join-Path $Data 'certificate.crt'
    if (-not (Test-Path $crt)) { Run $Python (Join-Path $App 'manage.py') --data $Data new-certificate }
    try { Import-Certificate -FilePath $crt -CertStoreLocation Cert:\LocalMachine\Root | Out-Null }
    catch { Write-Host 'Windows did not accept the certificate, so the browser will show a warning. The tracker works all the same.' -ForegroundColor Yellow }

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
    try {
        if (-not $firewall) { throw 'Windows Firewall is not running' }
        Get-NetFirewallRule -DisplayName $Task -ErrorAction SilentlyContinue | Remove-NetFirewallRule
        New-NetFirewallRule -DisplayName $Task -Direction Inbound -Action Allow -Protocol TCP -LocalPort $ports -Program $Python -Profile Domain, Private | Out-Null
    }
    catch { Write-Host "The firewall was not changed: $($_.Exception.Message). If other computers cannot connect, allow port $($ports -join ' and ') in your firewall program." -ForegroundColor Yellow }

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
