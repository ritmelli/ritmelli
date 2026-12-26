# The raw voice area of a filter on a real PC. It notes the installed version, installs -Tested, opens its app on a data
# folder of its own, and holds the microphone open itself to the end, so that the filter lives on once the app closes.
# Without the area it stops there and exits with 1. With it, it goes through seven points, each with its PASS line, for
# a little over an hour. Then, also when a step fails, it puts the noted version back and compares the PC with what it
# was. As administrator, in the 64-bit PowerShell of the person who is logged on, with Ritmelli closed, its filter on
# every microphone and the room quiet. The PC needs uv. Windows may ask before it opens a downloaded -Tested: answer it.
#   raw_voice_area.ps1 -Tested <setup> -Published <published setup of the installed version>
# The sound stops for some seconds when the filter DLL changes, there and back. The note is on the disk before the first
# change, and while it is there a run only puts the PC back, with or without arguments. The exit code is 0 when all
# passed, 1 when something failed and the PC is as it was, and 2 when it is not: the note stays, and each run tries
# again. After a Ctrl+C it can be 0 and says nothing: read the last lines. When the same "back: FAIL" lines come back,
# something else may have changed what they name: look, and delete RawVoiceArea of Program Files by hand.
# It prints counts and levels, never the name or the id of a device, and no sample of the microphone leaves the memory.
# A setup that fails, or a run that dies during one, leaves the log of the setup in %TEMP%: that log names devices.
#Requires -RunAsAdministrator
param([string]$Tested, [string]$Published)
$ErrorActionPreference = 'Stop'
# Install, Get-Listeners, Send-Command, and from crossing_photo.ps1 the state of the PC, its maps and the registry names
. "$PSScriptRoot\test_build.ps1"
$Root = (Resolve-Path "$PSScriptRoot\..\..").Path
$Ring, $Area = 'ring', 'raw_voice' | ForEach-Object { Get-Content -LiteralPath "$Root\filter\abi\$_.layout.json" -Raw | ConvertFrom-Json }
# Only an administrator changes this folder, which holds a setup and a DLL that run on the way back.
$Proof = Resolve-Proof "$env:ProgramFiles\RawVoiceArea"
$Pc, $NoManifest, $LocalService = 'http://127.0.0.1:8799', 'http://127.0.0.1/', 'S-1-5-19'
# What the note keeps of Read-State as it is: nothing that holds the id of a microphone.
$Noted = 'app|', 'exe', 'reg|', 'hook', 'task|', 'firewall', 'link|', 'dll', 'tree|_sources', 'tree|_dll_sha256'
# And as one SHA-256 for each group, by the word before the first | of a key
$Hashed = [ordered]@{ 'the microphones' = 'fx', 'props', 'saved'; 'the voice files' = 'vozes'; 'the data folder' = 'local' }
Add-Type -Namespace RawVoiceArea -Name Native -MemberDefinition @'
[DllImport("kernel32.dll")] public static extern long GetTickCount64();
[DllImport("advapi32.dll")] public static extern bool OpenProcessToken(IntPtr process, int access, out Microsoft.Win32.SafeHandles.SafeAccessTokenHandle token);
'@
# The child that holds the microphone with the hash of its argument, in the shared mode of Windows, as the app does. For
# each line it reads it gives the level at the pitch of the test tone, in dBFS, of the loudest 20 ms since the line before,
# or none when no sound came. It ends as its stdin closes, so also when this script is killed, and Ctrl+C does not end it.
# With no argument it counts the microphones that a setup would change. It has no double quote: it goes inside a pair.
$Hold = @'
import signal, sys
from collections import deque
import numpy as np
import sounddevice as sd
from ritmelli.audio.messages import RATE
from ritmelli.audio.tuning import TONE_HZ
from ritmelli.machine.mic_slots import CAPTURE_KEY, _gone, has_filter, microphones
from ritmelli.ports.sound_device.wasapi import _enhanced, target_of_mic
if len(sys.argv) == 1: sys.exit(print(sum(not (_gone(rf'{CAPTURE_KEY}\{e}') or has_filter(e) and _enhanced(e)) for e, *_ in microphones())))
signal.signal(signal.SIGINT, signal.SIG_IGN)
FRAMES = RATE // 50
WAVE = np.exp(-2j * np.pi * TONE_HZ * np.arange(FRAMES) / RATE)
levels = deque()
def heard(block, *_):
    levels.append(2 * abs(block.mean(axis=1) @ WAVE) / FRAMES)
api = next(i for i, each in enumerate(sd.query_hostapis()) if 'WASAPI' in each['name'])
inputs = [(i, d['max_input_channels'], d['name']) for i, d in enumerate(sd.query_devices()) if d['hostapi'] == api]
found = [(i, channels) for i, channels, name in inputs if channels and target_of_mic(name) == int(sys.argv[1])]
if len(found) != 1: sys.exit(print(len(found), 'microphones of Windows have the hash of the target, not one'))
with sd.InputStream(RATE, FRAMES, *found[0], 'float32', extra_settings=sd.WasapiSettings(auto_convert=True), callback=heard):
    print('open', flush=True)
    for _ in sys.stdin:
        came = [levels.popleft() for _ in range(len(levels))]
        print(f'{20 * np.log10(max(*came, 1e-5)):.1f}' if came else 'none', flush=True)
'@

function Get-Offset($Struct, [string]$Field) {
  $found = @($Struct.fields | Where-Object name -eq $Field)
  if ($found.Count -ne 1) { throw "the layout has $($found.Count) fields $Field, not one" }
  [long]$found[0].offset
}

# Gives nothing when no process holds that memory. A refusal, or another failure, is an error.
function Use-Map($Layout, $Struct, [string]$Access, [scriptblock]$Do) {
  try { $map = [IO.MemoryMappedFiles.MemoryMappedFile]::OpenExisting($Layout.map, "$Access, ReadPermissions") }
  catch [IO.FileNotFoundException] { return }
  try {
    $view = $map.CreateViewAccessor(0, $Struct.size, $Access)
    try { & $Do $view $map } finally { $view.Dispose() }
  } finally { $map.Dispose() }
}

# It leaves out the blocks that the filter may have written over during the copy, as raw_voice.h asks. It gives nothing
# when the area is not there, or has no magic yet: the filter writes it last.
function Read-Area {
  Use-Map $Area $Area.RawVoiceArea 'Read' { param($view, $map)
    $all, $one, $most = $Area.RawVoiceArea, $Area.RawVoiceBlock, $Area.constants.RAW_VOICE_BLOCKS
    $magic, $version = $view.ReadUInt32((Get-Offset $all 'magic')), $view.ReadUInt32((Get-Offset $all 'version'))
    if (-not $magic) { return }
    if ($magic -ne $Area.magic -or $version -ne $Area.version) { throw "the area has the magic $magic and the version $version, not those of its layout" }
    $count, $first, $fields = (Get-Offset $all 'written'), (Get-Offset $all 'blocks'), @{}
    foreach ($f in 'permission', 'microphone', 'rate', 'frames') { $fields[$f] = Get-Offset $one $f }
    $written = $view.ReadInt64($count)
    $blocks = @(for ($n = [math]::Max(0, $written - $most); $n -lt $written; $n++) {
      $block = @{ n = $n }
      foreach ($f in $fields.Keys) { $block[$f] = $view.ReadUInt32($first + ($n % $most) * $one.size + $fields[$f]) }
      $block
    })
    $again = $view.ReadInt64($count)
    [pscustomobject]@{ Written = $written; Blocks = @($blocks | Where-Object { $again - $_.n -lt $most })
      Owner = $map.GetAccessControl().GetOwner([Security.Principal.SecurityIdentifier]).Value }
  }
}

# What the app writes as it closes. An app that died, or this script, may have left another value.
function Clear-Ring {
  $read = Use-Map $Ring $Ring.MicFxAnel 'ReadWrite' { param($view)
    $places = 'pista_reservado', 'alvo' | ForEach-Object { Get-Offset $Ring.MicFxAnel $_ }
    foreach ($at in $places) { $view.Write($at, [uint32]0) }
    Start-Sleep -Milliseconds 200
    ($places | ForEach-Object { $view.ReadUInt32($_) }) -join ' and '
  }
  if ($read -and $read -ne '0 and 0') { throw "the permission and the target read $read in the ring, not 0: something else writes there" }
  Write-Host "ring: $(if ($read) { "the permission and the target read $read" } else { 'gone, with its permission and its target: no program holds a microphone' })"
}

function Get-Version([string]$Setup) {
  $v = (Get-Item -LiteralPath $Setup).VersionInfo
  "$($v.ProductMajorPart).$($v.ProductMinorPart).$($v.ProductBuildPart)"
}

# Runs a setup and gives how many devices it checked after the audio restarted, 0 when the audio did not restart
function Invoke-Setup([string]$File, [string]$Name) {
  $log = Join-Path $env:TEMP "raw-voice-area-$Name.log"
  try { $null = Install $File 0 $log } catch { throw "$_ (%TEMP%\raw-voice-area-$Name.log)" }
  $checked = Select-String -LiteralPath $log -Pattern ' aparelhos: devices: (\d+) checked' | Select-Object -First 1
  Remove-Item -LiteralPath $log
  if ($checked) { [int]$checked.Matches[0].Groups[1].Value } else { 0 }
}

# The devices that give no sound now, and as closed those that do not open. _mudos keeps one after its cable was pulled.
function Get-SilentDevices {
  $child = [Diagnostics.Process]::Start([Diagnostics.ProcessStartInfo]@{ FileName = "$App\ritmelli.exe"; Arguments = '--microfone confere'; UseShellExecute = $false; RedirectStandardOutput = $true })
  $said = $child.StandardOutput.ReadToEndAsync()
  if (-not ($said.Wait(60000) -and $child.WaitForExit(10000))) { $child.Kill(); throw 'the check of the devices by ritmelli.exe did not end in a minute: a driver may hold it' }
  $check = $said.Result | ConvertFrom-Json
  if (-not $check.checked) { throw 'ritmelli.exe checked no device' }
  @($check.silent) + @($check.failed | ForEach-Object { "closed $_" })
}

function Get-Sha([string[]]$Lines) {
  [Array]::Sort($Lines, [StringComparer]::Ordinal)
  [BitConverter]::ToString([Security.Cryptography.SHA256]::Create().ComputeHash([Text.Encoding]::UTF8.GetBytes($Lines -join "`n")))
}

# Those the note does not have in the same state, silent or closed, from before the first change
function Select-NewSilent([string[]]$Names) { $Names | Where-Object { $_ -and $note['silent'] -notmatch (Get-Sha $_) } }

# The part of a state that the note keeps
function Get-Kept($State) {
  $kept = [ordered]@{}
  foreach ($k in $State.Keys) { if ($Noted | Where-Object { $k.StartsWith($_) }) { $kept[$k] = $State[$k] } }
  foreach ($group in $Hashed.Keys) {
    $kept[$group] = Get-Sha @($State.Keys | Where-Object { $_.Split('|')[0] -in $Hashed[$group] } | ForEach-Object { "$_ $($State[$_])" })
  }
  $kept
}

# A shutdown before the window shows closes nothing, and the app of a run that died may not even listen yet: it asks
# again until the app is gone.
function Close-App {
  $gone = Wait-Until 120 {
    if (-not (Get-Busy $App)) { return $true }
    try { $null = Send-Command $Pc 'shutdown' -Timeout 10 } catch { $false }
  }
  if (-not $gone) { throw "still running after 120 s of asking it to shut down: $((Get-Busy $App).Name -join ', '). End it by hand" }
}

function Read-Mic([int]$Seconds) {
  $line = $Mic.StandardOutput.ReadLineAsync()
  if (-not $line.Wait(1000 * $Seconds)) { throw "the child that holds the microphone said nothing in $Seconds s" }
  if (-not $line.Result) { throw 'the child that holds the microphone ended' }
  $line.Result
}

function Open-Mic([uint32]$Target) {
  $child = @{ FileName = 'uv'; Arguments = "run --project `"$Root`" python -c `"$Hold`" $Target"; UseShellExecute = $false; RedirectStandardInput = $true; RedirectStandardOutput = $true }
  $script:Mic = [Diagnostics.Process]::Start([Diagnostics.ProcessStartInfo]$child)
  if (($said = Read-Mic 60) -ne 'open') { throw $said }
}

function Read-Level {
  try { $Mic.StandardInput.WriteLine() } catch { $null = 'the child ended, as Read-Mic says' }
  $said = Read-Mic 10
  if ($said -eq 'none') { throw 'no sound of the microphone came since the last level, not even silence' }
  [double]$said
}

# By its command line it also finds the child of a run that died.
function Close-Mic {
  if ($Mic) { try { $Mic.StandardInput.Close() } catch { $null = 'a child that died has no stdin to close' } }
  $gone = Wait-Until 20 { -not (Get-CimInstance Win32_Process -Filter "Name LIKE 'python%'" | Where-Object CommandLine -like '*target_of_mic*') }
  if (-not $gone) { throw 'the child that holds it still runs 20 s after its stdin closed: end that python.exe by hand' }
}

# Each step runs alone, so one that fails does not skip the next. It gives what is not back.
function Restore-Pc {
  $steps = [ordered]@{
    'the setup of a run that died' = { if (-not (Wait-Until 900 { -not (Get-Busy $App | Where-Object Name -ne 'ritmelli.exe') })) { throw 'it still runs after 15 min' } }
    'the app' = { Close-App }; 'the ring' = { Clear-Ring }; 'the microphone' = { Close-Mic }
    'the setup' = { $null = Invoke-Setup "$Proof\Ritmelli-$($note['exe'])-setup.exe" 'back' }
    # The noted DLL is older than its version when an update kept it, for its sources were the same: the setup brings another.
    'the filter DLL' = {
      $dll = "$App\microfone\micfx.dll"
      if ((Get-FileHash -LiteralPath $dll -ErrorAction SilentlyContinue).Hash -eq $note['dll']) { return }
      Stop-Service audiosrv -Force -NoWait
      if (-not (Wait-Until 60 { (Get-Service audiosrv).Status -eq 'Stopped' })) { throw 'the audio service did not stop in 60 s: a driver may hold it' }
      Copy-Item -LiteralPath "$Proof\micfx.dll" $dll -Force
      foreach ($n in '_sources', '_dll_sha256') { Set-ItemProperty -LiteralPath $TreeKey -Name $n -Value ($note["tree|$n"] -replace $Kind) }
    }
    # However that ended, or when a run died in it. Start-Service has no limit, and fails while the service still stops.
    'the audio' = {
      $runs = Wait-Until 60 { $audio = Get-Service audiosrv; if ($audio.Status -eq 'Stopped') { $audio.Start() }; $audio.Status -eq 'Running' }
      if (-not $runs) { throw 'the audio service did not start in 60 s: restart the PC' }
    }
    'the hook' = {
      $was = $note['hook|Manifesto']
      if ($was) { $null = New-ItemProperty -LiteralPath $HookKey -Name Manifesto -Value ($was -replace $Kind) -PropertyType $was.Split(':')[0] -Force }
      else { Remove-ItemProperty -LiteralPath $HookKey -Name Manifesto -ErrorAction SilentlyContinue }
      if (-not $note['hook']) { Remove-Item -LiteralPath $HookKey -ErrorAction SilentlyContinue }
    }
    'the comparison' = {
      Compare-State $note (Get-Kept (Read-State $App)) ($Noted + $Hashed.Keys)
      $new = @(Select-NewSilent (Get-SilentDevices))
      if ($new) { "$($new.Count) devices went silent or no longer open: close the program that may hold each, or pull its cable and plug it back in" }
    }
  }
  foreach ($name in $steps.Keys) { try { & $steps[$name] } catch { "${name}: $_" } }
}

# Another run would put the PC back under this one.
$lock = [IO.FileStream]::new("$Proof.lock", 'OpenOrCreate', [IO.FileAccess]::ReadWrite, 'None', 1, [IO.FileOptions]::DeleteOnClose)
$failed, $bad, $Mic, $watch, $at = $null, @(), $null, $null, 'note'
try {
  if (Test-Path -LiteralPath "$Proof\note.json") { throw 'another run left its note: this one only puts the PC back' }
  if (-not $Tested -or -not $Published) { throw 'give two setups: -Tested <setup> -Published <published setup of the installed version>' }
  $App = "$((Get-Values $Is1)['Inno Setup: App Path'])" -replace $Kind
  if (-not $App) { throw 'Ritmelli is not installed' }
  # It may take minutes the first time, and nothing waits for it here.
  $bare = uv run --project $Root python -c $Hold
  if ($LASTEXITCODE) { throw "the Python of this checkout cannot hold a microphone: uv run exited with $LASTEXITCODE" }
  if ($bare -ne 0) { throw "a setup would put the filter or the audio enhancements on $bare microphones that lack them, and no setup takes them off again: run the -Published setup by hand first" }
  if ((Get-Busy $App) -or (Get-Listeners)) { throw 'Ritmelli, its setup or its update runs, or 8799 is taken: close it, or wait for it' }
  $version = Get-Version $Tested
  $before = Read-State $App
  if ((Get-Version $Published) -ne $before['exe']) { throw "-Published is the setup of $(Get-Version $Published), and $($before['exe']) is installed" }
  if (-not ($before['dll'] -and $before['tree|_sources'] -and $before['tree|_dll_sha256'])) { throw 'the installed version has no filter DLL, or no saved digest of it' }
  if (Test-Path -LiteralPath $Proof) { Remove-Item -LiteralPath $Proof -Recurse -Force }
  $null = New-Item -ItemType Directory $Proof
  # By this name Get-Busy knows a setup. With the mark of a download, Windows could ask before the way back opens it.
  Copy-Item -LiteralPath $Published "$Proof\Ritmelli-$($before['exe'])-setup.exe" -PassThru | Unblock-File
  Copy-Item -LiteralPath "$App\microfone\micfx.dll" "$Proof\micfx.dll"
  $note = Get-Kept $before
  $note['silent'] = @(Get-SilentDevices | ForEach-Object { Get-Sha $_ }) -join ' '
  if ((Get-Busy $App) -or (Get-Listeners)) { throw 'Ritmelli or its update started while this read the PC, or 8799 was taken: close it, or wait for it' }
  Save-Map $note 'note.partial'
  $file = [IO.File]::Open("$Proof\note.partial", 'Open')
  try { $file.Flush($true) } finally { $file.Dispose() }
  Move-Item -LiteralPath "$Proof\note.partial" "$Proof\note.json"
  "note: $($before['exe']), the filter DLL $($before['dll']), _sources $($before['tree|_sources']), the hook $(if ($before['hook']) { 'there' } else { 'absent' })"

  $at = 'setup'
  $last = (Get-WinEvent -LogName Application -MaxEvents 1).RecordId
  if (-not $before['hook']) { $null = New-Item -Path $HookKey }
  $null = New-ItemProperty -LiteralPath $HookKey -Name Manifesto -Value $NoManifest -PropertyType String -Force
  $watch = Start-Job { while ($true) {
    if ((Get-Service audiosrv).Status -ne 'Running') { (Measure-Command { while ((Get-Service audiosrv).Status -ne 'Running') { Start-Sleep -Milliseconds 50 } }).TotalSeconds }
    Start-Sleep -Milliseconds 50
  } }
  $checked = Invoke-Setup $Tested 'tested'
  Start-Sleep 1
  $stopped = [math]::Round([double](Receive-Job $watch | Measure-Object -Sum).Sum, 1)
  Remove-Job $watch -Force
  $watch = $null
  $exe = (Get-Item -LiteralPath "$App\ritmelli.exe").VersionInfo.ProductVersion
  if ($exe -ne $version) { throw "after the setup of $version, ritmelli.exe is $exe" }
  "setup: $version is installed, and the audio service was down for $stopped s"

  $at = 'area'
  # As administrator, which the shortcut does not, and on a data folder of its own. Point 6 has the rights of the person.
  $kept = $env:LOCALAPPDATA, $env:XDG_CACHE_HOME
  try {
    $env:LOCALAPPDATA, $env:XDG_CACHE_HOME = 'local', 'cache' | ForEach-Object { (New-Item -ItemType Directory "$Proof\draft\$_").FullName }
    Start-Process -FilePath "$App\ritmelli.exe" -WorkingDirectory $App
  } finally { $env:LOCALAPPDATA, $env:XDG_CACHE_HOME = $kept }
  if (-not (Wait-Until 90 { try { (Send-Command $Pc 'focus_window' -Timeout 5).StatusCode -eq 200 } catch { $false } })) { throw 'the app showed no window in 90 s' }
  $target = Wait-Until 60 { Use-Map $Ring $Ring.MicFxAnel 'Read' { param($view) $view.ReadUInt32((Get-Offset $Ring.MicFxAnel 'alvo')) } }
  if (-not $target) { throw 'in 60 s the app gave the ring no target, so no filter is ready on its microphone' }
  Open-Mic $target
  if (-not (Wait-Until 10 { Read-Area })) { throw "the area is not there: the filter has the ring and its target, and made no $($Area.map) in 10 s" }
  "area: the filter made $($Area.map)"

  $at = '1'
  $dll = (Get-FileHash -LiteralPath "$App\microfone\micfx.dll").Hash
  if ($dll -ne (Get-FileHash -LiteralPath "$App\_internal\microfone\micfx.dll").Hash) { throw "the filter DLL is $dll, not the one of the setup" }
  $loaded = @(Get-Process audiodg | Where-Object { Select-String -Path "$App\microfone\log\micfx.log*" -Pattern "pid $($_.Id): carregada$" -Quiet })
  if (-not $loaded) { throw 'the log of the filter has no carregada of an audiodg.exe that runs' }
  "1: PASS: the filter DLL is $dll, the one of the setup, and $($loaded.Count) audiodg.exe loaded it"

  $at = '3'
  $new = @(Select-NewSilent ((Get-Item -LiteralPath $TreeKey).GetValue('_mudos')))
  if (-not $checked -or $new) { throw "the setup checked $checked devices, with $($new.Count) new silent ones" }
  "3: PASS: the setup checked $checked devices, with no new silent one"

  $at = '7'
  if (-not $stopped) { throw 'the watch of the audio service saw no stop' }
  "7: PASS: the sound stopped for $stopped s"

  $at = '4'
  $sent, $heard, $clock = 0, @(), [Diagnostics.Stopwatch]::StartNew()
  while ($clock.Elapsed.TotalMinutes -lt 60) {
    Start-Sleep 7
    $null = Read-Level
    Start-Sleep 1
    $quiet = Read-Level
    $null = Send-Command $Pc 'play_test_tone'
    $sent++
    Start-Sleep 2
    if (($tone = Read-Level) -ge $quiet + 10) { $heard += $tone }
  }
  if ($heard.Count -lt 0.9 * $sent) { throw "$($heard.Count) of $sent tones reached the microphone 10 dB over the second before, and 9 of 10 must" }
  $levels = $heard | Measure-Object -Minimum -Maximum
  "4: PASS: in 60 min, $($heard.Count) of $sent tones reached the microphone, from $($levels.Minimum) to $($levels.Maximum) dBFS"

  $at = '5'
  if (($idle = (Read-Area).Written) -ne 0) { throw "with the app open and no session, the filter wrote '$idle' blocks, not 0" }
  Close-App
  [uint32]$permission = Get-Random -Minimum 1 -Maximum ([int]::MaxValue)
  try {
    Use-Map $Ring $Ring.MicFxAnel 'ReadWrite' { param($view)
      $beat, $goal, $allowed = 'batida_app', 'alvo', 'pista_reservado' | ForEach-Object { Get-Offset $Ring.MicFxAnel $_ }
      $clock = [Diagnostics.Stopwatch]::StartNew()
      while ($clock.Elapsed.TotalSeconds -lt 10) {
        $view.Write($beat, [RawVoiceArea.Native]::GetTickCount64())
        $view.Write($goal, $target)
        $view.Write($allowed, $permission)
        Start-Sleep -Milliseconds 20
      }
    }
  } finally { Clear-Ring }
  $got = Read-Area
  if (-not $got) { throw 'the area is gone: the filter let it go, or no program holds the microphone any more' }
  Start-Sleep 1
  if (($later = (Read-Area).Written) -ne $got.Written) { throw "the blocks written went from '$($got.Written)' to '$later' in the second after the permission went" }
  $wrong = @($got.Blocks | Where-Object { $_.permission -ne $permission -or $_.microphone -ne $target })
  if (-not $got.Blocks -or $wrong) { throw "of the last $($got.Blocks.Count) blocks, $($wrong.Count) have another permission or microphone" }
  $seconds = [math]::Round($got.Written * $got.Blocks[0].frames / $got.Blocks[0].rate, 1)
  if ($seconds -lt 5) { throw "in 10 s with a permission the filter wrote $seconds s" }
  if ($got.Owner -ne $LocalService) { throw "the owner of the area is $($got.Owner), not $LocalService" }
  "5: PASS: 0 blocks with no session; in 10 s with a permission $($got.Written), $seconds s, the last $($got.Blocks.Count) with it and the hash of the microphone, by $LocalService"

  $at = '6'
  $shell = Get-Process explorer | Where-Object SessionId -eq (Get-Process -Id $PID).SessionId | Select-Object -First 1
  $token, $duplicateAndQuery, $person = $null, 0x0A, @{}
  if (-not $shell -or -not [RawVoiceArea.Native]::OpenProcessToken($shell.Handle, $duplicateAndQuery, [ref]$token)) { throw 'explorer.exe of this session gave no token of the person' }
  [Security.Principal.WindowsIdentity]::RunImpersonated($token, [Action]{
    $person.read = (Read-Area).Written
    try { [IO.MemoryMappedFiles.MemoryMappedFile]::OpenExisting($Area.map, 'Write').Dispose() }
    catch [UnauthorizedAccessException] { $person.refused = $true }
    try { [IO.MemoryMappedFiles.MemoryMappedFile]::OpenExisting($Ring.map, 'ReadWrite').Dispose() } catch { $person.ring = "$_" }
  })
  if ($person.read -ne $got.Written -or -not $person.refused -or $person.ring) { throw "the person read $($person.read) blocks of $($got.Written), and was refused to write: $([bool]$person.refused). The ring for the person: $(if ($person.ring) { $person.ring } else { 'opens' })" }
  '6: PASS: the person reads the area, is refused to write it, and opens the ring to read and write'

  $at = '2'
  # The last record from before the setup comes too: without it the log was cleared, and says nothing.
  $events = @(Get-WinEvent -LogName Application -FilterXPath "*[System[EventRecordID >= $last]]" -ErrorAction SilentlyContinue)
  if ($events.RecordId -notcontains $last) { throw 'the event log lost its records from before the setup' }
  $errors = @($events | Where-Object { $_.Level -in 1, 2 -and $_.RecordId -ne $last -and $_.ToXml() -match 'audiodg\.exe' })
  if ($errors) { throw "$($errors.Count) errors of audiodg.exe in the event log" }
  "2: PASS: no error of audiodg.exe in the $($events.Count - 1) events since the setup"
} catch {
  $failed = "${at}: $_"
  "${at}: FAIL: $_ (line $($_.InvocationInfo.ScriptLineNumber))"
} finally {
  # From here on a pressed Ctrl+C is a key like another. It would end the way back halfway, and leave the lock taken.
  try { [Console]::TreatControlCAsInput = $true } catch { $null = 'no console to press it in' }
  try { if ($watch) { Remove-Job $watch -Force } } catch { $null = 'it ends with this process' }
  if (Test-Path -LiteralPath "$Proof\note.json") {
    try {
      $note = Read-Map 'note.json'
      if (-not ($App = Get-App $note)) { throw 'it does not say where the app is' }
      Write-Host "putting $($note['exe']) back, which takes some minutes: do not close this window"
      $bad = @(Restore-Pc)
    } catch { $bad = @("the note: it is empty, cut short or cannot be read, so nothing was changed: $("$_".Split('{')[0])") }
    # After a Ctrl+C a line for the pipeline would end this block, so from here on each goes to the console.
    if (-not $bad) { Write-Host "back: $($note['exe']), the filter DLL $($note['dll']), _sources $($note['tree|_sources']) and the hook are as in the note" }
  }
  # The data folder of the app first: while something holds a file of it, the note stays.
  foreach ($folder in "$Proof\draft", $Proof) {
    $gone = $bad -or (Wait-Until 30 { Remove-Item -LiteralPath $folder -Recurse -Force -ErrorAction SilentlyContinue; -not (Test-Path -LiteralPath $folder) })
    if (-not $gone) { $bad = @("$folder is still there") }
  }
  foreach ($b in $bad) { Write-Host "back: FAIL: $b" }
  if ($bad) { Write-Host "raw_voice_area: the PC is not as it was: run this again. When it says the same, look at what those lines name, and delete $Proof by hand" }
  $lock.Dispose()
  try { [Console]::TreatControlCAsInput = $false } catch { $null = 'no console' }
  if ($bad) { exit 2 }
}
if ($failed) { "raw_voice_area: FAIL at $failed"; exit 1 }
'raw_voice_area: PASS, points 1 to 7'
