# Items 4 and 5: microfone\result.json after each mic setup, and nothing left after the uninstall.
#Requires -RunAsAdministrator
param([Parameter(Mandatory)][string]$From, [Parameter(Mandatory)][string]$NoDll, [Parameter(Mandatory)][string]$Head)
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path "$PSScriptRoot\..").Path
# Get-Build, Install, the test hook and, from crossing_photo.ps1, Wait-Until, Read-State, Compare-State and Invoke-Uninstall
. "$root\installer\e2e\test_build.ps1"
$info, $setup = Get-Build $From
if ($info.commit -ne $Head) { throw "the build is of $($info.commit), not $Head" }
"build $($info.version) of $($info.commit), channel $($info.channel)"
$app = "$env:ProgramFiles\Ritmelli"
$result = "$app\microfone\result.json"
$dll = "$app\microfone\micfx.dll"
$logs = (New-Item -ItemType Directory -Force (Join-Path $env:TEMP 'mic-result')).FullName
$svc = New-Object -ComObject Schedule.Service
$svc.Connect()
$bad = @()

# The time alone, with no open handle: a reader of the file could make the replace of the app fail.
function Get-Stamp { [IO.File]::GetLastWriteTimeUtc($result) }

function Get-Mic { $svc.GetFolder('\').GetTask($Tasks[1]) }

function Read-Result([string]$When, [hashtable]$Want) {
  $text = [IO.File]::ReadAllText($result)
  Write-Host "$When`: $text"
  $r = $text | ConvertFrom-Json
  foreach ($k in $Want.Keys) {
    if ("$($r.$k)" -ne "$($Want[$k])" -or $r.PSObject.Properties.Name -notcontains $k) { $script:bad += "$When`: $k is '$($r.$k)', not '$($Want[$k])'" }
  }
  if ($r.version -ne $info.version) { $script:bad += "$When`: version $($r.version)" }
  foreach ($s in 'Program Files', ':\', $env:USERNAME, $env:COMPUTERNAME, 'No such file', 'micfx.dll') {
    if ($text.Contains($s) -or $text.Contains($s.Replace('\', '\\'))) { $script:bad += "$When`: the file holds '$s'" }
  }
  $r
}

function Start-Mic {
  $r = Invoke-Tool schtasks.exe /run, /tn, $Tasks[1]
  if ($r.Code) { throw "schtasks /run: $($r.Out)" }
}

function Wait-Mic([datetime]$Since) {
  $t = Wait-Until 300 { $t = Get-Mic; if ($t.State -ne 4 -and $t.LastRunTime -ge $Since.AddSeconds(-1)) { $t } }
  if (-not $t) { throw 'the mic task did not end in 5 min' }
  $t.LastTaskResult
}

# Another DLL in the app folder makes the mic setup stop the audio service, copy the DLL and check the devices.
function Set-OtherDll { [IO.File]::AppendAllText($dll, ' ') }

"$([Environment]::OSVersion.VersionString), $([Security.Principal.WindowsIdentity]::GetCurrent().Name)"
"audio: $(Get-Service audiosrv, AudioEndpointBuilder | ForEach-Object { "$($_.Name) $($_.Status) $($_.StartType)" }); devices: $(@(Get-ChildItem "$CaptureKey" -ErrorAction SilentlyContinue).Count) capture"
$before = Read-State $app
Set-TestHook
try {
  '== 4a. the setup without the filter DLL, on a machine with no Ritmelli'
  $log = "$logs\no-dll-first.log"
  Install $NoDll 9 $log
  "exit 9: $((Select-String -LiteralPath $log -Pattern 'mic filter: ' | Select-Object -First 1).Line)"
  $r = Read-Result 'no DLL, first' @{ by_task = $false; ended = $true; ok = $false; failed_microphones = 0; silent_devices = '' }
  if ($r.fault.fault.type -ne 'FileNotFoundError') { $bad += "the fault is $($r.fault.fault.type)" }

  '== the whole setup over it'
  Install $setup 0 "$logs\whole.log"
  $first = Read-Result 'the whole setup' @{ by_task = $false; ended = $true; ok = $true }
  if ($first.PSObject.Properties.Name -contains 'fault') { $bad += 'the fault of the setup before stayed' }

  '== 4b. the task, run by hand'
  $since = Get-Date
  Start-Mic
  $code = Wait-Mic $since
  "\Ritmelli\Microfone, as $((Get-Mic).Definition.Principal.UserId), exited with $code"
  $hand = Read-Result 'the task by hand' @{ by_task = $true; ended = $true; ok = $true }
  if ($code -ne 0 -or $hand.at -eq $first.at) { $bad += "the task exited with $code, at $($hand.at)" }

  '== control: the task with another DLL in the folder, left to its end'
  Set-OtherDll
  $since = Get-Date
  $old = Get-Stamp
  Start-Mic
  while ((Get-Stamp) -eq $old) { if ((Get-Date) -gt $since.AddSeconds(120)) { throw 'no result in 2 min' }; Start-Sleep -Milliseconds 5 }
  $clock = [Diagnostics.Stopwatch]::StartNew()
  $begun = Get-Stamp
  while ((Get-Stamp) -eq $begun) { if ($clock.Elapsed.TotalSeconds -gt 120) { throw 'no second result in 2 min' }; Start-Sleep -Milliseconds 5 }
  "from the first save to the last: $([int]$clock.ElapsedMilliseconds) ms"
  $code = Wait-Mic $since
  "the task exited with $code"
  $null = Read-Result 'the task to its end' @{ by_task = $true; ended = $true }

  '== 4c. the same task, ended in the middle'
  Set-OtherDll
  $since = Get-Date
  $old = Get-Stamp
  Start-Mic
  while ((Get-Stamp) -eq $old) { if ((Get-Date) -gt $since.AddSeconds(120)) { throw 'no result in 2 min' }; Start-Sleep -Milliseconds 5 }
  $clock = [Diagnostics.Stopwatch]::StartNew()
  (Get-Mic).Stop(0)
  "ended $([int]$clock.ElapsedMilliseconds) ms after the first save"
  $code = Wait-Mic $since
  "the task says 0x$('{0:X}' -f $code)"
  if ($code -ne 0x41306) { $bad += "the task ended with $code, not 0x41306, ended by the user" }
  if (-not (Wait-Until 30 { -not (Get-Process ritmelli -ErrorAction SilentlyContinue) })) { $bad += 'ritmelli.exe still runs' }
  Start-Sleep 10
  $cut = Read-Result 'the task ended in the middle' @{ by_task = $true; ended = $false }
  $names = @($cut.PSObject.Properties.Name | Sort-Object) -join ' '
  if ($names -ne 'at by_task ended version') { $bad += "the keys are $names" }

  '== the task again: the new result replaces the cut one'
  $since = Get-Date
  Start-Mic
  "the task exited with $(Wait-Mic $since)"
  $null = Read-Result 'the task again' @{ by_task = $true; ended = $true }

  '== 4a again, over an app that is there, as machine_setup.ps1 does'
  $log = "$logs\no-dll-over.log"
  Install $NoDll 9 $log
  "exit 9: $((Select-String -LiteralPath $log -Pattern 'mic filter: ' | Select-Object -First 1).Line)"
  $r = Read-Result 'no DLL, over the app' @{ by_task = $false; ended = $true; ok = $false }
  if ($r.fault.fault.type -ne 'FileNotFoundError') { $bad += "the fault is $($r.fault.fault.type)" }

  '== 5. the uninstall, with the result there'
  "microfone\ before: $(@(Get-ChildItem -LiteralPath "$app\microfone" -Recurse -Force).Name -join ', ')"
  $ran = @(Invoke-Uninstall $app "$logs\uninstall.log")
  $ran | ForEach-Object { "  ran $_" }
  if (Get-Busy $app) { $bad += 'the uninstaller still runs after 5 min' }
  $diff = @(Compare-State $before (Read-State $app) '') -notmatch '^hook'
  $folders = @(Get-ChildItem -Path "$env:ProgramFiles\Ritmelli*" -ErrorAction SilentlyContinue)
  $mic = if (Test-Path -LiteralPath $TreeKey) { "there, with $((Get-Item -LiteralPath $TreeKey).ValueCount) values and $((Get-Item -LiteralPath $TreeKey).SubKeyCount) keys" } else { 'gone' }
  "app folders left: $($folders.Count); lines changed since before the first setup: $($diff.Count); the mic key: $mic"
  if ($folders -or $diff -or $mic -match 'with [1-9]| [1-9]\d* keys') { $bad += "left: $($folders.FullName) $($diff -join '; ') $mic" }
} catch {
  "FAILED at line $($_.InvocationInfo.ScriptLineNumber): $_"
  Get-ChildItem -LiteralPath $logs -Filter '*.log' | ForEach-Object { "--- $($_.Name)"; Get-Content -LiteralPath $_.FullName -Tail 15 }
  throw
} finally {
  Remove-TestHook
}
if ($bad) { $bad | ForEach-Object { "WRONG $_" }; throw 'items 4 and 5: WRONG' }
'ITEMS 4 AND 5: OK'
exit 0
