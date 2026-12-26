# The raw voice area of a filter on a real PC. It notes the installed version, installs -Tested, opens its app on a data
# folder of its own, and holds the microphone open itself to the end, so that the filter lives on once the app closes.
# Without the area it stops there and exits with 1, as with every setup whose filter does not make one. With it, it goes
# through seven points, each with its PASS line. Then, also when a step fails, it puts the noted version back and
# compares the PC with what it was. As administrator, in the 64-bit PowerShell of the person who is logged on, with
# Ritmelli closed and the room quiet:
#   raw_voice_area.ps1 -Tested <setup> -Published <published setup of the installed version> [-Minutes 60]
# The sound of the PC stops for some seconds when the filter DLL changes, on the way there and on the way back.
# The note is on the disk before the first change. After a run that died, the next one only puts the PC back, with or
# without arguments, and exits with 1. The exit code is 0 when all passed, 1 when something failed and the PC is as it
# was, and 2 when it is not: the note stays, and another run tries again.
# It prints counts and levels, never the name or the id of a device, and no sample of the microphone leaves the memory.
# A setup that fails, or a run that dies during one, leaves the log of the setup in %TEMP%: that log names devices.
#Requires -RunAsAdministrator
param([string]$Tested, [string]$Published, [ValidateRange(1, 600)][int]$Minutes = 60)
$ErrorActionPreference = 'Stop'
# Install, Get-Listeners, Send-Command, and from crossing_photo.ps1 the state of the PC, its maps and the registry names
. "$PSScriptRoot\test_build.ps1"
$Root = "$PSScriptRoot\..\.."
$Ring, $Area = 'ring', 'raw_voice' | ForEach-Object { Get-Content -LiteralPath "$Root\filter\abi\$_.layout.json" -Raw | ConvertFrom-Json }
$Hz = [double](Select-String -LiteralPath "$Root\src\ritmelli\audio\tuning.py" -Pattern '^TONE_HZ = Constant\(([\d.]+),').Matches[0].Groups[1].Value
# Only an administrator changes this folder, which holds a setup and a DLL that run on the way back.
$Proof = Resolve-Proof "$env:ProgramFiles\RawVoiceArea"
$Pc, $NoManifest, $LocalService = 'http://127.0.0.1:8799', 'http://127.0.0.1/', 'S-1-5-19'
# What the note keeps of Read-State: nothing that holds the id of a microphone.
$Noted = 'app|', 'exe', 'reg|', 'hook', 'task|', 'firewall', 'link|', 'dll', 'tree|_sources', 'tree|_dll_sha256'
Add-Type @'
using System;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;

public static class AreaProof {
  const int Rate = 48000, Frames = 960, Done = 1, EndpointId = 0x811, EndpointIdSize = 0x812;
  [StructLayout(LayoutKind.Sequential, Pack = 2)]
  public struct Format { public short Tag, Channels; public int Rate, Bytes; public short Align, Bits, Extra; }
  [StructLayout(LayoutKind.Sequential)]
  public struct Header { public IntPtr Data; public int Length, Recorded; public IntPtr User; public int Flags, Loops; public IntPtr Next, Reserved; }
  [DllImport("winmm.dll")] static extern int waveInGetNumDevs();
  [DllImport("winmm.dll")] static extern int waveInMessage(IntPtr device, int message, ref IntPtr size, IntPtr none);
  [DllImport("winmm.dll", CharSet = CharSet.Unicode)] static extern int waveInMessage(IntPtr device, int message, StringBuilder id, IntPtr size);
  [DllImport("winmm.dll")] static extern int waveInOpen(out IntPtr stream, int device, ref Format format, IntPtr callback, IntPtr instance, int flags);
  [DllImport("winmm.dll")] static extern int waveInPrepareHeader(IntPtr stream, IntPtr header, int size);
  [DllImport("winmm.dll")] static extern int waveInAddBuffer(IntPtr stream, IntPtr header, int size);
  [DllImport("winmm.dll")] static extern int waveInStart(IntPtr stream);
  [DllImport("winmm.dll")] static extern int waveInReset(IntPtr stream);
  [DllImport("winmm.dll")] static extern int waveInClose(IntPtr stream);
  [DllImport("kernel32.dll")] public static extern long GetTickCount64();
  [DllImport("advapi32.dll")] public static extern bool OpenProcessToken(IntPtr process, int access, out IntPtr token);
  static readonly object gate = new object();
  static readonly int size = Marshal.SizeOf(typeof(Header));
  static IntPtr stream; static Thread reader; static volatile bool closing; static double loudest;
  // MicFxHash of filter/apo/anel.h, on the "{guid}" of an endpoint
  public static uint Hash(string guid) {
    uint hash = 2166136261;
    foreach (char c in guid.ToLowerInvariant()) hash = unchecked((hash ^ (c & 0xFFu)) * 16777619);
    return hash == 0 ? 1 : hash;
  }
  // The recording device of Windows with that hash, by its endpoint "{0.0.1.00000000}.{guid}", or -1
  public static int Find(uint microphone) {
    for (int device = 0; device < waveInGetNumDevs(); device++) {
      IntPtr bytes = IntPtr.Zero;
      if (waveInMessage((IntPtr)device, EndpointIdSize, ref bytes, IntPtr.Zero) != 0) continue;
      StringBuilder id = new StringBuilder((int)bytes);
      if (waveInMessage((IntPtr)device, EndpointId, id, bytes) != 0) continue;
      if (Hash(id.ToString().Substring(id.ToString().LastIndexOf('.') + 1)) == microphone) return device;
    }
    return -1;
  }
  static void Check(int code, string call) { if (code != 0) throw new InvalidOperationException(call + " gave " + code); }
  // Holds the device open, in mono, and keeps the level at hz of the loudest block of 20 ms
  public static void Open(int device, double hz) {
    Format format = new Format { Tag = 1, Channels = 1, Rate = Rate, Bytes = Rate * 2, Align = 2, Bits = 16 };
    Check(waveInOpen(out stream, device, ref format, IntPtr.Zero, IntPtr.Zero, 0), "waveInOpen");
    IntPtr[] headers = new IntPtr[10];
    for (int i = 0; i < headers.Length; i++) {
      headers[i] = Marshal.AllocHGlobal(size + Frames * 2);
      Marshal.StructureToPtr(new Header { Data = headers[i] + size, Length = Frames * 2 }, headers[i], false);
      Check(waveInPrepareHeader(stream, headers[i], size), "waveInPrepareHeader");
      Check(waveInAddBuffer(stream, headers[i], size), "waveInAddBuffer");
    }
    closing = false;
    reader = new Thread(() => Read(headers, hz)) { IsBackground = true };
    reader.Start();
    Check(waveInStart(stream), "waveInStart");
  }
  static void Read(IntPtr[] headers, double hz) {
    short[] block = new short[Frames];
    for (int i = 0; !closing; ) {
      Header header = (Header)Marshal.PtrToStructure(headers[i], typeof(Header));
      if ((header.Flags & Done) == 0) { Thread.Sleep(5); continue; }
      Marshal.Copy(header.Data, block, 0, Frames);
      double level = Measure(block, header.Recorded / 2, hz);
      lock (gate) loudest = Math.Max(loudest, level);
      waveInAddBuffer(stream, headers[i], size);
      i = (i + 1) % headers.Length;
    }
  }
  // The amplitude at hz, from 0 to 1
  public static double Measure(short[] block, int count, double hz) {
    double re = 0, im = 0;
    for (int i = 0; i < count; i++) {
      re += block[i] * Math.Cos(2 * Math.PI * hz * i / Rate);
      im += block[i] * Math.Sin(2 * Math.PI * hz * i / Rate);
    }
    return count == 0 ? 0 : 2 * Math.Sqrt(re * re + im * im) / count / 32768;
  }
  // In dBFS, since the last call. -100 is silence, and also a microphone that gives nothing
  public static double Level() {
    lock (gate) { double level = 20 * Math.Log10(Math.Max(loudest, 1e-5)); loudest = 0; return level; }
  }
  public static void Close() {
    if (reader == null) return;
    closing = true; reader.Join(); reader = null;
    waveInReset(stream); Check(waveInClose(stream), "waveInClose");
  }
}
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

# The blocks ever written, the owner of the memory, and the newest blocks but the oldest one, which the filter may be
# writing over. Nothing when the area is not there, or has no magic yet: the filter writes it last.
function Read-Area {
  Use-Map $Area $Area.RawVoiceArea 'Read' {
    param($view, $map)
    $all, $one, $most = $Area.RawVoiceArea, $Area.RawVoiceBlock, $Area.constants.RAW_VOICE_BLOCKS
    $magic, $version = $view.ReadUInt32((Get-Offset $all 'magic')), $view.ReadUInt32((Get-Offset $all 'version'))
    if (-not $magic) { return }
    if ($magic -ne $Area.magic -or $version -ne $Area.version) { throw "the area has the magic $magic and the version $version, not those of its layout" }
    $written = $view.ReadInt64((Get-Offset $all 'written'))
    $blocks = for ($n = [math]::Max(0, $written - $most + 1); $n -lt $written; $n++) {
      $at = (Get-Offset $all 'blocks') + ($n % $most) * $one.size
      $block = @{}
      foreach ($f in 'permission', 'microphone', 'rate', 'frames') { $block[$f] = $view.ReadUInt32($at + (Get-Offset $one $f)) }
      $block
    }
    [pscustomobject]@{ Written = $written; Blocks = @($blocks); Owner = $map.GetAccessControl().GetOwner([Security.Principal.SecurityIdentifier]).Value }
  }
}

# What the app writes as it closes. An app that died, or this script, may have left another value.
function Clear-Ring {
  $read = Use-Map $Ring $Ring.MicFxAnel 'ReadWrite' {
    param($view)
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

function Get-SilentDevices { if (Test-Path -LiteralPath $TreeKey) { @((Get-Item -LiteralPath $TreeKey).GetValue('_mudos')) -ne $null } }

function Close-App {
  if (Get-Listeners) { $null = Send-Command $Pc 'shutdown' -Timeout 10 }
  if (-not (Wait-Until 60 { -not (Get-Busy $App) })) { throw "still running 60 s after the shutdown: $((Get-Busy $App).Name -join ', ')" }
}

# Each step runs alone, so one that fails does not skip the next. It gives what is not back.
function Restore-Pc {
  $steps = [ordered]@{
    'the setup of a run that died' = { if (-not (Wait-Until 900 { -not (Get-Busy $App | Where-Object Name -ne 'ritmelli.exe') })) { throw 'it still runs after 15 min' } }
    'the app' = { Close-App }; 'the ring' = { Clear-Ring }; 'the microphone' = { [AreaProof]::Close() }
    'the setup' = { $null = Invoke-Setup "$Proof\Ritmelli-$($note['exe'])-setup.exe" 'back' }
    # The noted DLL is older than its version when an update kept it, for its sources were the same: the setup brings another.
    'the filter DLL' = {
      $dll = "$App\microfone\micfx.dll"
      if ((Get-FileHash -LiteralPath $dll -ErrorAction SilentlyContinue).Hash -eq $note['dll']) { return }
      Stop-Service audiosrv -Force
      try { Copy-Item -LiteralPath "$Proof\micfx.dll" $dll -Force } finally { Start-Service audiosrv }
      foreach ($n in '_sources', '_dll_sha256') { Set-ItemProperty -LiteralPath $TreeKey -Name $n -Value ($note["tree|$n"] -replace $Kind) }
    }
    'the hook' = {
      $was = $note['hook|Manifesto']
      if ($was) { $null = New-ItemProperty -LiteralPath $HookKey -Name Manifesto -Value ($was -replace $Kind) -PropertyType $was.Split(':')[0] -Force }
      else { Remove-ItemProperty -LiteralPath $HookKey -Name Manifesto -ErrorAction SilentlyContinue }
      if (-not $note['hook']) { Remove-Item -LiteralPath $HookKey -ErrorAction SilentlyContinue }
    }
    'the comparison' = {
      $now = Read-State $App
      Compare-State $note $now $Noted
      $moved = if ($before) { @(Compare-State $before $now 'fx|', 'props|', 'saved|', 'vozes|', 'local|') }
      if ($moved) { "$($moved.Count) values of the microphones, voice files or files of the data folder are not as they were" }
      $check = & "$App\ritmelli.exe" --microfone confere | Out-String | ConvertFrom-Json
      if (-not $check.checked) { throw 'ritmelli.exe checked no device' }
      $new = @($check.silent | Where-Object { $_ -notin $silentBefore })
      if ($new) { "$($new.Count) devices went silent: pull the cable of each and plug it back in" }
    }
  }
  foreach ($name in $steps.Keys) { try { & $steps[$name] } catch { "${name}: $_" } }
}

# Another run would put the PC back under this one.
$lock = [IO.FileStream]::new("$Proof.lock", 'OpenOrCreate', [IO.FileAccess]::ReadWrite, 'None', 1, [IO.FileOptions]::DeleteOnClose)
$failed, $bad, $before, $watch, $at = $null, @(), $null, $null, 'note'
try {
  $silentBefore = @(Get-SilentDevices)
  if (Test-Path -LiteralPath "$Proof\note.json") { throw 'a run died before its way back: this one only puts the PC back' }
  if (-not $Tested -or -not $Published) { throw 'give two setups: -Tested <setup> -Published <published setup of the installed version>' }
  $App = "$((Get-Values $Is1)['Inno Setup: App Path'])" -replace $Kind
  if (-not $App) { throw 'Ritmelli is not installed' }
  if ((Get-Busy $App) -or (Get-Listeners)) { throw 'Ritmelli, its setup or its update runs, or 8799 is taken: close it, or wait for it' }
  $version = Get-Version $Tested
  $before = Read-State $App
  if ((Get-Version $Published) -ne $before['exe']) { throw "-Published is the setup of $(Get-Version $Published), and $($before['exe']) is installed" }
  if (-not ($before['dll'] -and $before['tree|_sources'] -and $before['tree|_dll_sha256'])) { throw 'the installed version has no filter DLL, or no saved digest of it' }
  if (Test-Path -LiteralPath $Proof) { Remove-Item -LiteralPath $Proof -Recurse -Force }
  $null = New-Item -ItemType Directory $Proof
  # By this name Get-Busy knows a setup.
  Copy-Item -LiteralPath $Published "$Proof\Ritmelli-$($before['exe'])-setup.exe"
  Copy-Item -LiteralPath "$App\microfone\micfx.dll" "$Proof\micfx.dll"
  $kept = [ordered]@{}
  foreach ($k in $before.Keys) { if ($Noted | Where-Object { $k.StartsWith($_) }) { $kept[$k] = $before[$k] } }
  Save-Map $kept 'note.partial'
  Move-Item -LiteralPath "$Proof\note.partial" "$Proof\note.json"
  "note: $($before['exe']), the filter DLL $($before['dll']), _sources $($before['tree|_sources']), the hook $(if ($before['hook']) { 'there' } else { 'absent' })"

  $at = 'setup'
  $last = (Get-WinEvent -LogName Application -MaxEvents 1).RecordId
  if (-not $before['hook']) { $null = New-Item -Path $HookKey }
  $null = New-ItemProperty -LiteralPath $HookKey -Name Manifesto -Value $NoManifest -PropertyType String -Force
  $watch = Start-Job {
    while ($true) {
      if ((Get-Service audiosrv).Status -ne 'Running') {
        (Measure-Command { while ((Get-Service audiosrv).Status -ne 'Running') { Start-Sleep -Milliseconds 50 } }).TotalSeconds
      }
      Start-Sleep -Milliseconds 50
    }
  }
  $checked = Invoke-Setup $Tested 'tested'
  Start-Sleep 1
  $stopped = [math]::Round([double](Receive-Job $watch | Measure-Object -Sum).Sum, 1)
  $exe = (Get-Item -LiteralPath "$App\ritmelli.exe").VersionInfo.ProductVersion
  if ($exe -ne $version) { throw "after the setup of $version, ritmelli.exe is $exe" }
  "setup: $version is installed, and the audio service was down for $stopped s"

  $at = 'area'
  # As the shortcut does, but on a data folder of its own. A shutdown before the window shows closes nothing.
  $kept = $env:LOCALAPPDATA, $env:XDG_CACHE_HOME
  try {
    $env:LOCALAPPDATA, $env:XDG_CACHE_HOME = 'local', 'cache' | ForEach-Object { (New-Item -ItemType Directory "$Proof\draft\$_").FullName }
    Start-Process -FilePath "$App\ritmelli.exe" -WorkingDirectory $App
  } finally { $env:LOCALAPPDATA, $env:XDG_CACHE_HOME = $kept }
  if (-not (Wait-Until 90 { try { (Send-Command $Pc 'focus_window' -Timeout 5).StatusCode -eq 200 } catch { $false } })) { throw 'the app showed no window in 90 s' }
  $target = Wait-Until 60 { Use-Map $Ring $Ring.MicFxAnel 'Read' { param($view) $view.ReadUInt32((Get-Offset $Ring.MicFxAnel 'alvo')) } }
  if (-not $target) { throw 'in 60 s the app gave the ring no target, so no filter is ready on its microphone' }
  $device = [AreaProof]::Find($target)
  if ($device -lt 0) { throw 'no recording device of Windows has the hash of the target' }
  [AreaProof]::Open($device, $Hz)
  if (-not (Wait-Until 10 { Read-Area })) { throw "the area is not there: the filter has the ring and its target, and made no $($Area.map) in 10 s" }
  "area: the filter made $($Area.map)"

  $at = '1'
  $dll = (Get-FileHash -LiteralPath "$App\microfone\micfx.dll").Hash
  if ($dll -ne (Get-FileHash -LiteralPath "$App\_internal\microfone\micfx.dll").Hash) { throw "the filter DLL is $dll, not the one of the setup" }
  $loaded = @(Get-Process audiodg | Where-Object { Select-String -Path "$App\microfone\log\micfx.log*" -Pattern "pid $($_.Id): carregada$" -Quiet })
  if (-not $loaded) { throw 'the log of the filter has no carregada of an audiodg.exe that runs' }
  "1: PASS: the filter DLL is $dll, the one of the setup, and $($loaded.Count) audiodg.exe loaded it"

  $at = '3'
  $new = @(Get-SilentDevices | Where-Object { $_ -notin $silentBefore })
  if (-not $checked -or $new) { throw "the setup checked $checked devices, with $($new.Count) new silent ones" }
  "3: PASS: the setup checked $checked devices, with no new silent one"

  $at = '7'
  if (-not $stopped) { throw 'the watch of the audio service saw no stop' }
  "7: PASS: the sound stopped for $stopped s"

  $at = '4'
  $sent, $heard, $clock = 0, @(), [Diagnostics.Stopwatch]::StartNew()
  while ($clock.Elapsed.TotalMinutes -lt $Minutes) {
    Start-Sleep 7
    $null = [AreaProof]::Level()
    Start-Sleep 1
    $quiet = [AreaProof]::Level()
    $null = Send-Command $Pc 'play_test_tone'
    $sent++
    Start-Sleep 2
    $tone = [AreaProof]::Level()
    if ($tone -ge -50 -and $tone -ge $quiet + 10) { $heard += $tone }
  }
  if ($heard.Count -lt 0.9 * $sent) { throw "$($heard.Count) of $sent tones reached the microphone, and 9 of 10 must" }
  $levels = $heard | Measure-Object -Minimum -Maximum
  "4: PASS: in $Minutes min, $($heard.Count) of $sent tones reached the microphone, from $([math]::Round($levels.Minimum, 1)) to $([math]::Round($levels.Maximum, 1)) dBFS"

  $at = '5'
  $idle = (Read-Area).Written
  if ($idle -ne 0) { throw "with the app open and no session, the filter wrote '$idle' blocks, not 0" }
  Close-App
  [uint32]$permission = Get-Random -Minimum 1 -Maximum ([int]::MaxValue)
  try {
    Use-Map $Ring $Ring.MicFxAnel 'ReadWrite' {
      param($view)
      $clock = [Diagnostics.Stopwatch]::StartNew()
      while ($clock.Elapsed.TotalSeconds -lt 10) {
        $view.Write((Get-Offset $Ring.MicFxAnel 'batida_app'), [AreaProof]::GetTickCount64())
        $view.Write((Get-Offset $Ring.MicFxAnel 'alvo'), $target)
        $view.Write((Get-Offset $Ring.MicFxAnel 'pista_reservado'), $permission)
        Start-Sleep -Milliseconds 20
      }
    }
  } finally { Clear-Ring }
  $got = Read-Area
  Start-Sleep 1
  $later = (Read-Area).Written
  $wrong = @($got.Blocks | Where-Object { $_.permission -ne $permission -or $_.microphone -ne $target -or -not $_.rate -or -not $_.frames })
  if (-not $got.Blocks -or $wrong) { throw "of the last $($got.Blocks.Count) blocks, $($wrong.Count) have another permission or microphone, or no rate or frames" }
  $seconds = [math]::Round($got.Written * $got.Blocks[0].frames / $got.Blocks[0].rate, 1)
  if ($seconds -lt 5 -or $later -ne $got.Written) { throw "in 10 s with a permission the filter wrote $seconds s, and $($later - $got.Written) blocks after it" }
  if ($got.Owner -ne $LocalService) { throw "the owner of the area is $($got.Owner), not $LocalService" }
  "5: PASS: 0 blocks with no session; in 10 s with a permission $($got.Written), $seconds s, the last $($got.Blocks.Count) with it and the hash of the microphone, by $LocalService"

  $at = '6'
  $shell = Get-Process explorer | Where-Object SessionId -eq (Get-Process -Id $PID).SessionId | Select-Object -First 1
  $token, $duplicateAndQuery, $person = [IntPtr]::Zero, 0x0A, @{}
  if (-not $shell -or -not [AreaProof]::OpenProcessToken($shell.Handle, $duplicateAndQuery, [ref]$token)) { throw 'explorer.exe of this session gave no token of the person' }
  [Security.Principal.WindowsIdentity]::RunImpersonated([Security.Principal.WindowsIdentity]::new($token).AccessToken, [Action]{
    $person.read = (Read-Area).Written
    try { [IO.MemoryMappedFiles.MemoryMappedFile]::OpenExisting($Area.map, 'Write').Dispose() }
    catch [UnauthorizedAccessException] { $person.refused = $true }
  })
  if ($person.read -ne $got.Written -or -not $person.refused) { throw "the person read $($person.read) blocks of $($got.Written), and was refused to write: $([bool]$person.refused)" }
  '6: PASS: the person reads the area, and is refused to write it'

  $at = '2'
  # The last record from before the setup comes too: without it the log was cleared, and says nothing.
  $events = @(Get-WinEvent -LogName Application -FilterXPath "*[System[EventRecordID >= $last]]")
  if ($events.RecordId -notcontains $last) { throw 'the event log lost its records from before the setup' }
  $errors = @($events | Where-Object { $_.Level -in 1, 2 -and $_.RecordId -ne $last -and $_.ToXml() -match 'audiodg\.exe' })
  if ($errors) { throw "$($errors.Count) errors of audiodg.exe in the event log" }
  "2: PASS: no error of audiodg.exe in the $($events.Count - 1) events since the setup"
} catch {
  $failed = "${at}: $_"
  "${at}: FAIL: $_ (line $($_.InvocationInfo.ScriptLineNumber))"
} finally {
  if ($watch) { Remove-Job $watch -Force }
  if (Test-Path -LiteralPath "$Proof\note.json") {
    try {
      $note = Read-Map 'note.json'
      $App = Get-App $note
      $bad = @(Restore-Pc)
    } catch { $bad = @("the note: $_") }
    if (-not $bad) { "back: $($note['exe']), the filter DLL $($note['dll']), _sources $($note['tree|_sources']) and the hook are as in the note" }
  }
  if (-not $bad -and -not (Wait-Until 30 { Remove-Item -LiteralPath $Proof -Recurse -Force -ErrorAction SilentlyContinue; -not (Test-Path -LiteralPath $Proof) })) {
    $bad = @("$Proof is still there")
  }
  $lock.Dispose()
}
if ($bad) { $bad | ForEach-Object { "back: FAIL: $_" }; 'raw_voice_area: the PC is not as it was: run this again'; exit 2 }
if ($failed) { "raw_voice_area: FAIL at $failed"; exit 1 }
"raw_voice_area: PASS, points 1 to 7, with $Minutes min of tones"
