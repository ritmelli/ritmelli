# The installed app opened on a draft data folder and closed by its own command, as installer/e2e/clean_machine.ps1 does,
# and what its journal says of the filter. update.ps1 dot-sources it, after its own functions.
$draft = (New-Item -ItemType Directory -Force "$Proof\draft").FullName
$null = New-Item -ItemType Directory -Force "$draft\local", "$draft\cache"
$journal = "$draft\local\Ritmelli\logs\diagnostics.jsonl"
$bookmarks = "$draft\local\Ritmelli\logs\aftermath.json"
$Fields = 'hosts microphones size stamp with_filter with_vendor_efx with_vendor_mfx'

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

# It opens, tells $Told records in all since the first opening, stays open for $Stay seconds, and closes.
function Open-App([string]$Name, [int]$Told, [int]$Stay) {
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
  if ($faults | Where-Object where -like 'aftermath*') { throw 'a reader left a fault' }
}

function Test-Installed($Info) {
  $built = $Info.filter.'micfx.dll'
  "build-info.json of $($Info.version): $($built | ConvertTo-Json -Compress)"
  $mine = Read-Dll "$app\microfone\micfx.dll"
  "microfone\micfx.dll, read by this script: $($mine | ConvertTo-Json -Compress)"
  Open-App 'opening 1' 1 40
  Open-App 'opening 2' 2 660
  $told = @(Get-Told)
  foreach ($record in $told) { Test-Record $record $built '0 0 0 0 0' }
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
  Open-App 'the opening after the update' 3 40
  Test-Record (@(Get-Told)[-1]) $there '0 0 0 0 0'
  "  it is the DLL of $($Before.version): $($there.debug_id -ceq $old.debug_id); of $($After.version): $($there.debug_id -ceq $new.debug_id)"
  Test-NoFault
  'AFTER THE UPDATE: OK'
}

function Invoke-Mics([string]$What) {
  $script = "$root\proof\mics.py"
  $out = "$Proof\mics-$What.txt"
  $python = "$root\.venv\Scripts\python.exe"
  $action = New-ScheduledTaskAction -Execute 'cmd.exe' -Argument "/c `"`"$python`" -X utf8 `"$script`" $What > `"$out`" 2>&1`"" -WorkingDirectory $root
  $null = Register-ScheduledTask -TaskName 'proof-mics' -Action $action -User 'SYSTEM' -RunLevel Highest -Force
  try {
    Start-ScheduledTask -TaskName 'proof-mics'
    Start-Sleep 2
    if (-not (Wait-Until 120 { (Get-ScheduledTask -TaskName 'proof-mics').State -ne 'Running' })) { throw "mics.py $What still runs" }
    Get-Content -LiteralPath $out -Encoding UTF8 | ForEach-Object { "  mics.py ${What}: $_" }
    $code = (Get-ScheduledTaskInfo -TaskName 'proof-mics').LastTaskResult
    if ($code) { throw "mics.py $What exited with $code" }
  } finally { Unregister-ScheduledTask -TaskName 'proof-mics' -Confirm:$false }
}

function Test-Planted {
  $there = Read-Dll "$app\microfone\micfx.dll"
  $count = @(Get-Told).Count + 1
  try {
    Invoke-Mics 'make'
    Open-App 'the opening with planted microphones' $count 40
    Test-Record (@(Get-Told)[-1]) $there '6 5 4 3 2'
    foreach ($secret in Get-Content -LiteralPath "$root\proof\secrets.txt" -Encoding UTF8) {
      foreach ($file in $journal, $bookmarks) {
        if (Select-String -LiteralPath $file -SimpleMatch $secret -Encoding UTF8 -Quiet) { throw "$secret is in $file" }
      }
    }
    "  no name, no id of a microphone and no CLSID of an effect is in the journal or in aftermath.json: $(@(Get-Content "$root\proof\secrets.txt").Count) texts looked for"
    Test-NoFault
    'PLANTED: OK'
  } finally { Invoke-Mics 'remove' }
}
