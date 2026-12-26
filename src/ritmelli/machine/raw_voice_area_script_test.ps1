# The pieces of installer/e2e/raw_voice_area.ps1 under the Windows PowerShell of a runner of GitHub Actions, one -Part at a
# time. The pieces come out of the script by its syntax tree. Each memory, registry key, task and folder has a name of the
# test, and nothing here installs, starts or stops anything of the PC. It prints one PASS or FAIL line for each thing seen.
param([string]$Part, [string]$Script, [string]$Work, [string]$Id)
$ErrorActionPreference = 'Stop'
if ($env:GITHUB_ACTIONS -ne 'true') { throw 'only on a runner of GitHub Actions' }
if ($Id -notmatch '^RitmelliTest[0-9a-f]{8}$') { throw "$Id is not a name of the test" }
$E2e, $faults = (Split-Path -Parent $Script), 0
$TestKey, $Served = "HKLM:\SOFTWARE\$Id", "$env:ProgramData\$Id"

function Check([string]$Label, [scriptblock]$Act) {
  $clock0 = [Diagnostics.Stopwatch]::StartNew()
  try { $told = @(. $Act) -join '; '; "$(if ($told -like 'not on this runner*') { 'NOT RUN' } else { 'PASS' }) ${Label}: $told [$([math]::Round($clock0.Elapsed.TotalSeconds, 1)) s]" }
  catch { $script:faults++; "FAIL ${Label}: $("$_" -replace '\s+', ' ') [$($_.Exception.GetType().FullName), $($_.InvocationInfo.PositionMessage -replace '\s+', ' ')]" }
}
function Want([string]$What, $Got, $Need) { if ("$Got" -cne "$Need") { throw "$What is '$Got', not '$Need'" } }
function Get-Refusal([scriptblock]$Act) { try { $null = & $Act } catch { return $_ }; throw 'no error came, and one must' }

$tokens = $errors = $null
$ast = [Management.Automation.Language.Parser]::ParseFile($Script, [ref]$tokens, [ref]$errors)
$source, $top = [IO.File]::ReadAllText($Script), $ast.EndBlock.Statements

if ($Part -eq 'parser') {
  "SEEN Windows PowerShell $($PSVersionTable.PSVersion) $($PSVersionTable.PSEdition), CLR $($PSVersionTable.CLRVersion), 64 bits: $([Environment]::Is64BitProcess), Windows $([Environment]::OSVersion.Version)"
  foreach ($file in 'raw_voice_area.ps1', 'test_build.ps1', 'crossing_photo.ps1') {
    . Check "the parser on $file" {
      $null = [Management.Automation.Language.Parser]::ParseFile("$E2e\$file", [ref]$tokens, [ref]$errors)
      if ($errors) { throw ($errors -join '; ') }
      "0 errors in $($tokens.Count) tokens"
    }
  }
  . Check 'the script loads the other two by its own dot-sourcing' {
    $line = @($top | Where-Object { "$_" -like '$Root = *' })[0].Extent.StartLineNumber
    $global:from = $null
    $stop = Set-PSBreakpoint -Script $Script -Line $line -Action {
      $global:from = 'Install', 'Get-Listeners', 'Send-Command', 'Get-Values', 'Read-State', 'Resolve-Proof' |
        ForEach-Object { "$_ from $(Split-Path -Leaf (Get-Command $_).ScriptBlock.File)" }
    }
    $null = & $Script 6>&1
    Remove-PSBreakpoint $stop
    if (-not $from) { throw 'the breakpoint of the test did not run' }
    Want 'the origin' ($from -join ', ') ('Install from test_build.ps1, Get-Listeners from test_build.ps1, Send-Command from test_build.ps1, ' +
      'Get-Values from crossing_photo.ps1, Read-State from crossing_photo.ps1, Resolve-Proof from crossing_photo.ps1')
    "at line ${line}: $($from -join ', ')"
  }
  exit [int]($faults -gt 0)
}
if ($Part -eq 'pc') {
  Get-ChildItem -LiteralPath $env:ProgramFiles, ${env:ProgramFiles(x86)} -Force | ForEach-Object { "folder $($_.FullName)" }
  Get-ChildItem -LiteralPath HKLM:\SOFTWARE | ForEach-Object { "key $($_.Name)" }
  $deep = 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall', 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\MMDevices'
  foreach ($k in Get-ChildItem -LiteralPath $deep -Recurse -ErrorAction SilentlyContinue) {
    "key $($k.Name)"
    foreach ($n in $k.GetValueNames()) { "value $($k.Name) $n $($k.GetValue($n) -join ' ')" }
  }
  exit 0
}
if ($Part -eq 'clean') {
  if (Test-Path -LiteralPath $Served) { $null = New-Item -Force "$Served\stop"; Start-Sleep 2 }
  Unregister-ScheduledTask -TaskName $Id -Confirm:$false -ErrorAction SilentlyContinue
  if ([Diagnostics.EventLog]::SourceExists($Id)) { [Diagnostics.EventLog]::DeleteEventSource($Id) }
  Remove-Item -LiteralPath $TestKey, $Served -Recurse -Force -ErrorAction SilentlyContinue
  $left = @($TestKey, $Served, "$env:ProgramFiles\RawVoiceArea", "$env:ProgramFiles\RawVoiceArea.lock" | Where-Object { Test-Path -LiteralPath $_ })
  $left += @(Get-ScheduledTask -TaskName $Id -ErrorAction SilentlyContinue)
  if ($left) { "FAIL clean: $($left -join ', ') is left"; exit 1 }
  'PASS clean: the keys, the task, the event source and the folders of the test are gone'
  exit 0
}

# The head of the script, up to its lock, with the names of the test in the place of the real ones.
$lockLine = @($top | Where-Object { "$_" -like '$lock = *' })[0]
$try = @($top | Where-Object { $_ -is [Management.Automation.Language.TryStatementAst] })[0]
$restore = @($top | Where-Object { $_ -is [Management.Automation.Language.FunctionDefinitionAst] -and $_.Name -eq 'Restore-Pc' })[0]
$head = $source.Substring($top[0].Extent.StartOffset, $lockLine.Extent.StartOffset - $top[0].Extent.StartOffset)
$head = $head.Replace($restore.Extent.Text, "function Restore-Pc { throw 'the test never calls it whole' }").Replace('$PSScriptRoot', $E2e)
. ([scriptblock]::Create($head))
if ($Part -eq 'hold-lock') {
  . ([scriptblock]::Create("$lockLine"))
  $null = New-Item "$Work\held"
  Start-Sleep 60
  exit 0
}
$Ring.map, $Area.map = "Global\${Id}Ring", "Global\${Id}Area"
$Proof, $App, $Local = "$Work\proof", "$Work\app", "$Work\local\Ritmelli"
$RitmelliKey, $Is1, $CaptureKey = "$TestKey\App", "$TestKey\Is1", "$TestKey\Capture"
$HookKey, $TreeKey = "$RitmelliKey\Atualizador", "$RitmelliKey\Microfone"
$Mic = $note = $watch = $null
$Steps = @{}
foreach ($pair in $restore.Find({ $args[0] -is [Management.Automation.Language.HashtableAst] }, $true).KeyValuePairs) {
  $Steps[$pair.Item1.Value] = . ([scriptblock]::Create($pair.Item2.Extent.Text))
}
# The statements of the try of the script, from the one that starts with $From to the one that starts with $To
function Get-Taken([string]$From, [string]$To) {
  $first = @($try.Body.Statements | Where-Object { "$_".StartsWith($From) })[0]
  $last = @($try.Body.Statements | Where-Object { "$_".StartsWith($To) -and $_.Extent.StartOffset -ge $first.Extent.StartOffset })[0]
  if (-not $first -or -not $last) { throw "the script has no '$From' to '$To'" }
  $source.Substring($first.Extent.StartOffset, $last.Extent.EndOffset - $first.Extent.StartOffset)
}
function Take([string]$From, [string]$To = $From) { [scriptblock]::Create((Get-Taken $From $To)) }

function New-Map([string]$Name, [long]$Size, [string]$Sddl) {
  $rights = New-Object IO.MemoryMappedFiles.MemoryMappedFileSecurity
  $rights.SetSecurityDescriptorSddlForm($Sddl)
  [IO.MemoryMappedFiles.MemoryMappedFile]::CreateNew($Name, $Size, 'ReadWrite', 'None', $rights, 'None')
}
# Blocks as the filter writes them: block n has the permission 5, the microphone 9, the rate 48000 and 480 + n frames.
function Write-Blocks($View, [int]$Count, [uint32]$Magic, [uint32]$Version) {
  $all, $one = $Area.RawVoiceArea, $Area.RawVoiceBlock
  for ($n = 0; $n -lt $Count; $n++) {
    $base = (Get-Offset $all 'blocks') + ($n % $Area.constants.RAW_VOICE_BLOCKS) * $one.size
    foreach ($pair in @('permission', 5), @('microphone', 9), @('rate', 48000), @('frames', (480 + $n))) { $View.Write([long]($base + (Get-Offset $one $pair[0])), [uint32]$pair[1]) }
  }
  $View.Write((Get-Offset $all 'written'), [long]$Count)
  $View.Write((Get-Offset $all 'version'), $Version)
  $View.Write((Get-Offset $all 'magic'), $Magic)
}
$AreaRights, $RingRights = 'D:P(A;;GA;;;SY)(A;;GA;;;LS)(A;;GR;;;IU)', 'D:(A;;GA;;;SY)(A;;GA;;;LS)(A;;GA;;;BA)(A;;GRGW;;;IU)(A;;GRGW;;;AU)'
$me = [Security.Principal.WindowsIdentity]::GetCurrent()
$added = if ($me.Groups.Value -contains 'S-1-5-4') { '' } else { "(A;;GR;;;$($me.User.Value))" }

# A small ritmelli.exe that says what answer.txt has, or hangs, and keeps what it was asked.
$AppSource = @'
using System; using System.IO; using System.Reflection; using System.Threading;
[assembly: AssemblyVersion("1.1.3.0")] [assembly: AssemblyFileVersion("1.1.3.0")] [assembly: AssemblyInformationalVersion("1.1.3")]
static class Answers {
  static void Main(string[] args) {
    string here = AppDomain.CurrentDomain.BaseDirectory, said = File.ReadAllText(here + "answer.txt");
    File.WriteAllText(here + "asked.txt", string.Join(" ", args));
    if (said == "hang") Thread.Sleep(Timeout.Infinite);
    Console.Out.Write(said);
  }
}
'@
function Set-Answer([string]$Json) { [IO.File]::WriteAllText("$App\answer.txt", $Json) }
function New-App {
  $null = New-Item -ItemType Directory -Force "$App\microfone", "$App\vozes", "$Local\library"
  Add-Type -TypeDefinition $AppSource -OutputAssembly "$App\ritmelli.exe" -OutputType ConsoleApplication
  Set-Answer '{"checked": ["a", "b"], "silent": ["OLD ONE"], "failed": []}'
}
# A PC in small: the app, its files, and under the key of the test what the installer and the mic setup write
function New-Pc {
  New-App
  $dll = "$Root\filter\apo\saida\micfx.dll"
  Copy-Item -LiteralPath $(if (Test-Path -LiteralPath $dll) { $dll } else { "$env:SystemRoot\System32\version.dll" }) "$App\microfone\micfx.dll"
  [IO.File]::WriteAllText("$App\vozes\a voice $([char]0xE9).bin", 'a voice')
  [IO.File]::WriteAllText("$Local\library\a song.txt", 'a song')
  Remove-Item -LiteralPath $TestKey -Recurse -Force -ErrorAction SilentlyContinue
  $fx = "$CaptureKey\{a-test-id}\FxProperties"
  $values = @(
    @($Is1, 'DisplayVersion', 'String', '1.1.3'),
    @($Is1, 'Inno Setup: App Path', 'String', $App),
    @($Is1, 'Inno Setup: Language', 'String', 'pt'),
    @($RitmelliKey, 'Metricas', 'DWord', 1),
    @($HookKey, 'Manifesto', 'ExpandString', 'https://%HOST%/manifest.json'),
    @($HookKey, 'SoHttps', 'DWord', 0),
    @($TreeKey, '_sources', 'String', 'digest-old'),
    @($TreeKey, '_dll_sha256', 'String', (Get-FileHash -LiteralPath "$App\microfone\micfx.dll").Hash),
    @($TreeKey, '_mudos', 'MultiString', [string[]]('OLD ONE', "A NEW ONE $([char]0xE7)")),
    @("$TreeKey\{a-test-id}", 'lfx', 'String', 'the original'),
    @($fx, 'lfx', 'String', 'the filter'),
    @($fx, 'efx', 'MultiString', [string[]]('one', 'two')),
    @($fx, 'bytes', 'Binary', [byte[]](1, 2, 255)),
    @("$CaptureKey\{a-test-id}\Properties", $NoEnhancements, 'DWord', 0)
  )
  foreach ($v in $values) {
    if (-not (Test-Path -LiteralPath $v[0])) { $null = New-Item -Path $v[0] -Force }
    $null = New-ItemProperty -LiteralPath $v[0] -Name $v[1] -PropertyType $v[2] -Value $v[3]
  }
}

switch ($Part) {
  'maps' {
    "SEEN the runner: SYSTEM $($me.IsSystem), interactive $(-not $added), session $((Get-Process -Id $PID).SessionId), explorer.exe in it: $([bool](Get-Process explorer -ErrorAction SilentlyContinue | Where-Object SessionId -eq (Get-Process -Id $PID).SessionId))"
    "SEEN added to the rights of the area: $(if ($added) { '(A;;GR;;;<the user of the runner>)' } else { 'nothing' }); to those of the ring, the ones of filter/apo/micfx.cpp: nothing"
    $size = $Ring.MicFxAnel
    . Check 'Use-Map on a memory that does not exist' { Want 'what came' @(Use-Map $Ring $size 'Read' { 'opened' }).Count 0; 'nothing came, and no error' }
    $ringMap = New-Map $Ring.map $size.size $RingRights
    $ringView = $ringMap.CreateViewAccessor()
    $places = 'pista_reservado', 'alvo' | ForEach-Object { Get-Offset $size $_ }
    . Check 'Use-Map on one that exists' {
      $ringView.Write($places[1], [uint32]4000000000)
      Want 'the target by Read' (Use-Map $Ring $size 'Read' { param($view) $view.ReadUInt32($places[1]) }) 4000000000
      Use-Map $Ring $size 'ReadWrite' { param($view) $view.Write($places[0], [uint32]77) }
      Want 'the permission by ReadWrite' $ringView.ReadUInt32($places[0]) 77
      'it opens for Read and for ReadWrite, at the size of the layout'
    }
    . Check 'Clear-Ring' {
      $told = (Clear-Ring 6>&1) -join ''
      Want 'the ring' "$($ringView.ReadUInt32($places[0])) $($ringView.ReadUInt32($places[1]))" '0 0'
      "both were not 0 and are, and it said '$told'"
    }
    . Check 'Clear-Ring while something writes again' {
      $fight = [PowerShell]::Create().AddScript({ param($name, $at)
        $m = [IO.MemoryMappedFiles.MemoryMappedFile]::OpenExisting($name, 'ReadWrite'); $v = $m.CreateViewAccessor()
        try { while ($true) { $v.Write([long]$at, [uint32]7); [Threading.Thread]::Sleep(5) } } finally { $v.Dispose(); $m.Dispose() } }).AddArgument($Ring.map).AddArgument($places[1])
      $null = $fight.BeginInvoke()
      Start-Sleep 1
      try { "an error: $(Get-Refusal { Clear-Ring })" } finally { $fight.Stop(); $fight.Dispose() }
    }
    $ringView.Dispose(); $ringMap.Dispose(); [GC]::Collect(); [GC]::WaitForPendingFinalizers()
    . Check 'Clear-Ring with no memory' { $told = (Clear-Ring 6>&1) -join ''; if ($told -notlike 'ring: gone*') { throw $told }; "it said '$told'" }
    . Check 'Use-Map on a memory whose rights refuse' {
      $shut = New-Map $Ring.map $size.size 'D:P(A;;GA;;;LS)'
      try { foreach ($how in 'Read', 'ReadWrite') { $e = Get-Refusal { Use-Map $Ring $size $how { 'opened' } }; "${how}: $($e.Exception.InnerException.GetType().Name), '$e'" } } finally { $shut.Dispose() }
    }
    . Check 'Read-Area with no memory' { Want 'what came' @(Read-Area).Count 0; 'nothing came' }
    $areaMap = New-Map $Area.map $Area.RawVoiceArea.size ($AreaRights + $added)
    $areaView = $areaMap.CreateViewAccessor()
    . Check 'Read-Area before the magic' { Write-Blocks $areaView 3 0 1; Want 'what came' @(Read-Area).Count 0; 'nothing came' }
    . Check 'Read-Area on another version' { Write-Blocks $areaView 3 $Area.magic 2; "an error: $(Get-Refusal { Read-Area })" }
    . Check 'Read-Area on another magic' { Write-Blocks $areaView 3 ($Area.magic + 1) 1; "an error: $(Get-Refusal { Read-Area })" }
    foreach ($case in @(0, ''), @(3, '0 1 2'), @(64, "$(1..63)"), @(100, "$(37..99)")) {
      . Check "Read-Area on $($case[0]) blocks" {
        Write-Blocks $areaView $case[0] $Area.magic $Area.version
        $got = Read-Area
        Want 'Written' $got.Written $case[0]
        Want 'the blocks' "$($got.Blocks | ForEach-Object { $_.n })" $case[1]
        foreach ($b in $got.Blocks) { Want "block $($b.n)" "$($b.permission) $($b.microphone) $($b.rate) $($b.frames)" "5 9 48000 $(480 + $b.n)" }
        Want 'the owner' $got.Owner $areaMap.GetAccessControl().GetOwner([Security.Principal.SecurityIdentifier]).Value
        "Written $($got.Written), $(@($got.Blocks).Count) blocks$(if ($got.Blocks) { ", $($got.Blocks[0].n) to $($got.Blocks[-1].n), each with its own fields" }), the owner $($got.Owner)"
      }
    }
    . Check 'Use-Map for ReadWrite on a memory that it may only read' { $e = Get-Refusal { Use-Map $Area $Area.RawVoiceArea 'ReadWrite' { 'opened' } }; "$($e.Exception.InnerException.GetType().Name), '$e'" }
    $areaView.Dispose(); $areaMap.Dispose(); [GC]::Collect(); [GC]::WaitForPendingFinalizers()

    . Check 'the area and the ring made by LocalService in session 0, as the filter makes them' {
      $own = [Management.Automation.Language.Parser]::ParseFile($PSCommandPath, [ref]$null, [ref]$null)
      $texts = foreach ($name in 'New-Map', 'Write-Blocks') { $own.Find({ $args[0] -is [Management.Automation.Language.FunctionDefinitionAst] -and $args[0].Name -eq $name }, $true).Extent.Text }
      $texts += @($top | Where-Object { $_ -is [Management.Automation.Language.FunctionDefinitionAst] -and $_.Name -eq 'Get-Offset' })[0].Extent.Text
      $lines = '$ErrorActionPreference = ''Stop''', "`$Area = '$($Area | ConvertTo-Json -Depth 6 -Compress)' | ConvertFrom-Json"
      $lines += "`$a = New-Map '$($Area.map)' $($Area.RawVoiceArea.size) '$AreaRights$added'", "`$r = New-Map '$($Ring.map)' $($size.size) '$RingRights'"
      $lines += "Write-Blocks (`$a.CreateViewAccessor()) 100 $($Area.magic) $($Area.version)", "foreach (`$i in 1..90) { if (Test-Path '$Served\stop') { break }; Start-Sleep 1 }"
      $null = New-Item -ItemType Directory $Served
      Set-Content -LiteralPath "$Served\serve.ps1" (@($texts) + $lines)
      $action = New-ScheduledTaskAction -Execute "$env:SystemRoot\System32\WindowsPowerShell\v1.0\powershell.exe" -Argument "-NoProfile -ExecutionPolicy Bypass -File `"$Served\serve.ps1`""
      $null = Register-ScheduledTask -TaskName $Id -Action $action -Principal (New-ScheduledTaskPrincipal -UserId 'LOCALSERVICE' -LogonType ServiceAccount)
      Start-ScheduledTask -TaskName $Id
      $got = Wait-Until 30 { Read-Area }
      if (-not $got) { throw "the task made no area in 30 s, its last result: $((Get-ScheduledTaskInfo -TaskName $Id).LastTaskResult)" }
      Want 'the owner' $got.Owner $LocalService
      Want 'the blocks' "$($got.Blocks | ForEach-Object { $_.n })" "$(37..99)"
      "Written $($got.Written), $($got.Blocks.Count) blocks, the owner $($got.Owner)"
    }
    . Check 'the refusal to write, caught by its type' {
      $caught = 'nothing'
      try { [IO.MemoryMappedFiles.MemoryMappedFile]::OpenExisting($Area.map, 'Write').Dispose() }
      catch [UnauthorizedAccessException] { $caught = "$($_.Exception.GetType().Name), '$_'" }
      if ($caught -eq 'nothing') { throw 'it opened for writing' }
      "the typed catch took $caught"
    }
    $six = Get-Taken '$shell = Get-Process explorer' "'6: PASS"
    . Check 'point 6, as it is in the script' {
      if (-not (Get-Process explorer -ErrorAction SilentlyContinue | Where-Object SessionId -eq (Get-Process -Id $PID).SessionId)) {
        return "not on this runner, whose session has no explorer.exe; the script says '$(Get-Refusal { . ([scriptblock]::Create($six)) })'"
      }
      . ([scriptblock]::Create($six))
      $role = @{}
      [Security.Principal.WindowsIdentity]::RunImpersonated($token, [Action]{
        $role.admin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
      })
      "the token of this explorer.exe has the rights of an administrator: $($role.admin)"
    }
    . Check 'point 6 on the token of this process' {
      $mine = $six -replace 'Get-Process explorer [^\r\n]*', 'Get-Process -Id $PID'
      if ($mine -eq $six) { throw 'nothing to replace' }
      . ([scriptblock]::Create($mine))
      "impersonated in: $($token.GetType().Name)"
    }
    . Check 'Clear-Ring on the ring of LocalService' { (Clear-Ring 6>&1) -join '' }
    $null = New-Item -Force "$Served\stop"
  }
  'hashes' {
    $accents = "Microfone ($([char]0xC1)udio USB)", "$([char]0xED)m$([char]0xE3)", 'Zebra', 'abc'
    foreach ($case in @('one', @('abc')), @('many', @('b', 'a', 'C', 'B')), @('none', @()), @('accents', $accents)) { "HASH $($case[0]) $(Get-Sha $case[1])" }
    . Check 'Select-NewSilent' {
      $note = @{ silent = "$(Get-Sha $accents[0]) $(Get-Sha 'abc')" }
      Want 'those new' ((Select-NewSilent $accents) -join ',') "$($accents[1]),Zebra"
      Want 'those of none' @(Select-NewSilent $null).Count 0
      'of four devices, the two that the note has are left out; of none, none'
    }
  }
  'note' {
    New-Pc
    # What a runner has, so that the task, the rule and the shortcut of a state are not empty
    $Tasks, $Rule = '\Microsoft\Windows\Defrag\ScheduledDefrag', 'File and Printer Sharing (Echo Request - ICMPv4-In)'
    $Tested = $Published = "$App\ritmelli.exe"
    . Check 'the note, by the statements of the script' { . (Take '$version = Get-Version' '"note: ') }
    . Check 'what the note keeps' {
      $kinds = $before.Keys | ForEach-Object { $_.Split('|')[0] } | Group-Object | ForEach-Object { "$($_.Name) x$($_.Count)" }
      $raw = [IO.File]::ReadAllText("$Proof\note.json")
      if ($raw -match 'a-test-id|OLD ONE|a voice|a song') { throw 'the note names a device or a file' }
      "of a state with $($kinds -join ', '), $($note.Count) values in $($raw.Length) characters, with no id, no device and no file"
    }
    . Check 'Read-Map and Get-App' {
      $was, $note = $note, (Read-Map 'note.json')
      Want 'the count' $note.Count $was.Count
      foreach ($k in $was.Keys) { Want $k $note[$k] $was[$k] }
      Want 'the app' (Get-App $note) $App
      "the $($note.Count) values came back as they were"
    }
    . Check 'the comparison on the same PC' { $found = @(. $Steps['the comparison']); if ($found) { throw ($found -join '; ') }; 'nothing differs, and no device is newly silent' }
    $fx, $song, $voice = "$CaptureKey\{a-test-id}\FxProperties", "$Local\library\a song.txt", "$App\vozes\a voice $([char]0xE9).bin"
    $changes = @(
      @('a value of the installer', { Set-ItemProperty -LiteralPath $Is1 -Name 'Inno Setup: Language' -Value 'en' }, 'app|Inno Setup: Language: [String:pt] -> [String:en]', { Set-ItemProperty -LiteralPath $Is1 -Name 'Inno Setup: Language' -Value 'pt' }),
      @('the digest', { Set-ItemProperty -LiteralPath $TreeKey -Name _sources -Value 'other' }, 'tree|_sources: [String:digest-old] -> [String:other]', { Set-ItemProperty -LiteralPath $TreeKey -Name _sources -Value 'digest-old' }),
      @('one byte of a microphone', { Set-ItemProperty -LiteralPath $fx -Name bytes -Value ([byte[]](1, 2, 254)) }, 'the microphones: ', { Set-ItemProperty -LiteralPath $fx -Name bytes -Value ([byte[]](1, 2, 255)) }),
      @('a voice file', { [IO.File]::WriteAllText($voice, 'moved') }, 'the voice files: ', { [IO.File]::WriteAllText($voice, 'a voice') }),
      @('a file of the data folder', { [IO.File]::WriteAllText($song, 'moved') }, 'the data folder: ', { [IO.File]::WriteAllText($song, 'a song') }),
      @('a device that went silent', { Set-Answer '{"checked": ["a"], "silent": ["OLD ONE", "\u00c1udio"], "failed": []}' }, '1 devices went silent', { Set-Answer '{"checked": ["a"], "silent": [], "failed": []}' })
    )
    foreach ($c in $changes) {
      . Check "the comparison after a change of $($c[0])" {
        & $c[1]
        try { $found = @(. $Steps['the comparison']) } finally { & $c[3] }
        if ($found.Count -ne 1 -or -not $found[0].StartsWith($c[2])) { throw "it gave $($found.Count): $($found -join '; ')" }
        "only that one: '$($found[0])'"
      }
    }
    . Check 'the comparison with all of them back' { $found = @(. $Steps['the comparison']); if ($found) { throw ($found -join '; ') }; 'nothing differs' }
    . Check 'the new silent devices of point 3, on the value of the registry' { . (Take '$new = @(Select-NewSilent'); Want 'the count' $new.Count 1; '_mudos has two, and the one that the note lacks is new' }
  }
  'uv' {
    . Check 'the count of the microphones, by the statements of the script' { . (Take '$bare = uv run' 'if ($bare -ne 0)'); "Python read the text of the child and printed '$bare'" }
    . Check 'Open-Mic with the hash of no microphone' { $e = Get-Refusal { Open-Mic 1 }; "an error: '$e'" }
    . Check 'Close-Mic after it' { Close-Mic; 'no child is left' }
  }
  'windows' {
    . Check 'point 2 with one event of the test that is no error' {
      [Diagnostics.EventLog]::CreateEventSource($Id, 'Application')
      . (Take '$last = (Get-WinEvent')
      [Diagnostics.EventLog]::WriteEntry($Id, 'a test, with the name audiodg.exe and no error', 'Information', 1)
      Start-Sleep 1
      . (Take '$events = @(Get-WinEvent' '"2: PASS')
    }
    . Check 'point 2 with an error that names audiodg.exe' {
      [Diagnostics.EventLog]::WriteEntry($Id, 'a test, an error that names audiodg.exe', 'Error', 1)
      Start-Sleep 1
      $e = Get-Refusal { . (Take '$events = @(Get-WinEvent' '"2: PASS') }
      "an error: '$e'"
    }
    . Check 'point 2 when the last record is gone' {
      $last += 1000000
      $e = Get-Refusal { . (Take '$events = @(Get-WinEvent' '"2: PASS') }
      $quiet = (Get-Taken '$events = @(Get-WinEvent' '"2: PASS').Replace('$last]]")', '$last]]" -ErrorAction SilentlyContinue)')
      "an error: '$e'; with -ErrorAction SilentlyContinue on that read: '$(Get-Refusal { . ([scriptblock]::Create($quiet)) })'"
    }
    . Check 'the watch of the audio service, as it is in the script' {
      . (Take '$watch = Start-Job')
      Start-Sleep 5
      $state = $watch.State
      . (Take '$stopped = [math]::Round' '$watch = $null')
      Want 'the jobs left' @(Get-Job).Count 0
      "the service is $((Get-Service audiosrv).Status), the job was $state and gave $stopped s, and it is removed"
    }
    . Check 'the watch on a service that stops for 1.5 s and for 0.7 s' {
      $fake = 'function Get-Service { if (-not $script:t) { $script:t = [Diagnostics.Stopwatch]::StartNew() }; $ms = $script:t.ElapsedMilliseconds; [pscustomobject]@{ Status = $(if (($ms -ge 1000 -and $ms -lt 2500) -or ($ms -ge 4000 -and $ms -lt 4700)) { ''Stopped'' } else { ''Running'' }) } }; while'
      $text = Get-Taken '$watch = Start-Job'
      . ([scriptblock]::Create($text.Remove($text.IndexOf('while'), 5).Insert($text.IndexOf('while'), $fake)))
      Start-Sleep 11
      . (Take '$stopped = [math]::Round' '$watch = $null')
      if ([math]::Abs($stopped - 2.2) -gt 0.4) { throw "it gave $stopped s, not 2.2" }
      "it gave $stopped s"
    }
    New-App
    . Check 'Get-SilentDevices on an answer' {
      Set-Answer '{"checked": ["a", "b"], "silent": ["OLD ONE", "\u00c1udio"], "failed": []}'
      $names = @(Get-SilentDevices)
      Want 'the names' "$($names.Count) $($names[0]) $([int]$names[1][0])" '2 OLD ONE 193'
      Want 'what it was asked' ([IO.File]::ReadAllText("$App\asked.txt")) '--microfone confere'
      'two names, the one with an accent whole, asked with --microfone confere'
    }
    . Check 'Get-SilentDevices on an answer with no silent device' { Set-Answer '{"checked": ["a"], "silent": [], "failed": []}'; Want 'the count' @(Get-SilentDevices).Count 0; 'nothing came' }
    . Check 'Get-SilentDevices on an empty answer' { Set-Answer ''; "an error: '$(Get-Refusal { Get-SilentDevices })'" }
    . Check 'Get-SilentDevices on an answer that checked nothing' { Set-Answer '{"checked": [], "silent": [], "failed": []}'; "an error: '$(Get-Refusal { Get-SilentDevices })'" }
    foreach ($case in 'no key', 'a key with no Manifesto', 'a Manifesto of the kind ExpandString') {
      . Check "the step 'the hook' on $case" {
        Remove-Item -LiteralPath $TestKey -Recurse -Force -ErrorAction SilentlyContinue
        $null = New-Item -Path $RitmelliKey -Force
        if ($case -ne 'no key') { $null = New-Item -Path $HookKey; $null = New-ItemProperty -LiteralPath $HookKey -Name SoHttps -Value 0 -PropertyType DWord }
        if ($case -like '*ExpandString') { $null = New-ItemProperty -LiteralPath $HookKey -Name Manifesto -Value 'https://%HOST%/manifest.json' -PropertyType ExpandString }
        $see = { $s = [ordered]@{}; if (Test-Path -LiteralPath $HookKey) { $s['hook'] = 'present' }; Add-Values $s 'hook|' $HookKey; $s }
        $before = $note = & $see
        . (Take 'if (-not $before[''hook''])' '$null = New-ItemProperty -LiteralPath $HookKey')
        Want 'the hook of the script' (& $see)['hook|Manifesto'] "String:$NoManifest"
        . $Steps['the hook']
        $now = & $see
        Want 'the hook' (($now.Keys | ForEach-Object { "$_=$($now[$_])" }) -join ' ') (($before.Keys | ForEach-Object { "$_=$($before[$_])" }) -join ' ')
        "back to '$(($now.Keys | ForEach-Object { "$_=$($now[$_])" }) -join ' ')'"
      }
    }
  }
  'hang' {
    New-App
    . Check 'Get-SilentDevices on a check that hangs' {
      Set-Answer 'hang'
      $e = Get-Refusal { Get-SilentDevices }
      Start-Sleep 1
      if (Get-Process ritmelli -ErrorAction SilentlyContinue | Where-Object Path -like "$App\*") { throw 'the check still runs' }
      "an error, and the check is ended: '$e'"
    }
  }
  'mic' {
    . Check 'the child through uv, with a fake sounddevice' {
      Open-Mic 25684882
      Start-Sleep 1
      $levels = foreach ($i in 1..3) { Read-Level; Start-Sleep -Milliseconds 300 }
      foreach ($l in $levels) { if ([math]::Abs($l + 20) -gt 0.3) { throw "a sine of -20 dBFS reads $l" } }
      "it said open, and then $($levels -join ', ') dBFS for a sine of -20"
    }
    . Check 'the child ends as its stdin closes' {
      $ids = @($Mic.Id) + @(Get-Content -LiteralPath $env:RITMELLI_TEST_MIC)
      Close-Mic
      $null = $Mic.WaitForExit(5000)
      if (Get-Process -Id $ids -ErrorAction SilentlyContinue) { throw 'uv or its Python still runs' }
      "Close-Mic came back, uv exited with $($Mic.ExitCode), and its Python is gone"
    }
  }
  'hold-mic' {
    Open-Mic 25684882
    @($Mic.Id) + @(Get-Content -LiteralPath $env:RITMELLI_TEST_MIC) | Set-Content "$Work\ids.partial"
    Rename-Item "$Work\ids.partial" 'ids'
    Start-Sleep 60
  }
  'after-the-kill' {
    . Check 'the child ends as its parent is killed' {
      Close-Mic
      if (Get-Process -Id (Get-Content -LiteralPath "$Work\ids") -ErrorAction SilentlyContinue) { throw 'uv or its Python still runs' }
      'the Close-Mic of the next run found no child, and uv and its Python are gone'
    }
  }
  'ctrl-c' {
    New-Pc
    $Tested = $Published = "$App\ritmelli.exe"
    . (Take '$version = Get-Version' '"note: ')
    . (Take 'if (-not $before[''hook''])' '$null = New-ItemProperty -LiteralPath $HookKey')
    $ringMap = New-Map $Ring.map $Ring.MicFxAnel.size $RingRights
    Use-Map $Ring $Ring.MicFxAnel 'ReadWrite' { param($view) foreach ($f in 'pista_reservado', 'alvo') { $view.Write((Get-Offset $Ring.MicFxAnel $f), [uint32]7) } }
    # Three steps of the script, and not its way back whole: the setup, the DLL and the comparison are not among them.
    function Restore-Pc {
      Write-Host "the child after the Ctrl+C: $(try { "$(Read-Level) dBFS" } catch { "$_" })"
      foreach ($name in 'the ring', 'the microphone', 'the hook') { try { & $Steps[$name] } catch { "${name}: $_" } }
      if ($env:RITMELLI_TEST_CASE -eq 'not back') { 'the test: one thing is not back' }
    }
    . ([scriptblock]::Create("$lockLine"))
    . ([scriptblock]::Create("$(@($top | Where-Object { "$_" -like '$failed, $bad*' })[0])"))
    $Middle = {
      . (Take '$watch = Start-Job')
      Open-Mic 25684882
      'the loop runs'
      $null = New-Item "$Work\holding"
      while ($true) { $null = Read-Level; Start-Sleep 7 }
    }
    . ([scriptblock]::Create("try { . `$Middle } $($source.Substring($try.CatchClauses[0].Extent.StartOffset))"))
  }
  'after-the-ctrl-c' {
    . Check 'the PC after the Ctrl+C' {
      $left = @("$Proof", "$Proof.lock" | Where-Object { Test-Path -LiteralPath $_ })
      if ($left) { throw "$($left -join ', ') is still there" }
      Want 'the hook' (Get-Values $HookKey)['Manifesto'] 'ExpandString:https://%HOST%/manifest.json'
      if (Get-Process -Id (Get-Content -LiteralPath $env:RITMELLI_TEST_MIC) -ErrorAction SilentlyContinue) { throw 'the child still runs' }
      'the folder, the lock and the child are gone, and the hook is as in the note'
    }
  }
  default { throw "no part $Part" }
}
exit [int]($faults -gt 0)
