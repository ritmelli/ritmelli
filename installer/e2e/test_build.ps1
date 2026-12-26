# The build that a script of this folder installs: its setup, checked
# against build-info.json, its silent install, the hook a test build needs, and helpers to talk to
# the running app on port 8799. Dot-source it; it dot-sources crossing_photo.ps1.
. "$PSScriptRoot\crossing_photo.ps1"
$Silent = '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART'

# Refuses a PC where Ritmelli is, and gives build-info.json and the path of the setup.
function Get-Build([string]$Build) {
  if ((Test-Path -LiteralPath $Is1) -or (Test-Path -LiteralPath $RitmelliKey) -or (Test-Path "$env:ProgramFiles\Ritmelli*")) {
    throw 'Ritmelli is on this PC: run this on a clean machine'
  }
  Read-Build $Build
}

function Read-Build([string]$Build) {
  $info = Get-Content -LiteralPath (Join-Path $Build 'build-info.json') -Raw | ConvertFrom-Json
  $name = "Ritmelli-$($info.version)-setup.exe"
  $setup = Join-Path $Build $name
  if ((Get-FileHash -LiteralPath $setup).Hash -ne $info.artifacts.$name.sha256) { throw "$name is not the one in build-info.json" }
  $info, $setup
}

# $More: more arguments for the setup, each one quoted as the command line takes it.
function Install([string]$File, [int]$Expected, [string]$Log, [string]$Dir, [string[]]$More = @()) {
  $argv = $Silent + "/LOG=`"$Log`"" + $More
  if ($Dir) { $argv += "/DIR=`"$Dir`"" }
  $p = Start-Process -FilePath $File -ArgumentList $argv -PassThru
  $null = $p.Handle
  if (-not $p.WaitForExit(600000)) { throw "the setup still runs after 10 min: $Log" }
  if ($p.ExitCode -ne $Expected) { Get-Content -LiteralPath $Log -Tail 30; throw "the setup exited with $($p.ExitCode), not $Expected" }
}

function Set-TestHook {
  New-Item -Path $HookKey -Force | Out-Null
  New-ItemProperty -LiteralPath $HookKey -Name Manifesto -Value 'http://127.0.0.1:8765/v0.900.1/manifest.json' | Out-Null
}

# The hook goes with HKLM\SOFTWARE\Ritmelli, and whatever the setup left there.
function Remove-TestHook {
  Remove-Item -LiteralPath $RitmelliKey -Recurse -Force -ErrorAction SilentlyContinue
}

function Get-Listeners([string]$Address) {
  Get-NetTCPConnection -LocalPort 8799 -State Listen -ErrorAction SilentlyContinue | Where-Object { -not $Address -or $_.LocalAddress -eq $Address }
}

function Format-Seconds([double]$Seconds) {
  [string]::Format([Globalization.CultureInfo]::InvariantCulture, '{0:0.##}', [math]::Max(0.1, $Seconds))
}

# The events of the app for $Seconds s (default 3), by the curl.exe of Windows, each with its name and its data.
function Read-Events([string]$Site, [string[]]$More = @(), [double]$Seconds = 3) {
  $out = (Invoke-Tool curl.exe (@('-s', '-N', '-m', (Format-Seconds $Seconds)) + $More + "$Site/api/events")).Out
  foreach ($m in [regex]::Matches($out, '(?m)^event: (\w+)\ndata: (.*)$')) {
    [pscustomobject]@{ Name = $m.Groups[1].Value; Data = $m.Groups[2].Value | ConvertFrom-Json }
  }
}

function Get-Caps([string]$Site, [string[]]$More = @(), [double]$Seconds = 3) {
  (Read-Events $Site $More $Seconds | Where-Object Name -eq 'caps' | Select-Object -First 1).Data
}

function Get-PcState([double]$Seconds = 3) { (Read-Events 'http://127.0.0.1:8799' -Seconds $Seconds | Where-Object Name -eq 'state' | Select-Object -Last 1).Data.state }

function Get-SessionChild { Get-CimInstance Win32_Process -Filter "Name = 'ritmelli.exe'" | Where-Object CommandLine -like '* --session*' }

function Send-Command([string]$Site, [string]$Name, $Body = @{}, [hashtable]$Headers = @{},
  [Microsoft.PowerShell.Commands.WebRequestSession]$Session = [Microsoft.PowerShell.Commands.WebRequestSession]::new(),
  [int]$Timeout = 100) {
  $json = $Body | ConvertTo-Json -Compress
  Invoke-WebRequest "$Site/api/command/$Name" -Method Post -ContentType 'application/json' -Body $json -Headers $Headers -WebSession $Session -TimeoutSec $Timeout -UseBasicParsing
}
