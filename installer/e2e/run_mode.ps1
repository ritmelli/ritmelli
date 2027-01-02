# The test install of the real mode, R1 to R11 and R15, on the owner's PC with no one at it. It closes v0.7.0 by its API
# when it is open and plays nothing, takes the photo of crossing_photo.ps1, installs a test build of the new line with
# the hook, opens ritmelli.exe as the user with no argument, as the Start menu shortcut does, pairs a phone over the
# home network by HTTP, and searches, plays and saves the short public YouTube video -Video, with the music and the
# headphones at 5 %. The finally puts
# v0.7.0 back as the photo saw it, and opens it again when R1 closed it. As administrator, in the 64-bit PowerShell:
#   run_mode.ps1 -Proof <new folder> -Setup <published Ritmelli-0.7.0-setup.exe> -Build <folder of build-0.900.N>
#     -Lock <folder of pc-8799.lock> -Video <its id> [-Memory <what runs in memory, as run.log says it>]
# It alone holds pc-8799.lock, open with no sharing. Before a change it writes to rito.json, beside it, what R15 undoes.
# A run that died leaves that file, and the next run undoes it first; an undo that failed stays in it and holds the PC.
# The log is %TEMP%\run_mode-<pid>.log until the photo, then run_mode.log in the proof folder, with the pages and the PNGs.
# A step that fails after the photo leaves failure\ in the proof folder, before R15 stops the app: see Save-Failure.
#Requires -RunAsAdministrator
param([Parameter(Mandatory)][string]$Proof, [Parameter(Mandatory)][string]$Setup, [Parameter(Mandatory)][string]$Build,
  [Parameter(Mandatory)][string]$Lock, [Parameter(Mandatory)][string]$Video,
  [string]$Memory = '')
$ErrorActionPreference = 'Stop'
$asked = $Proof, $Setup
# Install, Read-Build, Get-Listeners, Read-Events, Get-Caps, Send-Command, the photo and the finish;
# dot-sourced, crossing_photo.ps1 empties $Proof and $Setup
. "$PSScriptRoot\test_build.ps1"
$Proof, $Setup = (Resolve-Proof $asked[0]), $asked[1]
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes, System.Drawing, System.Net.Http
Add-Type -Namespace RunMode -Name Native -MemberDefinition @'
[DllImport("user32.dll")] public static extern bool PrintWindow(IntPtr window, IntPtr dc, uint flags);
[DllImport("advapi32.dll")] public static extern bool OpenProcessToken(IntPtr process, uint access, out IntPtr token);
[DllImport("advapi32.dll")] public static extern bool GetTokenInformation(IntPtr token, int kind, out int value, int size, out int written);
'@
$LockFile, $RiteFile = (Join-Path $Lock 'pc-8799.lock'), (Join-Path $Lock 'rito.json')
$Pc, $Page, $Hook = 'http://127.0.0.1:8799', '/t/ritmelli/', 'http://127.0.0.1/'
$SharingViolation = 0x80070020
$AlertQuery = "SELECT * FROM __InstanceCreationEvent WITHIN 0.5 WHERE TargetInstance ISA 'Win32_Process' AND TargetInstance.Name = 'rundll32.exe'"
$NoCancel = [Threading.CancellationToken]::None

# The test build as the shortcut opens it: $Exe with no argument. Its --source children and a round of the update task
# have one. Before R2 and after the finish, $Exe is v0.7.0, which the same shortcut opens: that one stays out.
# The version is read from the file $Exe: a process that is starting has its command line but no ExecutablePath yet.
function Get-Runs([string]$Exe) {
  @(Get-CimInstance Win32_Process -Filter "Name = 'ritmelli.exe'" | Where-Object {
    "$($_.CommandLine)".Trim() -eq "`"$Exe`"" -and (Get-Item -LiteralPath $Exe).VersionInfo.ProductVersion -ne '0.7.0' })
}
function Get-Sources { @(Get-CimInstance Win32_Process -Filter "Name = 'ritmelli.exe'" | Where-Object CommandLine -like '*--source*') }
function Read-Rite { if (Test-Path -LiteralPath $RiteFile) { Get-Content -LiteralPath $RiteFile -Raw -Encoding UTF8 | ConvertFrom-Json } }
function Save-Rite($Rite) { $Rite | ConvertTo-Json | Set-Content -LiteralPath $RiteFile -Encoding UTF8 }

# Windows closes the lock when this process dies.
function Lock-Pc {
  while ($true) {
    try { $held = [IO.File]::Open($LockFile, 'OpenOrCreate', 'ReadWrite', 'None') }
    catch { if ($_.Exception.InnerException.HResult -ne $SharingViolation) { throw }; $held = $null }
    if ($held -and -not (Read-Rite).failed) { return $held }
    if ($held) { $held.Close() }
    Write-Host "waiting: $(if ($held) { 'rito.json holds an undo that failed' } else { 'the PC lock is taken' }); again in 1 min"
    Start-Sleep 60
  }
}

# Before an install, a window, the close of v0.7.0 or a change to the sound: no VR, and nothing that $Plays sees.
function Wait-Quiet([scriptblock]$Plays = { $false }) {
  while (($vr = @(Get-Process VRChat, vrserver, vrmonitor, vrcompositor -ErrorAction SilentlyContinue).Name) -or (& $Plays)) {
    Write-Host "waiting: $(if ($vr) { "VR runs ($vr)" } else { 'v0.7.0 plays' }); again in 5 min"
    Start-Sleep 300
  }
}

function Test-Elevated([int]$Id) {
  $token, $elevated, $size = [IntPtr]::Zero, 0, 0
  $opened = [RunMode.Native]::OpenProcessToken((Get-Process -Id $Id).Handle, 8, [ref]$token)
  if (-not ($opened -and [RunMode.Native]::GetTokenInformation($token, 20, [ref]$elevated, 4, [ref]$size))) {
    throw "the token of process $Id did not read"
  }
  $elevated -ne 0
}

# A task as the user at medium level. Each start is one more instance: R11 starts the task of R3 while R3 still runs.
function Start-AsUser([string]$Name, [string]$File) {
  $who = New-ScheduledTaskPrincipal -UserId ([Security.Principal.WindowsIdentity]::GetCurrent().Name) -LogonType Interactive -RunLevel Limited
  $set = New-ScheduledTaskSettingsSet -MultipleInstances Parallel -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
  $action = New-ScheduledTaskAction -Execute $File -WorkingDirectory (Split-Path $File)
  Register-ScheduledTask -TaskName $Name -Action $action -Principal $who -Settings $set -Force | Out-Null
  Start-ScheduledTask -TaskName $Name
}

function Find-Window([int]$Id) {
  $mine = [Windows.Automation.PropertyCondition]::new([Windows.Automation.AutomationElement]::ProcessIdProperty, $Id)
  $kind = [Windows.Automation.PropertyCondition]::new([Windows.Automation.AutomationElement]::ControlTypeProperty, [Windows.Automation.ControlType]::Window)
  Wait-Until 30 { [Windows.Automation.AutomationElement]::RootElement.FindFirst('Children', [Windows.Automation.AndCondition]::new($mine, $kind)) }
}

# PrintWindow with PW_RENDERFULLCONTENT: the window as it draws itself, even under other windows.
function Save-Window($Window, [string]$File) {
  $box = $Window.Current.BoundingRectangle
  $image = [Drawing.Bitmap]::new([int]$box.Width, [int]$box.Height)
  $paper = [Drawing.Graphics]::FromImage($image)
  $dc = $paper.GetHdc()
  $printed = [RunMode.Native]::PrintWindow([IntPtr]$Window.Current.NativeWindowHandle, $dc, 2)
  $paper.ReleaseHdc($dc)
  $image.Save($File)
  if (-not $printed) { throw 'PrintWindow gave no picture of the window' }
}

function Get-PcState { (Read-Events $Pc | Where-Object Name -eq 'state' | Select-Object -First 1).Data.state }

function Send-Page($Socket, [string]$Method, $Params = @{}) {
  $sent = [Text.Encoding]::UTF8.GetBytes((@{ id = 1; method = $Method; params = $Params } | ConvertTo-Json -Compress))
  $null = $Socket.SendAsync([ArraySegment[byte]]$sent, 'Text', $true, $NoCancel).Wait(10000)
  $buffer, $got = [byte[]]::new(65536), [IO.MemoryStream]::new()
  do {
    $read = $Socket.ReceiveAsync([ArraySegment[byte]]$buffer, $NoCancel)
    if (-not $read.Wait(10000)) { throw "Edge gave no answer to $Method in 10 s" }
    $got.Write($buffer, 0, $read.Result.Count)
  } until ($read.Result.EndOfMessage)
  ([Text.Encoding]::UTF8.GetString($got.ToArray()) | ConvertFrom-Json).result
}

# The page in Edge with no screen, by its DevTools port: --dump-dom writes the DOM before the modules and the events
# have run. Within 10 s of the first answer the page holds data-ready="1"; then its DOM and a PNG go to the proof.
function Read-Page([string]$Url, [string]$Name) {
  $edge = (Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\msedge.exe').'(default)'
  $profile = Join-Path $rite.draft "edge-$Name"
  $argv = '--headless=new', '--remote-debugging-port=0', '--window-size=1280,800', "--user-data-dir=`"$profile`"", $Url
  $null = Start-Process -FilePath $edge -ArgumentList $argv -PassThru
  try {
    $port = Wait-Until 10 { @(Get-Content -LiteralPath "$profile\DevToolsActivePort" -ErrorAction SilentlyContinue)[0] }
    $target = Wait-Until 10 { (Invoke-RestMethod "http://127.0.0.1:$port/json/list") | Where-Object type -eq 'page' | Select-Object -First 1 }
    $socket = [Net.WebSockets.ClientWebSocket]::new()
    $null = $socket.ConnectAsync([uri]$target.webSocketDebuggerUrl, $NoCancel).Wait(10000)
    $null = Wait-Until 10 { (Send-Page $socket 'Runtime.evaluate' @{ expression = 'document.body.dataset.ready' }).result.value -eq '1' }
    $dom = (Send-Page $socket 'Runtime.evaluate' @{ expression = 'document.documentElement.outerHTML' }).result.value
    [IO.File]::WriteAllBytes((Join-Path $Proof "$Name.png"), [Convert]::FromBase64String((Send-Page $socket 'Page.captureScreenshot').data))
    Set-Content -LiteralPath (Join-Path $Proof "$Name.html") $dom -Encoding UTF8
    $dom
  } finally { Stop-Under $profile }
}

# Every process with the folder on its command line: Edge by its profile, and the task with its .cmd.
function Stop-Under([string]$Folder) {
  if (-not $Folder) { throw 'Stop-Under needs a folder: an empty one matches every process' }
  Get-CimInstance Win32_Process | Where-Object CommandLine -like "*$Folder*" | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
}

function Get-Listing { Get-ChildItem -LiteralPath $Local -Recurse -Force | ForEach-Object { "$($_.FullName)|$($_.Length)|$($_.LastWriteTimeUtc.ToString('o'))" } }
function Get-Inbound { Get-NetFirewallRule -Direction Inbound | ForEach-Object { "$($_.DisplayName)|$($_.Action)|$($_.Enabled)|$($_.Profile)" } | Sort-Object }
function Compare-Saved([string]$Name, [string[]]$Now) {
  $file = Join-Path $Proof $Name
  if (Test-Path -LiteralPath $file) { @(Compare-Object @(Get-Content -LiteralPath $file -Encoding UTF8) $Now) }
}

# Where the app was when a step failed: each ritmelli.exe with its modules and its windows, the PC and 8799, and the logs.
# Each part alone, as in R15, so one that fails does not skip the next nor R15. A window that stops answering holds each
# search of the desktop 15 s, each read of it 5 s or more, and PrintWindow for good: the desktop is searched once, and
# the windows of a process that does not respond are only listed. The traceback of a PyInstaller dialog is in its text.
function Save-Failure([string]$Draft) {
  $kept = (New-Item -ItemType Directory (Join-Path $Proof 'failure')).FullName
  try { $tops = @([Windows.Automation.AutomationElement]::RootElement.FindAll('Children', [Windows.Automation.Condition]::TrueCondition)) }
  catch { $tops = @(); "the failure has no windows: $_" }
  try {
    $apps = foreach ($a in Get-CimInstance Win32_Process -Filter "Name = 'ritmelli.exe'") {
      $shot = [ordered]@{ pid = $a.ProcessId; parent = $a.ParentProcessId; command = $a.CommandLine }
      try {
        $p = Get-Process -Id $a.ProcessId
        $shot.start, $shot.cpu_seconds = $a.CreationDate.ToUniversalTime().ToString('o'), $p.TotalProcessorTime.TotalSeconds
        $shot.memory, $shot.threads, $shot.responding = $p.WorkingSet64, $p.Threads.Count, $p.Responding
        $shot.modules = @(try { $p.Modules.FileName } catch { "$_" })
        $shot.windows = @(foreach ($w in $tops | Where-Object { $_.Current.ProcessId -eq $a.ProcessId }) {
          $seen = [ordered]@{ handle = $w.Current.NativeWindowHandle }
          if (-not $shot.responding) { $seen.failed = 'not read: the process does not respond' }
          else {
            try {
              $seen.name, $seen.class = $w.Current.Name, $w.Current.ClassName
              $seen.text = @(@(foreach ($c in $w.FindAll('Children', [Windows.Automation.Condition]::TrueCondition)) {
                $c.Current.Name
                $page = $null
                if ($c.TryGetCurrentPattern([Windows.Automation.TextPattern]::Pattern, [ref]$page)) { $page.DocumentRange.GetText(-1) }
              }) | Where-Object { $_ } | Select-Object -Unique)
              $seen.png = "window-$($a.ProcessId)-$($seen.handle).png"
              Save-Window $w (Join-Path $kept $seen.png)
            } catch { $seen.failed = "$_" }
          }
          $seen
        })
      } catch { $shot.failed = "$_" }
      $shot
    }
    ConvertTo-Json -InputObject @($apps) -Depth 5 | Set-Content -LiteralPath (Join-Path $kept 'processes.json') -Encoding UTF8
  } catch { "the failure has no processes.json: $_" }
  $pc = [ordered]@{ utc = [DateTime]::UtcNow.ToString('o') }
  try { $pc.cpu = @(1..3 | ForEach-Object { (Get-CimInstance Win32_Processor | Measure-Object LoadPercentage -Average).Average }) }
  catch { $pc.cpu = "$_" }
  try { $pc.most = @(Get-Process | Group-Object ProcessName | Sort-Object Count -Descending | Select-Object -First 5 | ForEach-Object { "$($_.Count) $($_.Name)" }) }
  catch { $pc.most = "$_" }
  try {
    $pc.port_8799 = @(Get-NetTCPConnection -LocalPort 8799 -ErrorAction SilentlyContinue |
      ForEach-Object { "$($_.LocalAddress):$($_.LocalPort) $($_.RemoteAddress):$($_.RemotePort) $($_.State) pid $($_.OwningProcess)" })
  } catch { $pc.port_8799 = "$_" }
  try { ConvertTo-Json -InputObject $pc | Set-Content -LiteralPath (Join-Path $kept 'pc.json') -Encoding UTF8 }
  catch { "the failure has no pc.json: $_" }
  foreach ($from in "$Draft\local\Ritmelli\logs", "$Draft\exits.txt", "$Draft\run.cmd") {
    try { Copy-Item -LiteralPath $from -Destination $kept -Recurse } catch { "the failure has no $(Split-Path -Leaf $from): $_" }
  }
  "the failure is kept in ${kept}: $((Get-ChildItem -LiteralPath $kept -Recurse -File -Name) -join ', ')"
}

# R15. Each step runs alone, so one that fails does not skip the next. It gives back what did not come back.
function Undo-Run($Rite) {
  $Proof = $Rite.proof
  $photo = Test-Path -LiteralPath (Join-Path $Proof 'photo.json')
  $bad = @()
  try {
    Get-Runs $Rite.exe | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }
    Stop-Under $Rite.draft
    $sources = { @(Get-Sources | Where-Object { $Rite.exe -and $_.ExecutablePath -eq $Rite.exe }) }
    & $sources | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
    if (-not (Wait-Until 30 { -not (Get-Runs $Rite.exe) -and -not (& $sources) })) {
      throw "$(@(Get-Runs $Rite.exe).Count) $($Rite.exe) with no argument and $(@(& $sources).Count) --source still there after 30 s"
    }
  } catch { $bad += "the stop of ritmelli.exe with no argument and --source: $_" }
  try {
    $logs = "$($Rite.draft)\local\Ritmelli\logs\run.*"
    if ($photo -and (Test-Path -Path $logs)) { Copy-Item -Path $logs -Destination $Proof }
    elseif ($photo) { Write-Host 'no run.log: the app did not write one' }
  } catch { $bad += "the copy of run.log: $_" }
  try {
    if ($photo) {
      Wait-Quiet
      Invoke-Finish | Write-Host
      $now = [ordered]@{}
      Add-Hashes $now 'local|' $Local
      $diff = @(Compare-State (Read-Map 'photo.json') $now 'local|')
      if ($diff) { throw "the data folder is not as in the photo: $($diff -join '; ')" }
    }
  } catch { $bad += "the finish: $_" }
  try {
    foreach ($t in $Rite.task, "$($Rite.task)-0.7.0") { Unregister-ScheduledTask -TaskName $t -Confirm:$false -ErrorAction SilentlyContinue }
    if ($Rite.rule) { Remove-NetFirewallRule -Name $Rite.rule -ErrorAction SilentlyContinue }
    $gone = Wait-Until 30 { Remove-Item -LiteralPath $Rite.draft -Recurse -Force -ErrorAction SilentlyContinue; -not (Test-Path -LiteralPath $Rite.draft) }
    $left = @(Get-ScheduledTask -TaskName "$($Rite.task)*" -ErrorAction SilentlyContinue) +
      @(if ($Rite.rule) { Get-NetFirewallRule -Name $Rite.rule -ErrorAction SilentlyContinue })
    if (-not $gone -or $left) { throw "the draft folder gone: $([bool]$gone); $($left.Count) tasks or rules left" }
  } catch { $bad += "the task, the draft folder and the rule: $_" }
  try {
    $diff = @(Compare-Saved 'local.txt' @(Get-Listing)) + @(Compare-Saved 'inbound.txt' @(Get-Inbound))
    if ($diff) { throw ($diff | ForEach-Object { "$($_.SideIndicator) $($_.InputObject)" }) -join '; ' }
  } catch { $bad += "the listing of $Local or the inbound firewall rules changed: $_" }
  try {
    if ($Rite.reopen) {
      Wait-Quiet
      Start-AsUser "$($Rite.task)-0.7.0" $Rite.reopen
      $opened = Wait-Until 60 {
        Get-CimInstance Win32_Process -Filter "Name = 'ritmelli.exe'" | Where-Object ExecutablePath -eq $Rite.reopen | Sort-Object CreationDate | Select-Object -First 1
      }
      Unregister-ScheduledTask -TaskName "$($Rite.task)-0.7.0" -Confirm:$false
      if (-not $opened) { throw "$($Rite.reopen) did not open in 60 s" }
      if (Test-Elevated $opened.ProcessId) { throw "$($Rite.reopen) opened elevated, pid $($opened.ProcessId)" }
      Write-Host "v0.7.0 is open again, pid $($opened.ProcessId), not elevated"
    }
  } catch { $bad += "the reopening of v0.7.0: $_" }
  $bad
}

$early = Join-Path $env:TEMP "run_mode-$PID.log"
Start-Transcript -LiteralPath $early | Out-Null
$failed, $rite, $held = $null, $null, $null
try {
  $at = 'R1'
  Wait-Quiet
  $held = Lock-Pc
  $note = [Text.Encoding]::UTF8.GetBytes((@{ id = "run_mode.ps1 -Proof $Proof"; pid = $PID; start = (Get-Date).ToString('s') } | ConvertTo-Json -Compress))
  $held.SetLength(0); $held.Write($note, 0, $note.Length); $held.Flush()
  $left = Read-Rite
  if ($left -and $left.script -ne 'run_mode.ps1') { throw "$RiteFile is of another card: its undo is not this script's" }
  if ($left) {
    "R1: rito.json of a run that died, undone before the test: $($left | ConvertTo-Json -Compress)"
    $bad = @(Undo-Run $left)
    if ($bad) {
      $left.failed, $left.finish = ($bad -join '; '), "crossing_photo.ps1 -Step finish -Proof $($left.proof), and each line above"
      Save-Rite $left
      throw "the undo of the run that died failed: $($left.failed)"
    }
    Remove-Item -LiteralPath $RiteFile
  }
  if ((Get-FileHash -LiteralPath $Setup).Hash -ne $PublishedSha) { throw 'the -Setup is not the published 0.7.0 setup' }
  if (Test-Path -LiteralPath $Proof) { throw "the -Proof $Proof is there already: give a folder that does not exist" }
  if (@((Get-Values $HookKey).Keys) -match '^(Manifesto|Chave|SoHttps)$') { throw 'the hook has a value: undo that run first' }
  $info, $testSetup = Read-Build $Build
  "R1: the test build $($info.version) of the commit $($info.commit)"
  $tag = "ritmelli-proof-$([guid]::NewGuid().ToString('N').Substring(0, 12))"
  $rite = [pscustomobject]@{ script = 'run_mode.ps1'; proof = $Proof; draft = Join-Path $env:TEMP $tag; task = $tag; rule = ''; reopen = ''; failed = ''; finish = '' }
  Save-Rite $rite
  $open = @(Get-Listeners | ForEach-Object OwningProcess | Sort-Object -Unique)
  if ($open) {
    $old = Get-CimInstance Win32_Process -Filter "ProcessId = $($open[0])"
    if ($open.Count -gt 1 -or $old.Name -ne 'ritmelli.exe' -or (Get-Item -LiteralPath $old.ExecutablePath).VersionInfo.ProductVersion -ne '0.7.0') {
      throw "8799 listens by $($old.ExecutablePath), not by v0.7.0 alone"
    }
    Wait-Quiet { (Invoke-RestMethod "$Pc/api/state" -TimeoutSec 5).status -in 'playing', 'buffering' }
    $rite.reopen = $old.ExecutablePath
    Save-Rite $rite
    $null = Invoke-RestMethod "$Pc/api/shutdown" -Method Post -ContentType 'application/json' -Body '{}'
    if (-not (Wait-Until 60 { -not (Get-Process -Id $old.ProcessId -ErrorAction SilentlyContinue) })) { throw 'v0.7.0 did not close in 60 s after its shutdown' }
    "R1: v0.7.0 was open, pid $($old.ProcessId), and closed by its API"
  }
  Invoke-Photo $Setup
  Stop-Transcript | Out-Null
  Move-Item -LiteralPath $early (Join-Path $Proof 'run_mode.log')
  Start-Transcript -LiteralPath (Join-Path $Proof 'run_mode.log') -Append | Out-Null
  Get-Listing | Set-Content -LiteralPath (Join-Path $Proof 'local.txt') -Encoding UTF8
  Get-Inbound | Set-Content -LiteralPath (Join-Path $Proof 'inbound.txt') -Encoding UTF8
  $exe = Join-Path (Get-App (Read-Map 'photo.json')) 'ritmelli.exe'
  $rite | Add-Member exe $exe; Save-Rite $rite
  'R1: PASS: the PC is quiet and locked, the inputs are right, and the photo is taken'

  $at = 'R2'
  if (-not (Test-Path -LiteralPath $HookKey)) { $null = New-Item -Path $HookKey }
  $null = New-ItemProperty -LiteralPath $HookKey -Name Manifesto -Value $Hook -PropertyType String -Force
  Wait-Quiet
  Install $testSetup 0 (Join-Path $Proof 'R2.log')
  $version = (Get-Item -LiteralPath $exe).VersionInfo.ProductVersion
  if ($version -ne $info.version) { throw "after the setup of $($info.version), $exe is $version" }
  $allowed = @(Get-NetFirewallApplicationFilter -Program $exe -ErrorAction SilentlyContinue | Get-NetFirewallRule |
    Where-Object { $_.Direction -eq 'Inbound' -and $_.Action -eq 'Allow' -and $_.Enabled -eq 'True' })
  if (-not $allowed) {
    $rite.rule = $tag
    Save-Rite $rite
    $null = New-NetFirewallRule -Name $tag -DisplayName $tag -Direction Inbound -Action Allow -Profile Any -Program $exe
  }
  "R2: PASS: with the hook $Hook the setup exited with 0, $exe is $version, inbound rules: $($allowed.DisplayName) $($rite.rule)"

  $at = 'R3'
  $link = (New-Object -ComObject WScript.Shell).CreateShortcut($Links[0])
  if ($link.TargetPath -ne $exe -or $link.Arguments) { throw "the Start menu shortcut opens '$($link.TargetPath)' with '$($link.Arguments)', not $exe with no argument" }
  $cmd = Join-Path $rite.draft 'run.cmd'
  $quiet = New-Item -ItemType Directory (Join-Path $rite.draft 'local\Ritmelli\library')
  Set-Content -LiteralPath (Join-Path $quiet 'settings.json') -Encoding ASCII -Value '{"version": 1, "values": {"mix.volume": 0.05, "mix.monitor_volume": 0.05}}'
  $exits = Join-Path $rite.draft 'exits.txt'
  Set-Content -LiteralPath $cmd -Encoding ASCII -Value "@set `"LOCALAPPDATA=$($rite.draft)\local`"", "@set `"XDG_CACHE_HOME=$($rite.draft)\cache`"",
    "@`"$exe`"", "@>> `"$exits`" echo %errorlevel%"
  Wait-Quiet
  $null = Register-CimIndicationEvent -Query $AlertQuery -SourceIdentifier alert
  $started = [DateTime]::UtcNow
  Start-AsUser $rite.task $cmd
  $run = Wait-Until 30 { Get-Runs $exe }
  if (@($run).Count -ne 1) { throw "$(@($run).Count) $exe with no argument in 30 s, not one" }
  $owner = (Wait-Until 30 { Get-Listeners '127.0.0.1' }).OwningProcess
  $listened = [math]::Round(([DateTime]::UtcNow - $started).TotalSeconds)
  if ($owner -ne $run.ProcessId -or (Test-Elevated $run.ProcessId)) {
    throw "127.0.0.1:8799 listens by pid $owner; ritmelli.exe with no argument is pid $($run.ProcessId), elevated: $(Test-Elevated $run.ProcessId)"
  }
  "R3: PASS: the task opened $exe with no argument, as the Start menu shortcut does, $version, pid $($run.ProcessId), not elevated, on 127.0.0.1:8799 $listened s after the task started"

  $at = 'R4'
  $caps = Get-Caps $Pc
  $html = (Invoke-WebRequest "$Pc$Page" -UseBasicParsing).Content
  $texts = Invoke-RestMethod "$Pc${Page}texts/pt.json"
  if ($caps.role -ne 'pc' -or $html -notmatch '<main id="app">' -or -not $texts.'pairing.code_label') {
    throw "127.0.0.1 answers as '$($caps.role)', or the page has no <main id=`"app`">, or pt.json no pairing.code_label"
  }
  $dom = Read-Page "$Pc$Page" 'R4-pc'
  if ($dom -notmatch '<body[^>]* data-role="pc"[^>]* data-ready="1"') { throw 'Edge did not get the page ready as pc in 10 s' }
  $files = @(Get-ChildItem -Path (Join-Path (Split-Path $exe) '_internal\ritmelli\features\voice\effects\*.toml') | ForEach-Object BaseName | Sort-Object)
  # the voice changer pedal comes from no file: the app lists it on a PC with a graphics card and the voices
  $offered = @((Get-PcState).voice.effects.id)
  $shown = @($offered | Where-Object { $_ -ne 'voice-changer' } | Sort-Object)
  if (-not $files.Count -or "$files" -ne "$shown") { throw "the exe has the voice effects $files, and the state shows $shown" }
  $log = Get-Content -LiteralPath "$($rite.draft)\local\Ritmelli\logs\run.log" -TotalCount 1
  if ($log -notlike "* in memory: $Memory") { throw "run.log begins with '$log', not the time and 'in memory: $Memory'" }
  $window = Find-Window $run.ProcessId
  if (-not $window) { throw "no window of pid $($run.ProcessId) in 30 s" }
  Save-Window $window (Join-Path $Proof 'R4-window.png')
  "R4: PASS: caps of pc, the page, pt.json, Edge with data-role=pc and data-ready=1, $($files.Count) voice effects in " +
    "the exe and in the state, $(if ($offered -contains 'voice-changer') { 'with' } else { 'without' }) the voice changer pedal, " +
    "run.log '$log', the window '$($window.Current.Name)' in R4-window.png"

  $at = 'R5'
  $url = (Get-PcState).pairing.home_url
  if (-not $url) { throw 'the app shows no address on the home network' }
  $site, $ip = ([uri]$url).GetLeftPart('Authority'), ([uri]$url).Host
  $owner = @(Get-Listeners $ip).OwningProcess
  $caps = Get-Caps $site
  if ("$owner" -ne "$($run.ProcessId)" -or $caps.role -ne 'public' -or "$($caps.commands)" -ne 'pair') {
    throw "on $ip, 8799 listens by pid $owner, and the app answers $($caps | ConvertTo-Json -Compress)"
  }
  $dom = Read-Page $url 'R5-public'
  if ($dom -notmatch '<body[^>]* data-role="public"' -or $dom -notmatch 'autocomplete="one-time-code"') {
    throw 'Edge on the home network got no page ready as public with the code field in 10 s'
  }
  $code = ((Send-Command $Pc 'show_pairing' @{ path = '/' }).Content | ConvertFrom-Json).data.code
  if ($code -notmatch '^\d{6}$') { throw "show_pairing gave the code '$code'" }
  $phone = [Microsoft.PowerShell.Commands.WebRequestSession]::new()
  $id = ((Send-Command $site 'pair' @{ code = $code } @{ Origin = $site } $phone).Content | ConvertFrom-Json).data.id
  $key = $phone.Cookies.GetCookies($site)['ritmelli_celular']
  if (-not $key.HttpOnly -or -not $id) { throw 'pair gave no phone id, or no HttpOnly cookie ritmelli_celular' }
  $cookie = "Cookie: ritmelli_celular=$($key.Value)"
  $caps = Get-Caps $site '-H', $cookie
  $alerts = @(Get-Event -SourceIdentifier alert -ErrorAction SilentlyContinue |
    Where-Object { "$($_.SourceEventArgs.NewEvent.TargetInstance.CommandLine)" -like '*FirewallControlPanel.dll*' })
  Unregister-Event -SourceIdentifier alert
  if ($caps.role -ne 'phone' -or $alerts) { throw "with the cookie the app answers as $($caps.role); firewall alerts: $($alerts.Count)" }
  "R5: PASS: $site answers as public with only pair, Edge shows the code field in R5-public.png, pair gave the " +
    "HttpOnly cookie, which answers as phone, $exe listens on $ip, and no firewall alert opened"

  $at = 'R6'
  $stream = Join-Path $rite.draft 'phone.txt'
  $argv = '-s', '-N', '-m', '10', '-H', "`"$cookie`"", "$site/api/events"
  $reading = Start-Process -FilePath (Join-Path ([Environment]::SystemDirectory) 'curl.exe') -ArgumentList $argv -RedirectStandardOutput $stream -NoNewWindow -PassThru
  $null = $reading.Handle
  if (-not (Wait-Until 10 { Select-String -LiteralPath $stream -Pattern '^event: state' -Quiet })) { throw 'the phone got no state' }
  $null = Send-Command $Pc 'disconnect' @{ id = $id }
  if (-not $reading.WaitForExit(10000) -or $reading.ExitCode -ne 0 -or -not (Select-String -LiteralPath $stream -Pattern '^event: disconnected$' -Quiet)) {
    throw "the events of the phone did not end with disconnected: curl exit $($reading.ExitCode), $((Get-Content -LiteralPath $stream) -match '^event: ')"
  }
  'R6: PASS: disconnect from the pc ended the events of the phone with disconnected'

  $at = 'R7'
  $bin = Join-Path (Split-Path $exe) '_internal\bin'
  $said = foreach ($tool in @('deno.exe', '--version'), @('ffmpeg.exe', '-version')) {
    $first = @(& (Join-Path $bin $tool[0]) $tool[1])[0]
    if ($LASTEXITCODE -ne 0) { throw "$($tool[0]) $($tool[1]) exited with $LASTEXITCODE" }
    $first
  }
  $notes = Get-Content -LiteralPath (Join-Path (Split-Path $exe) 'TERCEIROS.txt') -Raw -Encoding UTF8
  $lacking = @('Deno (_internal\bin)', 'FFmpeg (_internal\bin)' | Where-Object { -not $notes.Contains($_) })
  if ($lacking) { throw "TERCEIROS.txt has no section $lacking" }
  "R7: PASS: $($said -join '; '), from $bin, and TERCEIROS.txt has the sections of both"

  $at = 'R8'
  $hits = @(((Send-Command $Pc 'search' @{ text = $Video }).Content | ConvertFrom-Json).data.hits)
  $kids = @(Get-Sources | Where-Object ParentProcessId -eq $run.ProcessId)
  if (-not $hits -or @($hits.ref) -notmatch '^youtube:' -or $kids.Count -ne 2) {
    throw "the search gave $($hits.Count) hits, with the refs $($hits.ref), and the app has $($kids.Count) source children, not 2"
  }
  "R8: PASS: the search for $Video gave $($hits.Count) hits of YouTube, and the app warmed 2 source children"

  $at = 'R9'
  $library = "$($rite.draft)\local\Ritmelli\library"
  $null = Send-Command $Pc 'play_now' @{ youtube_id = $Video }
  $deck = Wait-Until 60 { (Get-PcState).playback | Where-Object { $_.status -eq 'playing' -and $_.track.ref -eq "youtube:$Video" } }
  $played = [DateTime]::UtcNow
  $record = Wait-Until 300 { (Get-PcState).library.shelf | Where-Object youtube_id -eq $Video }
  $file = Get-ChildItem -Path "$library\$Video.*" -ErrorAction SilentlyContinue
  $listed = Select-String -LiteralPath "$library\shelf.json" -Pattern $Video -SimpleMatch -Quiet -ErrorAction SilentlyContinue
  if (-not ($deck -and $record -and $file -and $listed)) {
    throw "youtube:$Video played: $([bool]$deck); on the shelf: $([bool]$record); in library\: $($file.Name); in shelf.json: $listed"
  }
  "R9: PASS: play_now played youtube:$Video from its stream, and its download put $($file.Name) in library\ and the record in shelf.json"

  $at = 'R10'
  # The app reads no id from the link of a mirror, and the extractor reads the video. Nothing opens the mirror.
  # Once the save ends, both entries play the same record of the shelf: the queue tells one skip from the other.
  $link = "https://yewtu.be/watch?v=$Video"
  $queued = "youtube:$link shelf:$($record.id)"
  # Whether the video of R9 still plays or ended, resume and pause leave it paused, so only the two skips move the queue.
  # An end that the app takes after the resume can leave it ended, or loading the next entry when it comes just after the pause: unless it is paused, the pair goes once more.
  $null = Send-Command $Pc 'resume'
  $null = Send-Command $Pc 'pause'
  if ((Get-PcState).playback.status -ne 'paused') { $null = Send-Command $Pc 'resume'; $null = Send-Command $Pc 'pause' }
  $null = Send-Command $Pc 'save' @{ url = $link }
  $null = Send-Command $Pc 'enqueue' @{ url = $link }
  $null = Send-Command $Pc 'enqueue' @{ id = $record.id }
  $saved = Wait-Until 300 { (Get-PcState).library.downloads | Where-Object { $_.id -eq "youtube:$link" -and $_.status -eq 'done' } }
  if ($saved.record_id -ne $Video) { throw "the save of $link did not end with the record $Video in 300 s" }
  $before = Get-PcState
  $front = "$(@($before.queue.items.ref)[0..1])"
  if ($before.playback.status -ne 'paused' -or $front -ne $queued) {
    throw "before the skip the deck is $($before.playback.status) and the queue begins with '$front', not paused with '$queued'"
  }
  $client, $body = [Net.Http.HttpClient]::new(), (@{ text = $Video } | ConvertTo-Json -Compress)
  $searches = foreach ($n in 1, 2) { $client.PostAsync("$Pc/api/command/search", [Net.Http.StringContent]::new($body, [Text.Encoding]::UTF8, 'application/json')) }
  Start-Sleep -Milliseconds 200
  $skipped = [DateTime]::UtcNow
  $clock = [Diagnostics.Stopwatch]::StartNew()
  $skip = try { (Send-Command $Pc 'skip').StatusCode } catch { "$_" }
  $took = [math]::Round($clock.Elapsed.TotalSeconds, 1)
  $own, $due = $before.queue.items[1].qid, "playing shelf:$($record.id)"
  $linked = Wait-Until 30 { $now = Get-PcState; "$($now.playback.status) $($now.playback.track.ref)" -eq $due -and @($now.queue.items)[0].qid -eq $own }
  $null = Send-Command $Pc 'skip'
  $shelved = Wait-Until 30 { $now = Get-PcState; "$($now.playback.status) $($now.playback.track.ref)" -eq $due -and $own -notin @($now.queue.items).qid }
  if (-not ($linked -and $shelved)) { throw "shelf:$($record.id) played from the link: $([bool]$linked), and from its own entry: $([bool]$shelved)" }
  "R10: PASS: the save of $link ended with the record $Video, and skip played shelf:$($record.id) from the link, then from its own entry. The " +
    "skip sent 0.2 s after two searches took $took s and answered $skip. R9 saw its deck playing at $($played.ToString('HH:mm:ss')) " +
    "UTC and that skip at $($skipped.ToString('HH:mm:ss')) UTC, $([math]::Round(($skipped - $played).TotalSeconds)) s later, " +
    "for a video of $($record.duration) s"

  $at = 'R11'
  $shape = $window.GetCurrentPattern([Windows.Automation.WindowPattern]::Pattern)
  $shape.SetWindowVisualState('Minimized')
  if (-not (Wait-Until 5 { $shape.Current.WindowVisualState -eq 'Minimized' })) { throw 'the window did not minimize' }
  Start-ScheduledTask -TaskName $rite.task
  $second = Wait-Until 30 { Get-Content -LiteralPath $exits -ErrorAction SilentlyContinue | Select-Object -First 1 }
  $others = @(Get-Listeners | Where-Object OwningProcess -ne $run.ProcessId) + @(Get-Runs $exe | Where-Object ProcessId -ne $run.ProcessId)
  if ("$second".Trim() -ne '0' -or $others) {
    throw "the second click, with no argument, did not exit with 0 in 30 s ('$second'), or left $($others.Count) processes or listeners"
  }
  $back = Wait-Until 5 { @("$($shape.Current.WindowVisualState)") -match '^(Normal|Maximized)$' }
  if (-not $back) { throw 'the window stayed minimized' }
  # The handle keeps the exit time. Past the 5 s the step has failed, and the watch goes on to 60 s only to say when.
  # The watch reads 8799 from the TCP table, which takes milliseconds, so the 5 s wait polls as often as before.
  $closing = Get-Process -Id $run.ProcessId
  $null = $closing.Handle
  $watch = {
    if (-not $heard.gone) {
      $now = [DateTime]::UtcNow
      if ([Net.NetworkInformation.IPGlobalProperties]::GetIPGlobalProperties().GetActiveTcpListeners().Port -contains 8799) { $heard.last = $now }
      else { $heard.gone = [DateTime]::UtcNow }
    }
    $closing.HasExited
  }
  $since = { param([DateTime]$At) [math]::Round(($At - $shut).TotalSeconds, 1) }
  $shut = [DateTime]::UtcNow
  $heard = @{ last = $shut; gone = $null }
  $null = Send-Command $Pc 'shutdown'
  if (-not (Wait-Until 5 $watch)) {
    $exited = if (Wait-Until 55 $watch) { "it exited $(& $since $closing.ExitTime.ToUniversalTime()) s after it" } else { 'it still ran 60 s after it' }
    $stopped = if ($heard.gone) { "8799 stopped listening between $(& $since $heard.last) and $(& $since $heard.gone) s after it" } else { '8799 still listened' }
    throw "ritmelli.exe was not seen gone in the 5 s after the shutdown at $($shut.ToString('HH:mm:ss')) UTC: $exited, and $stopped"
  }
  if (-not (Wait-Until 10 { -not (Get-Sources | Where-Object ParentProcessId -eq $run.ProcessId) })) {
    throw "$(@(Get-Sources | Where-Object ParentProcessId -eq $run.ProcessId).Count) source children of pid $($run.ProcessId) still run 10 s after shutdown"
  }
  "R11: PASS: the second click, with no argument, exited with 0, the window came back $back, the shutdown at $($shut.ToString('HH:mm:ss')) UTC " +
    "closed the app $(& $since $closing.ExitTime.ToUniversalTime()) s after it, and its source children"
} catch {
  $failed = "${at}: $_ (line $($_.InvocationInfo.ScriptLineNumber))"
  "${at}: FAIL: $_"
  if ($rite -and (Test-Path -LiteralPath (Join-Path $Proof 'photo.json'))) {
    try { Save-Failure $rite.draft } catch { "the failure was not kept: $_" }
  }
} finally {
  Unregister-Event -SourceIdentifier alert -ErrorAction SilentlyContinue
  if ($rite) {
    $bad = @(Undo-Run $rite)
    if ($bad) {
      $rite.failed, $rite.finish = ($bad -join '; '), "crossing_photo.ps1 -Step finish -Proof $Proof, and each line above"
      Save-Rite $rite
      if (-not $failed) { $failed = "R15: $($rite.failed)" }
      "R15: FAIL: $($rite.failed)"
    } else {
      Remove-Item -LiteralPath $RiteFile
      'R15: PASS: v0.7.0 is back as in the photo, the data folder and the inbound rules are the same, nothing of the run is left'
    }
  }
  if ($held) { $held.Close() }
}
if ($failed) { "run_mode: FAIL at $failed" } else { 'run_mode: PASS, R1 to R11 and R15' }
Stop-Transcript | Out-Null
exit ([int][bool]$failed)
