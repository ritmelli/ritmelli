# The installed app opened on a draft data folder and closed by its own command, as installer/e2e/clean_machine.ps1 does,
# and what its journal says of the filter. update.ps1 dot-sources it, after its own functions.
$draft = (New-Item -ItemType Directory -Force "$Proof\draft").FullName
$null = New-Item -ItemType Directory -Force "$draft\local", "$draft\cache"
$journal = "$draft\local\Ritmelli\logs\diagnostics.jsonl"
$bookmarks = "$draft\local\Ritmelli\logs\aftermath.json"
$Fields = 'hosts microphones size stamp with_filter with_vendor_efx with_vendor_mfx'
$HostsKey = 'HKLM:\SOFTWARE\Ritmelli\Microfone'

function Show-HostsKey {
  if (-not (Test-Path -LiteralPath $HostsKey)) { return 'no key' }
  $key = Get-Item -LiteralPath $HostsKey
  $values = @($key.GetValueNames() | Sort-Object | ForEach-Object { "$_ ($($key.GetValueKind($_))) $($key.GetValue($_))" })
  "$($key.SubKeyCount) keys; $($values -join '; ')"
}

function Read-Journal {
  if (-not (Test-Path -LiteralPath $journal)) { return }
  foreach ($line in Get-Content -LiteralPath $journal -Encoding UTF8) {
    try { $record = $line | ConvertFrom-Json } catch { continue }
    $record | Add-Member -NotePropertyName raw -NotePropertyValue $line -PassThru
  }
}

function Get-Told { Read-Journal | Where-Object code -eq 'filter.installed' }

function Show-Logs {
  foreach ($f in @(Get-ChildItem -LiteralPath "$draft\local\Ritmelli\logs" -File -ErrorAction SilentlyContinue)) {
    "--- $($f.Name)"
    Get-Content -LiteralPath $f.FullName -Tail 30 -ErrorAction SilentlyContinue
  }
}

function Get-AppProcess { Get-CimInstance Win32_Process | Where-Object { $_.ExecutablePath -like "$app\*" } }

# It opens, tells $Told records in all since the first opening, stays open for $Stay seconds, and closes. With $Change, that
# runs with the app open after $Stay seconds, and the app stays open until it tells one record more, for two turns at most.
function Open-App([string]$Name, [int]$Told, [int]$Stay, [scriptblock]$Change) {
  $before = $env:LOCALAPPDATA, $env:XDG_CACHE_HOME
  try {
    $env:LOCALAPPDATA, $env:XDG_CACHE_HOME = "$draft\local", "$draft\cache"
    $opened = Start-Process -FilePath "$app\ritmelli.exe" -WorkingDirectory $app -PassThru
    $null = $opened.Handle
  } finally { $env:LOCALAPPDATA, $env:XDG_CACHE_HOME = $before }
  $clock = [Diagnostics.Stopwatch]::StartNew()
  try {
    if (-not (Wait-Until 90 { $opened.HasExited -or (Get-Listeners '127.0.0.1') }) -or $opened.HasExited) { throw "$Name did not listen on 8799" }
    "${Name}: listens $([int]$clock.Elapsed.TotalSeconds) s after its start, with $(@(Get-Told).Count) filter.installed in the journal"
    if (-not (Wait-Until 90 { @(Get-Told).Count -ge $Told })) { throw "$Name left $(@(Get-Told).Count) filter.installed in the journal, not $Told" }
    "${Name}: filter.installed number $Told is there $([int]$clock.Elapsed.TotalSeconds) s after its start"
    if (-not (Wait-Until 60 {
      (Invoke-Tool curl.exe @('-s', '-m', '5', '-o', 'NUL', '-w', '%{http_code}', '-X', 'POST', '-H', 'Content-Type: application/json', '-d', '{}', 'http://127.0.0.1:8799/api/command/focus_window')).Out -eq '200'
    })) { throw "$Name has no window" }
    while ($clock.Elapsed.TotalSeconds -lt $Stay) { if ($opened.HasExited) { throw "$Name ended alone with $($opened.ExitCode)" }; Start-Sleep 1 }
    if ($Change) {
      if (@(Get-Told).Count -ne $Told) { throw "$Name told again in a turn where nothing changed: $(@(Get-Told).Count) records" }
      "${Name}: open for $([int]$clock.Elapsed.TotalSeconds) s, and still $Told filter.installed in the journal"
      & $Change
      "${Name}: the change is made $([int]$clock.Elapsed.TotalSeconds) s after its start"
      if (-not (Wait-Until 1230 { $opened.HasExited -or @(Get-Told).Count -gt $Told }) -or $opened.HasExited) { throw "$Name did not tell the change" }
      $Told++
      "${Name}: filter.installed number $Told is there $([int]$clock.Elapsed.TotalSeconds) s after its start"
      Start-Sleep 5
    }
    $null = Send-Command 'http://127.0.0.1:8799' 'shutdown' -Timeout 10
    if (-not $opened.WaitForExit(30000)) { throw "$Name did not close in 30 s" }
    if ($opened.ExitCode -ne 0) { throw "$Name exited with $($opened.ExitCode)" }
    if (-not (Wait-Until 30 { -not (Get-AppProcess) })) { throw "$Name left a child" }
    "${Name}: closed with exit 0 after $([int]$clock.Elapsed.TotalSeconds) s, with $(@(Get-Told).Count) filter.installed in the journal"
    if (@(Get-Told).Count -ne $Told) { throw "the journal has $(@(Get-Told).Count) filter.installed, not $Told" }
  } finally {
    if (-not $opened.HasExited) { Stop-Process -Id $opened.Id -Force -ErrorAction SilentlyContinue }
    Get-AppProcess | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
  }
}

# The stamp, the size of the image and the debug id of a DLL, read here and not by the code of the app.
function Read-Dll([string]$File) {
  $bytes = [IO.File]::ReadAllBytes($File)
  $pe = [BitConverter]::ToInt32($bytes, 0x3C)
  $text = [Text.Encoding]::GetEncoding(28591).GetString($bytes)
  $at = $text.IndexOf('RSDS', [StringComparison]::Ordinal)
  $guid = [guid]::new([byte[]]$bytes[($at + 4)..($at + 19)])
  [pscustomobject]@{
    stamp = [BitConverter]::ToUInt32($bytes, $pe + 8); size = [BitConverter]::ToUInt32($bytes, $pe + 0x50)
    debug_id = "$guid-{0:x}" -f [BitConverter]::ToUInt32($bytes, $at + 20)
  }
}

function Test-Record($Record, $Dll, [string]$Counts) {
  $n = $Record.numbers
  "  journal: $($Record.raw)"
  $names = @($n.PSObject.Properties.Name | Sort-Object) -join ' '
  $got = "$($n.microphones) $($n.with_filter) $($n.with_vendor_efx) $($n.with_vendor_mfx) $($n.hosts)"
  if ($names -ne $Fields) { throw "its numbers are $names" }
  if ($n.stamp -ne $Dll.stamp -or $n.size -ne $Dll.size -or $Record.debug_id -cne $Dll.debug_id) { throw "it is not the DLL $($Dll | ConvertTo-Json -Compress)" }
  if ($got -ne $Counts) { throw "its counts are $got, not $Counts" }
  if ($Record.kind -ne 'reason' -or $Record.opens -ne $false -or $Record.process -ne 'app') { throw 'it is not a reason of the app that opens no report' }
}

function Test-NoFault {
  $faults = @(Read-Journal | Where-Object { $_.kind -eq 'fault' })
  "  faults in the journal: $($faults.Count) $(@($faults | ForEach-Object where) -join ' ')"
  $faults | Where-Object where -like '*asyncio*' | ForEach-Object { "    $($_.raw)" }
  if ($faults | Where-Object where -like 'aftermath*') { throw 'a reader left a fault' }
}

function Test-Installed($Info) {
  $built = $Info.filter.'micfx.dll'
  "build-info.json of $($Info.version): $($built | ConvertTo-Json -Compress)"
  $mine = Read-Dll "$app\microfone\micfx.dll"
  "microfone\micfx.dll, read by this script: $($mine | ConvertTo-Json -Compress)"
  Open-App 'opening 1' 1 40
  $was = Test-Path -LiteralPath $HostsKey
  $before = Show-HostsKey
  "HKLM\SOFTWARE\Ritmelli\Microfone before: $before"
  if ($before -like '*_hospede*') { throw 'a host is taken before the change' }
  try {
    Open-App 'opening 2' 2 660 {
      if (-not $was) { New-Item -Path $HostsKey -Force | Out-Null }
      New-ItemProperty -LiteralPath $HostsKey -Name '_hospede0' -Value '{0D1E2F30-4152-4637-8899-AABBCCDDEEFF}' -PropertyType String | Out-Null
      "HKLM\SOFTWARE\Ritmelli\Microfone with the change: $(Show-HostsKey)"
    }
  } finally {
    Remove-ItemProperty -LiteralPath $HostsKey -Name '_hospede0' -ErrorAction SilentlyContinue
    if (-not $was) { Remove-Item -LiteralPath $HostsKey -Recurse -Force -ErrorAction SilentlyContinue }
    "HKLM\SOFTWARE\Ritmelli\Microfone after: $(Show-HostsKey)"
  }
  if ((Show-HostsKey) -cne $before) { throw 'the key is not as it was' }
  $told = @(Get-Told)
  if ($told.Count -ne 3) { throw "the journal has $($told.Count) filter.installed, not 3" }
  Test-Record $told[0] $built '0 0 0 0 0'
  Test-Record $told[1] $built '0 0 0 0 0'
  Test-Record $told[2] $built '0 0 0 0 1'
  "  between the last two records: $([math]::Round($told[2].up - $told[1].up, 1)) s"
  if ($told[2].up - $told[1].up -lt 1190) { throw 'it told the change before the turn after the one where nothing changed' }
  if (Select-String -LiteralPath $journal, $bookmarks -SimpleMatch '0D1E2F30' -Quiet) { throw 'the id of the effect is kept' }
  if ($mine.stamp -ne $built.stamp -or $mine.size -ne $built.size -or $mine.debug_id -cne $built.debug_id) { throw 'build-info.json is not the installed DLL' }
  $runs = @(Read-Journal | ForEach-Object { if ($_.kind -eq 'start') { 'start' } elseif ($_.kind -eq 'end') { 'end' } elseif ($_.code -eq 'filter.installed') { "filter.installed(up $($_.up))" } }) -join ' '
  "  the journal in order: $runs"
  "  aftermath.json: $((Get-Content -LiteralPath $bookmarks) -join ' ')"
  Test-NoFault
  'ITEM 3: OK'
}

function Test-Updated($Before, $After) {
  $old, $new = $Before.filter.'micfx.dll', $After.filter.'micfx.dll'
  "micfx.dll of $($Before.version): $($old | ConvertTo-Json -Compress)"
  "micfx.dll of $($After.version): $($new | ConvertTo-Json -Compress)"
  $there = Read-Dll "$app\microfone\micfx.dll"
  "microfone\micfx.dll after the update, read by this script: $($there | ConvertTo-Json -Compress)"
  Open-App 'the opening after the update' (@(Get-Told).Count + 1) 40
  Test-Record (@(Get-Told)[-1]) $there '0 0 0 0 0'
  "  it is the DLL of $($Before.version): $($there.debug_id -ceq $old.debug_id); of $($After.version): $($there.debug_id -ceq $new.debug_id)"
  Test-NoFault
  'AFTER THE UPDATE: OK'
}
