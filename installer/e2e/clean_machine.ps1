# The setup of a build on a clean machine, as an administrator. It refuses a PC where
# Ritmelli is. For a test build, without the hook, the setup exits with 1 and changes
# nothing; for a release, that check does not apply. With the hook, a folder outside
# Program Files fails the protected folder rule: the setup exits with 7 and changes
# nothing. Then it installs in silence into a folder that is not the default, and
# again over itself, as an update does: it must find that folder alone. The first install
# downloads each file of the voice manifest; the second, over a spoiled voice file and a
# release folder that left the manifest, downloads that file alone and removes that folder.
# With GitHub cut in hosts, a third over the file spoiled again exits with 1 and changes
# neither ritmelli.exe nor a voice file. The uninstaller then takes it all out, and of the
# lines the setups left in its log, each RunOnceId runs once.
# Last, it installs once more with no folder given, without the hook for a release: it must
# go to the default. Then it checks the version that the installed ritmelli.exe --describe
# writes against build-info.json, opens it with no argument on a draft data folder, waits
# for 127.0.0.1:8799, checks caps as pc, voz.dll loaded in the process, and run.log/run.err
# (without a graphics card, the voice changer pedal off), shuts it down through the API,
# and checks that it exited with 0, 127.0.0.1:8799 stopped answering, and no children remain.
# Then it opens the app again on the same draft data folder, waits for its Ritmelli window,
# checks that a second start with no argument exits with 0 and leaves the first listening,
# closes the window, and checks that it exited with 0, 127.0.0.1:8799 stopped answering, and
# no children remain.
# Usage: clean_machine.ps1 -Build <the folder with build-info.json and the setup>
#Requires -RunAsAdministrator
param([Parameter(Mandatory)][string]$Build)
$ErrorActionPreference = 'Stop'
# Get-Build, Install, the test hook, Get-Listeners, Format-Seconds, Get-Caps, Send-Command and, from crossing_photo.ps1,
# Invoke-Tool, Read-State, Compare-State, Get-Busy, Get-WebView2, Invoke-Uninstall and the names v0.7.0 left
. "$PSScriptRoot\test_build.ps1"
$info, $setup = Get-Build $Build
$app = Join-Path $env:ProgramFiles 'Ritmelli-2'
$logs = New-Item -ItemType Directory -Force (Join-Path $env:TEMP 'clean-machine')

# Each file of the voice manifest, named in the output by its release's place in the
# manifest: the tag of a voice holds its id, which goes nowhere but voices.json
$manifest = Get-Content -LiteralPath "$PSScriptRoot\..\..\src\ritmelli\ports\voice_changer\voices.json" -Raw | ConvertFrom-Json
$releases = @($manifest.voice_engine) + @($manifest.voices)
$voiceFiles = @(for ($n = 0; $n -lt $releases.Count; $n++) {
  foreach ($f in $releases[$n].files) {
    $label = if ($n) { "voice $n $($f.name)" } else { "voice engine $($f.name)" }
    [pscustomobject]@{ Label = $label; Path = "$($releases[$n].tag)\$($f.name)"; Sha256 = $f.sha256; Size = $f.size }
  }
})
$spoiled = $voiceFiles | Sort-Object Size | Select-Object -First 1

function Read-Voices {
  $m = [ordered]@{ 'ritmelli.exe' = (Get-FileHash -LiteralPath "$app\ritmelli.exe").Hash }
  foreach ($f in $voiceFiles) {
    $p = Join-Path $app "vozes\$($f.Path)"
    $m[$f.Label] = if (Test-Path -LiteralPath $p) { (Get-FileHash -LiteralPath $p).Hash } else { 'missing' }
  }
  $m
}

# The setup downloaded the voice files $Expected, by their paths, and each voice file has its sha256.
function Test-Voices([string]$Log, [string[]]$Expected, [string]$Who) {
  $read = Read-Voices
  $wrong = @($voiceFiles | Where-Object { $read[$_.Label] -ne $_.Sha256 } | ForEach-Object Label)
  $got = @(Select-String -LiteralPath $Log -Pattern ' voices: downloading (\S+)$' | ForEach-Object { $_.Matches[0].Groups[1].Value })
  if ($wrong -or ((@($got) | Sort-Object) -join '|') -ne ((@($Expected) | Sort-Object) -join '|')) {
    throw "$Who downloaded $($got.Count) voice files, not the $($Expected.Count) missing, or left without their sha256: $($wrong -join '; ')"
  }
  $mb = [math]::Round((@($voiceFiles | Where-Object { $_.Path -in $got }) | Measure-Object Size -Sum).Sum / 1e6)
  "$Who downloaded $($got.Count) voice files, $mb MB, and each has its sha256:"
  foreach ($f in $voiceFiles) { "  $($f.Label): $($read[$f.Label])" }
}

# Clock-measured wait with a final try at the deadline and no sleep after it; passes the seconds left to $Done.
function Wait-Deadline([int]$Seconds, [scriptblock]$Done) {
  $deadline = (Get-Date).AddSeconds($Seconds)
  while ($true) {
    $result = & $Done ([math]::Max(0.0, ($deadline - (Get-Date)).TotalSeconds))
    if ($result) { return $result }
    $sleepMs = [math]::Min(1000, [int][math]::Ceiling(($deadline - (Get-Date)).TotalMilliseconds))
    if ($sleepMs -le 0) { return }
    Start-Sleep -Milliseconds $sleepMs
  }
}

$before = Read-State $app
if ($info.channel -eq 'test') {
  $log = Join-Path $logs 'no-hook.log'
  Install $setup 1 $log
  $diff = @(Compare-State $before (Read-State $app) '')
  $refused = Select-String -LiteralPath $log -Pattern 'test build: no Manifesto' -Quiet
  if ($diff -or (Test-Path "$env:ProgramFiles\Ritmelli*") -or -not $refused) {
    $diff; throw 'without the hook, the setup changed the lines above, made a folder, or did not say why it refused'
  }
  'without the hook, the setup exited with 1 and changed nothing'
} elseif ($info.channel -eq 'production') {
  'release build: the check without the hook does not apply'
} else {
  throw "build-info.json has unknown channel '$($info.channel)'"
}

Set-TestHook
try {
  $log = Join-Path $logs 'outside.log'
  Install $setup 7 $log 'C:\Ritmelli'
  $diff = @(Compare-State $before (Read-State $app) '') -notmatch '^hook'
  $refused = Select-String -LiteralPath $log -Pattern 'unprotected folder: C:\\Ritmelli: .* is outside' -Quiet
  $fetched = Select-String -LiteralPath $log -Pattern ' voices: downloading ' -Quiet
  if ($diff -or $fetched -or (Test-Path 'C:\Ritmelli') -or (Test-Path "$env:ProgramFiles\Ritmelli*") -or -not $refused) {
    $diff; throw 'with /DIR=C:\Ritmelli, the setup changed the lines above, made a folder, downloaded a voice file, or did not say why it refused'
  }
  'with /DIR=C:\Ritmelli, the setup exited with 7, downloaded no voice file and changed nothing'
  $log = Join-Path $logs 'first.log'
  Install $setup 0 $log $app
  Test-Voices $log $voiceFiles.Path 'the first setup'
  # of the version before, what the setup takes out and what it leaves; v1, a release that
  # left the voice manifest, goes whole
  $gone = "$app\_internal\old.pyd", "$app\bin\ffmpeg.exe"
  $kept = "$app\atualizacao\estado.json"
  $old = "$app\vozes\v1"
  foreach ($f in $gone + $kept + "$old\voz.onnx") { New-Item -ItemType File -Force $f | Out-Null }
  $spoil = Join-Path $app "vozes\$($spoiled.Path)"
  [IO.File]::AppendAllText($spoil, ' ')
  $log = Join-Path $logs 'second.log'
  Install $setup 0 $log
  Test-Voices $log $spoiled.Path "the second setup, with $($spoiled.Label) spoiled,"
  if (Test-Path -LiteralPath $old) { throw "the second setup left $old, a release that left the voice manifest" }
  "the second setup removed $old, a release that left the voice manifest"
  $entry = Get-ItemProperty -LiteralPath $Is1
  $firewall = Get-NetFirewallRule -DisplayName $Rule -ErrorAction SilentlyContinue | ForEach-Object {
    "$($_.Direction) $($_.Action) $($_.Enabled) $($_.Profile) $(($_ | Get-NetFirewallApplicationFilter).Program)"
  }
  $there = @("$app\_internal\microfone\micfx.dll", "$app\microfone\micfx.dll", "$app\LICENSE.txt", "$app\TERCEIROS.txt") + $kept
  $left = @("$app\bin", $Links[1], "$env:ProgramFiles\Ritmelli") + $gone
  $found = [ordered]@{
    DisplayName = $entry.DisplayName; DisplayVersion = $entry.DisplayVersion
    InstallLocation = $entry.InstallLocation; UninstallString = $entry.UninstallString
    exe = (Get-Item -LiteralPath "$app\ritmelli.exe").VersionInfo.ProductVersion
    link = (New-Object -ComObject WScript.Shell).CreateShortcut($Links[0]).TargetPath
    rule = @($firewall) -join '; '
    'values in HKLM\SOFTWARE\Ritmelli' = @((Get-Item -LiteralPath $RitmelliKey).GetValueNames()) -join ' '
    missing = @($there | Where-Object { -not (Test-Path -LiteralPath $_) }) -join ', '
    left = @($left | Where-Object { Test-Path -LiteralPath $_ }) -join ', '
  }
  $want = [ordered]@{
    DisplayName = 'Ritmelli'; DisplayVersion = $info.version
    InstallLocation = "$app\"; UninstallString = "`"$app\unins000.exe`""
    exe = $info.version; link = "$app\ritmelli.exe"; rule = "Inbound Allow True Private, Public $app\ritmelli.exe"
    'values in HKLM\SOFTWARE\Ritmelli' = ''; missing = ''; left = ''
  }
  foreach ($k in $want.Keys) {
    if ("$($found[$k])" -ne $want[$k]) { throw "after the update, $k is '$($found[$k])', not '$($want[$k])'" }
  }
  'after the update: ' + (($want.Keys | ForEach-Object { "$_ $($found[$_])" }) -join '; ')

  # the file spoiled again, so the setup must download it, with GitHub cut. Not $Hosts: that
  # name holds the host CLSIDs Read-State reads, and PowerShell names ignore case
  [IO.File]::AppendAllText($spoil, ' ')
  $hold = Read-Voices
  $hostsFile = "$env:SystemRoot\System32\drivers\etc\hosts"
  $hostsBefore = [IO.File]::ReadAllBytes($hostsFile)
  $log = Join-Path $logs 'cut.log'
  try {
    [IO.File]::AppendAllText($hostsFile, "`r`n0.0.0.0 github.com`r`n")
    Clear-DnsClientCache
    Install $setup 1 $log
  } finally {
    [IO.File]::WriteAllBytes($hostsFile, $hostsBefore)
    Clear-DnsClientCache
  }
  $diff = @(Compare-State $hold (Read-Voices) '')
  $why = Select-String -LiteralPath $log -Pattern ' voices: not downloaded: ' | Select-Object -First 1
  if ($diff -or -not $why) { $diff; throw 'with GitHub cut, the setup changed the lines above, or exited with 1 for another reason' }
  'with GitHub cut, the setup exited with 1 and changed neither ritmelli.exe nor a voice file: ' + $why.Line

  $log = Join-Path $logs 'uninstall.log'
  $ran = @(Invoke-Uninstall $app $log)
  if (Get-Busy $app) { throw 'the uninstaller still runs after 5 min' }
  $sys = [Environment]::SystemDirectory
  $five = "$app\ritmelli.exe --atualizador remove", "$sys\taskkill.exe /F /IM ritmelli.exe",
    "$app\ritmelli.exe --microfone remove", "$sys\netsh.exe advfirewall firewall delete rule name=`"Ritmelli`"",
    "$sys\netsh.exe advfirewall firewall delete rule name=`"Vitrola`""
  $lines = Get-Content -LiteralPath $log
  $skipped = @($lines -match 'Skipping RunOnceId ').Count
  if ((@($ran) -join '|') -ne ($five -join '|') -or $skipped -ne $five.Count) {
    $lines; throw 'the uninstaller did not run the five lines of v0.7.0 once each, in order'
  }
  $diff = @(Compare-State $before (Read-State $app) '') -notmatch '^hook'
  if ($diff -or (Test-Path "$env:ProgramFiles\Ritmelli*")) { $diff; throw 'the uninstaller left the lines above, or a folder' }
  "the uninstaller ran the five lines once each, skipped the $skipped of the first setup, and took it all out"

  if ($info.channel -eq 'production') {
    Remove-TestHook
    if (Test-Path -LiteralPath $RitmelliKey) { throw "Remove-TestHook left $RitmelliKey" }
    $how = ' and without the hook'
  } else {
    $how = ''
  }
  Install $setup 0 (Join-Path $logs 'default.log')
  $where = (Get-ItemProperty -LiteralPath $Is1).InstallLocation
  if ($where -ne "$env:ProgramFiles\Ritmelli\") { throw "with nothing installed before$how, the setup went to '$where'" }
  "with nothing installed before$how, the setup went to $where"

  $defaultApp = $where.TrimEnd('\')
  $exe = Join-Path $defaultApp 'ritmelli.exe'
  $draft = Join-Path $logs "app-$PID"
  $localDraft = (New-Item -ItemType Directory -Force (Join-Path $draft 'local')).FullName
  $cacheDraft = (New-Item -ItemType Directory -Force (Join-Path $draft 'cache')).FullName
  $appLogs = Join-Path $localDraft 'Ritmelli\logs'
  $describeFile = Join-Path $draft 'describe.json'
  $pc = 'http://127.0.0.1:8799'
  $opened, $second = $null, $null
  $children = {
    @(
      @(Get-CimInstance Win32_Process | Where-Object {
        $_.ParentProcessId -eq $opened.Id -or
        ($second -and $_.ParentProcessId -eq $second.Id) -or
        $_.ExecutablePath -like "$defaultApp\*"
      }) + @(Get-WebView2 "$localDraft\Ritmelli") |
        Group-Object ProcessId | ForEach-Object { $_.Group[0] }
    )
  }
  function Start-InDraft([string[]]$Argv) {
    $oldLocal, $oldCache = $env:LOCALAPPDATA, $env:XDG_CACHE_HOME
    try {
      $env:LOCALAPPDATA = $localDraft
      $env:XDG_CACHE_HOME = $cacheDraft
      $p = if ($Argv) { Start-Process -FilePath $exe -ArgumentList $Argv -WorkingDirectory $defaultApp -PassThru }
           else { Start-Process -FilePath $exe -WorkingDirectory $defaultApp -PassThru }
      $null = $p.Handle
      $p
    } finally {
      $env:LOCALAPPDATA = $oldLocal
      $env:XDG_CACHE_HOME = $oldCache
    }
  }
  function Wait-Stopped([string]$How, [string]$Note = '') {
    if (-not $opened.WaitForExit(30000)) { throw "the installed app did not exit in 30 s after $How$Note" }
    if ($opened.ExitCode -ne 0) { throw "the installed app exited with $($opened.ExitCode) after $How, not 0" }
    $probe = Invoke-Tool curl.exe @('-s', '-m', '5', '-o', 'NUL', '-w', '%{http_code}', "$pc/api/contract")
    if ($probe.Code -ne 7) {
      throw "127.0.0.1:8799 did not refuse connections after $How (curl $($probe.Code), HTTP $($probe.Out))"
    }
    if (-not (Wait-Deadline 30 { -not (& $children) })) {
      $leftover = (& $children | ForEach-Object { "$($_.Name) ($($_.ProcessId))" }) -join ', '
      throw "children still running 30 s after $($How): $leftover"
    }
  }
  $reports = Join-Path $localDraft 'Ritmelli\reports'
  $journal = Join-Path $appLogs 'diagnostics.jsonl'
  $micResult = Join-Path $defaultApp 'microfone\result.json'
  $usage = Join-Path $defaultApp '_internal\ui\src\pieces\usage\texts.toml'
  function Show-Reports([string]$When, [bool]$Want) {
    $there = Test-Path -LiteralPath $reports
    $held = @(if ($there) { Get-ChildItem -LiteralPath $reports -Recurse -File -Name }) -join ' '
    "PROOF $($When): reports folder $there $held"
    if ($there -ne $Want) { throw "PROOF $($When): the reports folder is $there, not $Want" }
  }
  function Show-Choice {
    $saved = Get-Content -LiteralPath (Join-Path $localDraft 'Ritmelli\library\settings.json') -Raw | ConvertFrom-Json
    "PROOF saved: telemetry.choice $($saved.values.'telemetry.choice'), telemetry.text_version $($saved.values.'telemetry.text_version')"
  }
  function Send-Yes([string]$Text) {
    $said = Send-Command $pc 'telemetry' -Body @{ on = $true; text = $Text } -Timeout 10
    "PROOF a yes to the text $($Text): HTTP $($said.StatusCode)"
    Start-Sleep -Seconds 3
  }
  # the records of the journal that open a report
  function Read-Opening {
    Get-Content -LiteralPath $journal -Encoding UTF8 | ForEach-Object { try { $_ | ConvertFrom-Json } catch { } } | Where-Object { $_.opens -eq $true }
  }
  # a result of the mic setup that cannot be read: the reader of the aftermath tells it, 20 s after the app opens
  function Break-MicResult([string]$Text) {
    $null = New-Item -ItemType Directory -Force (Split-Path $micResult)
    [IO.File]::WriteAllText($micResult, $Text)
  }
  function Wait-Fault([string]$When, [int]$Count) {
    $read = { Read-Opening | Where-Object { $_.where -eq 'aftermath.mic_setup' } }
    $null = Wait-Deadline 90 { $opened.HasExited -or @(& $read).Count -ge $Count }
    $told = @(& $read)
    if ($opened.HasExited -or $told.Count -ne $Count) { throw "PROOF $($When): $($told.Count) faults of aftermath.mic_setup, not $Count" }
    "PROOF $($When): journal has $($told[-1].kind) $($told[-1].fault.type) where $($told[-1].where), opens $($told[-1].opens), $($told[-1].at)"
    Start-Sleep -Seconds 3
  }
  try {
    $merged = git log -1 --format=%s
    $version = (Get-Content -LiteralPath $usage | Select-String -Pattern 'usage.version' -SimpleMatch -Context 0, 2).Context.PostContext -join ' '
    "PROOF exe $($info.version), $merged, usage text $version"
    $described = Start-InDraft '--describe', "`"$describeFile`""
    if (-not $described.WaitForExit(30000)) {
      Stop-Process -Id $described.Id -Force -ErrorAction SilentlyContinue
      throw "$exe --describe did not exit in 30 s"
    }
    if ($described.ExitCode -ne 0) { throw "$exe --describe exited with $($described.ExitCode)" }
    if (-not (Test-Path -LiteralPath $describeFile)) { throw "$exe --describe wrote no $describeFile" }
    $appVersion = (Get-Content -LiteralPath $describeFile -Raw -Encoding UTF8 | ConvertFrom-Json).version
    if ($appVersion -ne $info.version) {
      throw "$exe --describe wrote version '$appVersion', not '$($info.version)'"
    }
    $opened = Start-InDraft

    $listener = Wait-Deadline 90 {
      if ($opened.HasExited) { return $true }
      Get-Listeners '127.0.0.1' | Select-Object -First 1
    }
    if ($opened.HasExited) { throw "the installed app exited with $($opened.ExitCode) before 127.0.0.1:8799 listened" }
    if (-not $listener) { throw '127.0.0.1:8799 did not listen in 90 s' }
    $owner = Get-CimInstance Win32_Process -Filter "ProcessId = $($listener.OwningProcess)"
    if ($listener.OwningProcess -ne $opened.Id -or $owner.ExecutablePath -ne $exe) {
      throw "127.0.0.1:8799 listens by pid $($listener.OwningProcess) ($($owner.ExecutablePath)), not $exe pid $($opened.Id)"
    }
    $caps = Wait-Deadline 30 {
      param([double]$Left)
      if ($opened.HasExited) { return $true }
      Get-Caps $pc -Seconds ([math]::Min(3, $Left))
    }
    if ($opened.HasExited) { throw "the installed app exited with $($opened.ExitCode) before /api/events answered" }
    if (-not $caps) { throw '/api/events gave no caps event in 30 s' }
    if ($caps.role -ne 'pc' -or $caps.commands -notcontains 'shutdown') {
      throw "/api/events caps answered role '$($caps.role)' with commands '$($caps.commands -join ', ')', not pc with shutdown"
    }
    $vozDll = Join-Path $defaultApp '_internal\microfone\voz.dll'
    if (-not ((Get-Process -Id $opened.Id).Modules | Where-Object FileName -eq $vozDll)) {
      throw "the installed app did not load $vozDll"
    }
    $runLog, $runErr = (Join-Path $appLogs 'run.log'), (Join-Path $appLogs 'run.err')
    if (-not (Test-Path -LiteralPath $runLog) -or -not (Test-Path -LiteralPath $runErr)) {
      throw "the installed app wrote no run.log/run.err in $appLogs"
    }
    if (-not (Select-String -LiteralPath $runErr -Pattern 'voice changer pedal off: no graphics card for DirectML' -Quiet)) {
      throw 'without a graphics card, the installed app did not log that the voice changer pedal is off'
    }

    # shutdown before the window shows closes nothing (ports/window/run.py appends on shown): wait until focus_window sees it
    $ready = Wait-Deadline 60 {
      param([double]$Left)
      if ($opened.HasExited) { return $true }
      $r = Invoke-Tool curl.exe @('-s', '-m', (Format-Seconds ([math]::Min(5, $Left))), '-o', 'NUL', '-w', '%{http_code}', '-X', 'POST', '-H', 'Content-Type: application/json', '-d', '{}', "$pc/api/command/focus_window")
      if ($r.Code -eq 0 -and $r.Out -eq '200') { return $true }
      if ($r.Code -eq 28 -or ($r.Code -eq 0 -and $r.Out -eq '409')) { return $false }
      if ($opened.HasExited) { return $true }
      throw "focus_window failed (curl $($r.Code), HTTP $($r.Out))"
    }
    if ($opened.HasExited) { throw "the installed app exited with $($opened.ExitCode) before shutdown" }
    Show-Reports 'text 2, open, before the yes' $false
    Send-Yes '2'
    Show-Reports 'text 2, open, 3 s after the yes' $false
    $null = Send-Command $pc 'shutdown' -Timeout 10
    $note = if ($ready) { '' } else { ' (focus_window never saw a window in 60 s)' }
    Wait-Stopped 'shutdown' $note
    Show-Choice
    Show-Reports 'text 2, closed after the yes' $false
    "opened $exe (pid $($opened.Id)), 127.0.0.1:8799 answered caps as $($caps.role), --describe version $appVersion, voz.dll loaded, voice changer pedal off (no graphics card), shutdown exited with 0, 127.0.0.1:8799 stopped answering and left no children"

    Break-MicResult 'proof one'
    $opened = Start-InDraft
    $window = Wait-Deadline 90 {
      if ($opened.HasExited) { return $true }
      $opened.Refresh()
      $opened.MainWindowTitle -eq 'Ritmelli'
    }
    if ($opened.HasExited) { throw "the installed app exited with $($opened.ExitCode) before its window opened" }
    if (-not $window) { throw "the installed app did not open a window titled Ritmelli in 90 s (title '$($opened.MainWindowTitle)')" }

    $second = Start-InDraft
    if (-not $second.WaitForExit(20000)) { throw "a second start of $exe did not exit in 20 s" }
    if ($second.ExitCode -ne 0) { throw "a second start of $exe exited with $($second.ExitCode), not 0" }
    if ($opened.HasExited) { throw "a second start of $exe killed the first (exit $($opened.ExitCode))" }
    $stillListening = @(Get-Listeners '127.0.0.1')
    if ($stillListening.Count -ne 1 -or $stillListening[0].OwningProcess -ne $opened.Id) {
      $pids = ($stillListening | ForEach-Object OwningProcess) -join ', '
      throw "after a second start, 127.0.0.1:8799 listens by pid '$pids', not $($opened.Id)"
    }

    Wait-Fault 'text 2, open with the saved yes' 1
    Show-Reports 'text 2, open, 3 s after the error' $false
    $opened.Refresh()
    if (-not $opened.CloseMainWindow()) {
      throw "CloseMainWindow did not send the close message to pid $($opened.Id)"
    }
    Wait-Stopped 'closing the window'
    Show-Choice
    Show-Reports 'text 2, closed after the yes and the error' $false
    "PROOF data folder: $((Get-ChildItem -LiteralPath (Join-Path $localDraft 'Ritmelli') -Name) -join ' ')"
    "PROOF every record that opens a report: $(@(Read-Opening | ForEach-Object { "$($_.kind) $($_.where)$($_.code)" }) -join ', ')"

    # the control: the same exe over a text 3 makes a report of the same error, so the lines above look in the right place.
    # Nothing leaves: the address of the reports is this machine.
    $sentry = 'o4512454104907776.ingest.de.sentry.io'
    [IO.File]::AppendAllText("$env:SystemRoot\System32\drivers\etc\hosts", "`r`n127.0.0.1 $sentry`r`n::1 $sentry`r`n")
    Clear-DnsClientCache
    $goes = @([Net.Dns]::GetHostAddresses($sentry) | ForEach-Object IPAddressToString)
    "PROOF control: $sentry is $goes"
    if ($goes | Where-Object { $_ -notin '127.0.0.1', '::1' }) { throw 'PROOF control: the address of the reports is not this machine' }
    [IO.File]::WriteAllText($usage, [IO.File]::ReadAllText($usage).Replace('en = "2"', 'en = "3"').Replace('pt = "2"', 'pt = "3"'))
    function Open-Control {
      $script:opened = Start-InDraft
      $window = Wait-Deadline 90 { $opened.Refresh(); $opened.HasExited -or $opened.MainWindowTitle -eq 'Ritmelli' }
      if ($opened.HasExited -or -not $window) { throw 'PROOF control: the app did not open' }
    }
    function Close-Control {
      $opened.Refresh()
      $null = $opened.CloseMainWindow()
      Wait-Stopped 'closing the control'
    }
    Open-Control
    Show-Reports 'control, text 3, open, before the yes' $false
    Send-Yes '3'
    Close-Control
    Show-Choice
    Show-Reports 'control, text 3, closed after the yes' $true
    Break-MicResult 'proof two'
    Open-Control
    Wait-Fault 'control, text 3, open with the saved yes' 2
    Show-Reports 'control, text 3, open, 3 s after the error' $true
    Close-Control
    Show-Reports 'control, text 3, closed after the yes and the error' $true
    $waits = @(Get-ChildItem -LiteralPath (Join-Path $reports 'waiting') -Filter *.json -File | ForEach-Object { Get-Content -LiteralPath $_.FullName -Raw -Encoding UTF8 | ConvertFrom-Json })
    "PROOF control: waiting $($waits.Count), $(@($waits | ForEach-Object { "$($_.opened.kind) $($_.opened.where) of version $($_.version)" }) -join ', ')"
    if (-not @($waits | Where-Object { $_.opened.where -eq 'aftermath.mic_setup' })) { throw 'PROOF control: no report of the error waits' }
    "reopened $exe (pid $($opened.Id)), window titled Ritmelli, second start exited with 0 while first kept listening, CloseMainWindow exited with 0, 127.0.0.1:8799 stopped answering and left no children"
  } catch {
    $logFiles = @(if (Test-Path -LiteralPath $appLogs) { Get-ChildItem -LiteralPath $appLogs -File -ErrorAction SilentlyContinue })
    if ($logFiles) {
      foreach ($f in $logFiles) {
        "--- $($f.Name) ---"
        Get-Content -LiteralPath $f.FullName -Tail 40 -ErrorAction SilentlyContinue
      }
    } else {
      "no app logs in $appLogs"
    }
    throw
  } finally {
    if ($second -and -not $second.HasExited) { Stop-Process -Id $second.Id -Force -ErrorAction SilentlyContinue }
    if ($opened -and -not $opened.HasExited) { Stop-Process -Id $opened.Id -Force -ErrorAction SilentlyContinue }
    if ($opened) {
      & $children | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
    }
  }
} finally {
  Remove-TestHook
}
# netsh without the rule (1) and curl on the event stream (28) or closed port (7) leave a non-zero $LASTEXITCODE
exit 0
