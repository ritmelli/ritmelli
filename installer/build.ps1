# Throwaway: the items 3, 5, 6, 8 and 9 of the proof card, in the Windows PowerShell of the build job. It tests two
# worktrees, the head of the PR and its base, and never the file it replaces. It is not for the main branch.
param([string]$Version, [string]$Channel, [string[]]$Parts = @('setup', 'machine', 'mode', 'children'))
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Console]::OutputEncoding = [Text.UTF8Encoding]::new()
$Head, $Base = 'bc2fad9588bded3124722b43e164b262441b3872', 'ee90364f078a6375d05e00724dde74508279927e'
$onWindows = [Environment]::OSVersion.Platform -eq 'Win32NT'
$began = [Diagnostics.Stopwatch]::StartNew()
$wrong = [Collections.ArrayList]::new()
function Say([string]$Text) { Write-Host "PROOF $([int]$began.Elapsed.TotalSeconds)s $Text" }
function Check([string]$What, [bool]$Ok, [string]$Seen = '') {
  Say "$(if ($Ok) { 'ok' } else { 'WRONG' }): $What$(if ($Seen) { ": $Seen" })"
  if (-not $Ok) { $null = $wrong.Add($What) }
}
function Part([string]$Name, [scriptblock]$Do) {
  if ($Name -notin $Parts) { return }
  Say "===== $Name"
  try { . $Do } catch { Say "WRONG: $Name stopped: $_ at line $($_.InvocationInfo.ScriptLineNumber)"; $null = $wrong.Add("$Name stopped") }
}

$root = Split-Path $PSScriptRoot
$work = Join-Path $(if ($env:RUNNER_TEMP) { $env:RUNNER_TEMP } else { [IO.Path]::GetTempPath() }) 'proof-3217'
$null = New-Item -ItemType Directory -Force $work
Say "PowerShell $($PSVersionTable.PSVersion), $([Environment]::OSVersion.VersionString), $env:PROCESSOR_ARCHITECTURE"
foreach ($sha in $Head, $Base) {
  if (git -C $root rev-list --max-count=1 --ignore-missing $sha) { continue }
  git -C $root fetch --quiet --depth 1 origin $sha
  if ($LASTEXITCODE) { throw "git fetch of $sha exited with $LASTEXITCODE" }
}
$trees = @{ head = Join-Path $work 'head'; base = Join-Path $work 'base' }
git -C $root worktree add --quiet --detach $trees.head $Head
git -C $root worktree add --quiet --detach $trees.base $Base
Say "head $(git -C $trees.head rev-parse HEAD), base $(git -C $trees.base rev-parse HEAD)"

function Read-Script([string]$Tree, [string]$Name) {
  $tokens, $errors = $null, $null
  $file = Join-Path (Join-Path (Join-Path $trees[$Tree] 'installer') 'e2e') $Name
  $ast = [Management.Automation.Language.Parser]::ParseFile($file, [ref]$tokens, [ref]$errors)
  if ($errors) { throw "$Tree $Name does not parse: $errors" }
  $ast
}
# The text of a function of a script, or of the statement that gives a variable its value.
function Get-Function([string]$Tree, [string]$File, [string]$Name) {
  $found = (Read-Script $Tree $File).Find({ param($n) $n -is [Management.Automation.Language.FunctionDefinitionAst] -and $n.Name -eq $Name }, $true)
  if (-not $found) { throw "no function $Name in $File of the $Tree" }
  $found.Extent.Text
}
function Get-Given([string]$Tree, [string]$File, [string]$Variable) {
  $found = (Read-Script $Tree $File).Find({ param($n) $n -is [Management.Automation.Language.AssignmentStatementAst] -and $n.Left.Extent.Text -eq $Variable }, $true)
  if (-not $found) { throw "no $Variable in $File of the $Tree" }
  $found.Extent.Text
}
# The text of a script from the line that begins with $From to the one before the line that begins with $To.
function Get-Lines([string]$Tree, [string]$File, [string]$From, [string]$To) {
  $null = Read-Script $Tree $File
  $lines = @(Get-Content -LiteralPath (Join-Path (Join-Path (Join-Path $trees[$Tree] 'installer') 'e2e') $File))
  $a = @(0..($lines.Count - 1) | Where-Object { $lines[$_].StartsWith($From) })
  if ($a.Count -ne 1) { throw "$($a.Count) lines begin with '$From' in $File of the $Tree" }
  $b = @(($a[0] + 1)..($lines.Count - 1) | Where-Object { $lines[$_].StartsWith($To) })
  if (-not $b) { throw "no line begins with '$To' after it in $File of the $Tree" }
  Say "$Tree $File, lines $($a[0] + 1) to $($b[0])"
  $lines[$a[0]..($b[0] - 1)] -join "`n"
}
foreach ($f in 'Invoke-Tool', 'Wait-Until', 'Get-WebView2') { . ([scriptblock]::Create((Get-Function head 'crossing_photo.ps1' $f))) }
foreach ($f in 'Format-Seconds', 'Read-Events', 'Send-Command') { . ([scriptblock]::Create((Get-Function head 'test_build.ps1' $f))) }
. ([scriptblock]::Create((Get-Function head 'run_mode.ps1' 'Get-PcState')))
if (-not $onWindows) { function Invoke-Tool([string]$Exe, [string[]]$Argv) { [pscustomobject]@{ Code = 0; Out = (& curl @Argv) -join "`n" } } }

# ----- items 5 and 6: the real ritmelli.iss and mudos.iss, compiled by the Inno of the build over a stand-in of the app
Part 'setup' {
  Add-Type -IgnoreWarnings -ReferencedAssemblies System.Drawing -TypeDefinition @'
using System;
using System.Collections.Generic;
using System.Drawing;
using System.Runtime.InteropServices;
using System.Text;
public static class Win {
  public struct RECT { public int Left, Top, Right, Bottom; }
  delegate bool Each(IntPtr window, IntPtr data);
  [DllImport("user32.dll")] static extern bool EnumWindows(Each each, IntPtr data);
  [DllImport("user32.dll")] static extern bool EnumChildWindows(IntPtr parent, Each each, IntPtr data);
  [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern int GetClassNameW(IntPtr window, StringBuilder text, int most);
  [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern IntPtr SendMessageTimeoutW(IntPtr window, uint message, IntPtr a, StringBuilder b, uint flags, uint ms, out IntPtr result);
  [DllImport("user32.dll")] static extern bool PostMessageW(IntPtr window, uint message, IntPtr a, IntPtr b);
  [DllImport("user32.dll")] static extern IntPtr GetParent(IntPtr window);
  [DllImport("user32.dll")] static extern bool IsWindowVisible(IntPtr window);
  [DllImport("user32.dll")] static extern bool IsWindowEnabled(IntPtr window);
  [DllImport("user32.dll")] static extern bool GetWindowRect(IntPtr window, out RECT box);
  [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr window, out int pid);
  [DllImport("user32.dll")] static extern bool PrintWindow(IntPtr window, IntPtr dc, uint flags);
  public static IntPtr[] Top(string kind) {
    List<IntPtr> found = new List<IntPtr>();
    EnumWindows(delegate(IntPtr w, IntPtr d) { if (Kind(w) == kind && IsWindowVisible(w)) found.Add(w); return true; }, IntPtr.Zero);
    return found.ToArray();
  }
  public static IntPtr[] Under(IntPtr parent) {
    List<IntPtr> found = new List<IntPtr>();
    EnumChildWindows(parent, delegate(IntPtr w, IntPtr d) { if (IsWindowVisible(w)) found.Add(w); return true; }, IntPtr.Zero);
    return found.ToArray();
  }
  public static string Kind(IntPtr w) { StringBuilder s = new StringBuilder(256); GetClassNameW(w, s, 256); return s.ToString(); }
  public static string Text(IntPtr w) { StringBuilder s = new StringBuilder(16384); IntPtr r; SendMessageTimeoutW(w, 0x0D, (IntPtr)16384, s, 2, 3000, out r); return s.ToString(); }
  public static string Item(IntPtr w, int n) { StringBuilder s = new StringBuilder(4096); IntPtr r; SendMessageTimeoutW(w, 0x0189, (IntPtr)n, s, 2, 3000, out r); return s.ToString(); }
  public static int Owner(IntPtr w) { int pid; GetWindowThreadProcessId(w, out pid); return pid; }
  public static int Row(IntPtr w) { IntPtr r; SendMessageTimeoutW(w, 0x01A1, IntPtr.Zero, null, 2, 3000, out r); return (int)r; }
  public static bool Enabled(IntPtr w) { return IsWindowEnabled(w); }
  public static IntPtr Parent(IntPtr w) { return GetParent(w); }
  public static RECT Box(IntPtr w) { RECT r; GetWindowRect(w, out r); return r; }
  // the click as the button tells it to its parent: it needs no focus
  public static void Click(IntPtr w) { PostMessageW(GetParent(w), 0x0111, IntPtr.Zero, w); }
  public static void Save(IntPtr w, string file) {
    RECT r = Box(w);
    using (Bitmap image = new Bitmap(r.Right - r.Left, r.Bottom - r.Top)) {
      using (Graphics paper = Graphics.FromImage(image)) { IntPtr dc = paper.GetHdc(); PrintWindow(w, dc, 2); paper.ReleaseHdc(dc); }
      image.Save(file, System.Drawing.Imaging.ImageFormat.Png);
    }
  }
}
'@
  Add-Type -AssemblyName System.Drawing
  function Show-Picture([string]$File, [string]$Name) {
    $codec = [Drawing.Imaging.ImageCodecInfo]::GetImageEncoders() | Where-Object MimeType -eq 'image/jpeg'
    $how = [Drawing.Imaging.EncoderParameters]::new(1)
    $how.Param[0] = [Drawing.Imaging.EncoderParameter]::new([Drawing.Imaging.Encoder]::Quality, [long]45)
    $image, $bytes = [Drawing.Image]::FromFile($File), [IO.MemoryStream]::new()
    $image.Save($bytes, $codec, $how); $image.Dispose()
    $text = [Convert]::ToBase64String($bytes.ToArray())
    for ($i = 0; $i -lt $text.Length; $i += 8000) { Write-Host "IMG $Name $($text.Substring($i, [math]::Min(8000, $text.Length - $i)))" }
  }

  $iscc = "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe"
  Say "ISCC $((Get-Item $iscc).VersionInfo.ProductVersion)"
  $answers = 'C:\proof-mic\microfone.json'
  $null = New-Item -ItemType Directory -Force (Split-Path $answers)
  $dist = Join-Path $work 'dist'
  $null = New-Item -ItemType Directory -Force "$dist\ritmelli\_internal\icone"
  Copy-Item "$($trees.head)\installer\ritmelli.ico" "$dist\ritmelli\_internal\icone\ritmelli.ico"
  Set-Content "$dist\TERCEIROS.txt", "$dist\voices-license.txt" 'a stand-in'
  Set-Content "$dist\voices.iss" '#define VoicesMB "325"', '#define VoicesUrl "https://127.0.0.1"', '#define VoicesList ""'
  Add-Type -OutputAssembly "$dist\ritmelli\ritmelli.exe" -OutputType WindowsApplication -IgnoreWarnings -TypeDefinition @'
using System;
using System.IO;
static class App {
  static int Main(string[] given) {
    int at = Array.IndexOf(given, "--saida");
    if (at < 0) return 0;
    string answer = @"C:\proof-mic\microfone.json";
    if (!File.Exists(answer)) return 1;
    File.Copy(answer, given[at + 1], true);
    return File.ReadAllText(answer).Contains("\"ok\": true") ? 0 : 1;
  }
}
'@
  function Build-Setup([string]$Tree, [string]$Name, [string]$Old, [string]$New) {
    $iss = Join-Path $trees[$Tree] 'installer\ritmelli.iss'
    if ($Old) {
      $text = [IO.File]::ReadAllText($iss)
      if (([regex]::Matches($text, "(?m)^$([regex]::Escape($Old))\r?$")).Count -ne 1) { throw "no one line '$Old' in $iss" }
      $iss = Join-Path $trees[$Tree] "installer\proof-$Name.iss"
      [IO.File]::WriteAllText($iss, $text.Replace($Old, $New), [Text.UTF8Encoding]::new($true))
    }
    & $iscc /Q "/DVersion=0.900.0" "/DApp=$dist\ritmelli" "/O$work\out" "/F$Tree-$Name" $iss | Out-Host
    if ($LASTEXITCODE) { throw "ISCC exited with $LASTEXITCODE on $Tree $Name" }
    "$work\out\$Tree-$Name.exe"
  }
  $arm = @{}
  foreach ($t in 'head', 'base') { $arm[$t] = Build-Setup $t 'arm64' 'ArchitecturesAllowed=x64os' 'ArchitecturesAllowed=arm64' }
  $page = @{ head = Build-Setup 'head' 'page'; base = Build-Setup 'base' 'page' }
  $restart = Build-Setup 'head' 'restart' 'RestartApplications=no' "RestartApplications=no`r`nAlwaysRestart=yes"
  Say "compiled: $((Get-ChildItem "$work\out").Name -join ', ')"

  function Read-Text([string]$File, [string]$Key) {
    $line = @(Get-Content -LiteralPath $File -Encoding UTF8 | Where-Object { $_.StartsWith("$Key=") })
    if ($line.Count -ne 1) { throw "$($line.Count) lines $Key in $File" }
    $line[0].Substring($Key.Length + 1)
  }
  function Stop-Setup([string]$File) {
    $name = [IO.Path]::GetFileNameWithoutExtension($File)
    Get-Process | Where-Object Name -like "$name*" | Stop-Process -Force -ErrorAction SilentlyContinue
    Start-Sleep 1
  }
  $inno = Split-Path $iscc
  $iss, $mudos, $isl = "$($trees.head)\installer\ritmelli.iss", "$($trees.head)\installer\mudos.iss", "$($trees.head)\installer\pt-BR.isl"

  Say '--- item 5: the setup that takes only ARM, on this x64 Windows'
  $old = @{ pt = Read-Text $isl 'WindowsVersionNotSupported'; en = Read-Text "$inno\Default.isl" 'WindowsVersionNotSupported' }
  foreach ($t in 'head', 'base') {
    foreach ($lang in 'pt', 'en') {
      $log = "$work\arm-$t-$lang.log"
      $p = Start-Process -FilePath $arm[$t] -ArgumentList '/SP-', "/LANG=$lang", "/LOG=`"$log`"" -PassThru
      $null = $p.Handle
      $box = Wait-Until 30 { @([Win]::Top('#32770')) | Where-Object { (Get-Process -Id ([Win]::Owner($_)) -ErrorAction SilentlyContinue).Name -like "$t-arm64*" } | Select-Object -First 1 }
      if (-not $box) { Get-Content $log | Out-Host; throw "no message box of the $t setup in $lang" }
      Start-Sleep 1
      $shown = @([Win]::Under($box) | ForEach-Object { [Win]::Text($_) } | Where-Object { $_ })
      [Win]::Save($box, "$work\arm-$t-$lang.png"); Show-Picture "$work\arm-$t-$lang.png" "arm-$t-$lang"
      $want = if ($t -eq 'head') { Read-Text $iss "$lang.WindowsVersionNotSupported" } else { $old[$lang] }
      Check "the $t setup in $lang shows its text" ($shown -contains $want) ($shown -join ' | ')
      [Win]::Click((@([Win]::Under($box)) | Where-Object { [Win]::Kind($_) -eq 'Button' } | Select-Object -First 1))
      if (-not $p.WaitForExit(15000)) { Stop-Setup $arm[$t]; Say 'the setup was stopped' } else { Say "the setup exited with $($p.ExitCode), and installed: $(Test-Path "$env:ProgramFiles\Ritmelli")" }
    }
  }

  # The wizard, page by page as a person goes through it, to its last page.
  function Open-LastPage([string]$File, [string]$Lang, [string]$Log) {
    $p = Start-Process -FilePath $File -ArgumentList '/SP-', "/LANG=$Lang", "/LOG=`"$Log`"" -PassThru
    $null = $p.Handle
    $seen, $since = '', [DateTime]::MinValue
    $end = (Get-Date).AddSeconds(90)
    while ((Get-Date) -lt $end) {
      Start-Sleep -Milliseconds 250
      $form = @([Win]::Top('TWizardForm'))[0]
      if (-not $form) { if ($p.HasExited) { throw "the setup exited with $($p.ExitCode) before its last page" }; continue }
      $all = @([Win]::Under($form))
      $go = $all | Where-Object { [Win]::Kind($_) -eq 'TNewButton' -and [Win]::Text($_) -match '^&?(Avan|Next|Instalar|Install|Concluir|Finish)' } | Select-Object -First 1
      if (-not $go) { continue }
      if ([Win]::Text($go) -match 'Concluir|Finish') { Start-Sleep 1; return [pscustomobject]@{ Process = $p; Form = $form; Go = $go } }
      if (-not [Win]::Enabled($go)) {
        $accept = $all | Where-Object { [Win]::Kind($_) -eq 'TNewRadioButton' } | Select-Object -First 1
        if ($accept) { [Win]::Click($accept) }
        continue
      }
      $now = @($all | Where-Object { [Win]::Kind($_) -eq 'TNewStaticText' } | ForEach-Object { [Win]::Text($_) }) -join '|'
      if ($now -ne $seen -or ([DateTime]::UtcNow - $since).TotalSeconds -gt 20) { $seen, $since = $now, [DateTime]::UtcNow; [Win]::Click($go) }
    }
    Get-Content $Log -Tail 20 | Out-Host
    throw 'the last page did not come in 90 s'
  }

  Say '--- item 6: the last page'
  $device = 'UMC404HD 192k'
  $states = [ordered]@{
    ok = '{"ok": true, "conferencia": "devices: 2 checked, all with sound", "aparelhos": []}'
    failed = '{"ok": false, "erro": "PermissionError: [WinError 5] Access is denied"}'
    'no file' = $null
    both = "{`"ok`": false, `"erro`": `"the audio service did not start`", `"conferencia`": `"devices: 2 checked, 1 silent`", `"aparelhos`": [`"$device`"]}"
    silent = "{`"ok`": true, `"conferencia`": `"devices: 2 checked, 1 silent`", `"aparelhos`": [`"$device`"]}"
  }
  $tops = @{}
  $runs = @(foreach ($lang in 'pt', 'en') { foreach ($s in $states.Keys) { , @('head', 'page', $lang, $s) } }) +
    @(foreach ($lang in 'pt', 'en') { foreach ($s in 'ok', 'failed', 'both') { , @('head', 'restart', $lang, $s) } }) + , @('base', 'page', 'pt', 'failed')
  foreach ($r in $runs) {
    $t, $kind, $lang, $s = $r
    $what = "$t $kind $lang, $s"
    Remove-Item $answers -ErrorAction SilentlyContinue
    if ($states[$s]) { [IO.File]::WriteAllText($answers, $states[$s]) }
    $file = if ($kind -eq 'restart') { $restart } else { $page[$t] }
    $log = "$work\$($what -replace '\W+', '-').log"
    $last = Open-LastPage $file $lang $log
    $all = @([Win]::Under($last.Form))
    $label = $all | Where-Object { [Win]::Kind($_) -eq 'TNewStaticText' } | Sort-Object { [Win]::Text($_).Length } -Descending | Select-Object -First 1
    $text, $box, $frame = [Win]::Text($label), [Win]::Box($label), [Win]::Box([Win]::Parent($label))
    $below = @($all | Where-Object { [Win]::Kind($_) -in 'TNewCheckListBox', 'TNewRadioButton' })
    $names = @($below | ForEach-Object { if ([Win]::Kind($_) -eq 'TNewCheckListBox') { "box '$([Win]::Item($_, 0))'" } else { "option '$([Win]::Text($_))'" } })
    $at = @($below | ForEach-Object { [Win]::Box($_).Top - $frame.Top })
    # the list box goes on, empty, past its only row
    $ends = @($below | ForEach-Object { if ([Win]::Kind($_) -eq 'TNewCheckListBox') { [Win]::Box($_).Top + [Win]::Row($_) - $frame.Top } else { [Win]::Box($_).Bottom - $frame.Top } })
    $high = $frame.Bottom - $frame.Top
    Say "$what`: text from $($box.Top - $frame.Top) to $($box.Bottom - $frame.Top), $($names -join ', ') at $($at -join ', '), to $($ends -join ', '), page $high high"
    Say "$what`: $($text.Trim() -replace "`r`n", ' / ')"
    $shot = "$work\$($what -replace '\W+', '-').png"
    [Win]::Save($last.Form, $shot); Show-Picture $shot ($what -replace '\W+', '-')
    $mic = Read-Text $mudos "$lang.MicSetupFailed"
    $quiet = (Read-Text $mudos "$lang.SilentDevice") -replace '%1', $device
    $finish = Read-Text $(if ($lang -eq 'pt') { $isl } else { "$inno\Default.isl" }) 'ClickFinish'
    $wanted = $s -in 'failed', 'no file', 'both'
    if ($t -eq 'base') { Check "$what`: the page of the base says nothing of the failure" ($text.IndexOf($mic) -lt 0 -and $text.Contains($finish)) }
    else {
      Check "$what`: the sentence of the failure is $(if (-not $wanted) { 'not ' })there" ($text.Contains($mic) -eq $wanted)
      if ($s -in 'both', 'silent') { Check "$what`: so is the one of the silent device, after it" ($text.IndexOf($quiet) -gt $text.IndexOf($mic)) }
      if ($kind -eq 'page') { Check "$what`: 'Click Finish' is the last" ($text.Trim().EndsWith($finish)) }
      $tops["$kind $lang $s"] = [pscustomobject]@{ Height = $box.Bottom - $box.Top; At = $at }
      $was = $tops["$kind $lang ok"]
      if ($s -ne 'ok') {
        $down = ($box.Bottom - $box.Top) - $was.Height
        $moved = @(0..($at.Count - 1) | ForEach-Object { $at[$_] - $was.At[$_] })
        Check "$what`: the text is $down taller, and what is below moved as much" ($down -gt 0 -and -not ($moved -ne $down)) ($moved -join ', ')
      }
      Check "$what`: what is below starts after the text and ends inside the page" ($below.Count -eq $(if ($kind -eq 'page') { 1 } else { 2 }) -and ($at | Measure-Object -Minimum).Minimum -ge $box.Bottom - $frame.Top -and ($ends | Measure-Object -Maximum).Maximum -le $high)
    }
    if ($kind -eq 'page') {
      [Win]::Click($last.Go)
      $code = if ($last.Process.WaitForExit(60000)) { $last.Process.ExitCode } else { 'none, it still runs' }
      Check "$what`: the exit code" ($code -eq $(if ($wanted) { 9 } else { 0 })) "$code"
    }
    # the restart page never gets its click: this machine would restart
    Stop-Setup $file
  }
}

# ----- item 9: the comparison of machine_setup.ps1, over the log of a real setup and the same with other words
Part 'machine' {
  $real = Join-Path $work 'head-page-pt-ok.log'
  if (-not (Test-Path $real)) {
    Set-Content $real '2027-01-02 08:00:00.000   Parameters: --microfone instala-todos --tarefa --saida "C:\x\microfone.json"', '2027-01-02 08:00:01.000   Process exit code: 0'
    Say 'the log here is made by hand: no setup ran'
  }
  $other = Join-Path $work 'other-words.log'
  (Get-Content $real) -replace 'Parameters: ', 'Arguments: ' -replace 'Process exit code: ', 'Ended with ' | Set-Content $other
  foreach ($t in 'head', 'base') {
    . ([scriptblock]::Create((Get-Function $t 'machine_setup.ps1' 'Get-Exits')))
    $compare = [scriptblock]::Create((Get-Lines $t 'machine_setup.ps1' '  $before, $after = ' '  $broken = '))
    foreach ($case in @('two logs with [Run] lines', $real, $real, $true), @('two logs with no line of [Run]', $other, $other, ($t -eq 'base')), @('no line of [Run] as SYSTEM alone', $real, $other, $false)) {
      $user, $system = $case[1], $case[2]
      $said = try { "passes: $(@(. $compare)[-1])"; $passed = $true } catch { "stops: $_"; $passed = $false }
      Check "$t, $($case[0]) $(if ($case[3]) { 'pass' } else { 'stop' })" ($passed -eq $case[3]) "$said, $((Get-Exits $user).Count) lines read from the first"
    }
  }
}

# ----- item 8: R4 and R10 of run_mode.ps1 alone, against the app in --mock
Part 'mode' {
  Add-Type -AssemblyName System.Net.Http
  $python = if ($onWindows) { "$($trees.head)\.venv\Scripts\python.exe" } else { "$($trees.head)/.venv/bin/python" }
  if (-not (Test-Path $python)) { Push-Location $trees.head; uv sync --locked --quiet; if ($LASTEXITCODE) { throw 'uv sync' }; Pop-Location }
  $realSend, $realState = ${function:Send-Command}, ${function:Get-PcState}
  function Start-Mock([string]$Seed) {
    $file = Join-Path $work 'seed.json'
    [IO.File]::WriteAllText($file, $Seed)
    $start = [Diagnostics.ProcessStartInfo]::new($python, "-m ritmelli.app --mock --seed `"$file`"")
    $start.UseShellExecute, $start.RedirectStandardInput, $start.RedirectStandardOutput, $start.WorkingDirectory = $false, $true, $true, $trees.head
    $p = [Diagnostics.Process]::Start($start)
    $script:Pc = ($p.StandardOutput.ReadLine() | ConvertFrom-Json).pc
    $p
  }
  function Stop-Mock($App) { $App.StandardInput.Close(); if (-not $App.WaitForExit(10000)) { $App.Kill(); throw 'the mock did not exit' } }
  function Show-State($Of) { "$($Of.playback.status) $($Of.playback.track.ref), queue $(@($Of.queue.items | ForEach-Object { "$($_.qid) $($_.ref)" }) -join ', ')" }

  Say '--- R4'
  $sep = [IO.Path]::DirectorySeparatorChar
  foreach ($t in 'head', 'base') {
    # on Linux, the same lines with its separator
    $r4 = [scriptblock]::Create((Get-Lines $t 'run_mode.ps1' '  $files = @(Get-ChildItem' '  $log = Get-Content').Replace('\', "$sep"))
    $said4 = [scriptblock]::Create((Get-Lines $t 'run_mode.ps1' '  "R4: PASS' '  $at = '))
    $cases = @('no pedal', '{}', '', '', ''), @('the pedal', '{"voice": {"pedal": {"voices": ["deep", "high"]}}}', '', '', '')
    if ($t -eq 'head') { $cases += @('the exe without alien', '{}', 'alien', '', ''), @('the state without alien', '{}', '', 'alien', ''), @('both lists empty', '{}', '*', '*', '') }
    foreach ($case in $cases) {
      $app = Join-Path $work "app-$t"
      if (Test-Path $app) { Remove-Item $app -Recurse -Force }
      $exe = Join-Path $app 'ritmelli.exe'
      $effects = [IO.Path]::Combine($app, '_internal', 'ritmelli', 'features', 'voice', 'effects')
      $null = New-Item -ItemType Directory -Force $effects
      Copy-Item ([IO.Path]::Combine($trees[$t], 'src', 'ritmelli', 'features', 'voice', 'effects', '*.toml')) $effects
      if ($case[2]) { Remove-Item (Join-Path $effects "$($case[2]).toml") }
      $drop = $case[3]
      function Get-PcState {
        $state = & $realState
        if ($drop) { $state.voice.effects = @($state.voice.effects | Where-Object { $_.id -notlike $drop }) }
        $state
      }
      $mock = Start-Mock $case[1]
      try {
        $log, $window = 'the first line', [pscustomobject]@{ Current = [pscustomobject]@{ Name = 'Ritmelli' } }
        $ids = @((Get-PcState).voice.effects.id)
        $said = try { . $r4; "passes: $(. $said4)"; $passed = $true } catch { "stops: $_"; $passed = $false }
        $want = if ($t -eq 'head') { $case[0] -in 'no pedal', 'the pedal' } else { $case[0] -eq 'no pedal' }
        Check "$t R4, $($case[0]) $(if ($want) { 'passes' } else { 'stops' })" ($passed -eq $want) "$($ids.Count) in the state, $said"
      } finally { Stop-Mock $mock }
    }
  }
  function Get-PcState { & $realState }

  Say '--- R10'
  $Video = 'dQw4w9WgXcQ'
  $record = [pscustomobject]@{ id = $Video; duration = 200 }
  $link = "https://yewtu.be/watch?v=$Video"
  $queued = "youtube:$link shelf:$($record.id)"
  $shelf = "{`"id`": `"$Video`", `"title`": `"One`", `"duration`": 200.0, `"youtube_id`": `"$Video`", `"thumb`": null, `"channel`": null, `"added`": `"2027-01-01T00:00:00+00:00`"}"
  $job = "{`"id`": `"youtube:$link`", `"kind`": `"save`", `"label`": `"One`", `"status`": `"done`", `"progress`": 1.0, `"error`": null, `"record_id`": `"$Video`", `"play`": false, `"started`": 0.0}"
  $deck = "{`"track`": {`"ref`": `"shelf:$Video`", `"title`": `"One`", `"duration`": 200.0}, `"status`": `"paused`"}"
  $entries = "{`"qid`": `"q1`", `"ref`": `"youtube:$link`", `"title`": `"One`", `"job`": `"youtube:$link`"}, {`"qid`": `"q2`", `"ref`": `"shelf:$Video`", `"title`": `"One`", `"duration`": 200.0}, {`"qid`": `"q3`", `"ref`": `"mock:two`", `"title`": `"Two`"}"
  $seed = "{`"library`": {`"shelf`": [$shelf], `"downloads`": [$job]}, `"queue`": {`"items`": [$entries], `"next_qid`": 4}, `"playback`": $deck}"
  foreach ($t in 'head', 'base') {
    $r10 = [scriptblock]::Create((Get-Lines $t 'run_mode.ps1' '  $before = Get-PcState' '  $at = '))
    $cases = , @('two skips', 0)
    if ($t -eq 'head') { $cases += @('the first skip does nothing', 1), @('the second skip does nothing', 2) }
    foreach ($case in $cases) {
      $script:skips, $script:drop = 0, $case[1]
      function Send-Command($Site, $Name, $Body = @{}) {
        if ($Name -eq 'skip' -and ++$script:skips -eq $script:drop) { return }
        & $realSend $Site $Name $Body
      }
      $mock = Start-Mock $seed
      try {
        Say "before: $(Show-State (Get-PcState))"
        $played = [DateTime]::UtcNow
        $said = try { "passes: $(. $r10)"; $passed = $true } catch { "stops: $_"; $passed = $false }
        $want = $t -eq 'head' -and $case[1] -eq 0
        Check "$t R10, $($case[0]): it $(if ($want) { 'passes' } else { 'stops' })" ($passed -eq $want) "$said. After $script:skips skips asked: $(Show-State (Get-PcState))"
      } finally { Stop-Mock $mock }
    }
  }
}

# ----- item 3: the $children block, with a pid that Windows really gave out again
Part 'children' {
  Add-Type -IgnoreWarnings -TypeDefinition @'
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Text;
public static class Again {
  [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)] struct STARTUPINFO {
    public int cb; public string a, desktop, title; public int x, y, w, h, cw, ch, fill, flags; public short show, c2; public IntPtr r2, i, o, e;
  }
  struct PROCESS_INFORMATION { public IntPtr Process, Thread; public int Pid, Tid; }
  [DllImport("kernel32.dll", SetLastError = true, CharSet = CharSet.Unicode)] static extern bool CreateProcessW(string app, StringBuilder command, IntPtr p, IntPtr t, bool inherit, uint flags, IntPtr env, string folder, ref STARTUPINFO start, out PROCESS_INFORMATION made);
  [DllImport("kernel32.dll")] static extern bool TerminateProcess(IntPtr process, uint code);
  [DllImport("kernel32.dll")] static extern uint ResumeThread(IntPtr thread);
  [DllImport("kernel32.dll")] static extern bool CloseHandle(IntPtr handle);
  public static int Tries;
  static PROCESS_INFORMATION Start(string command, uint flags) {
    STARTUPINFO s = new STARTUPINFO(); s.cb = Marshal.SizeOf(typeof(STARTUPINFO));
    PROCESS_INFORMATION p;
    if (!CreateProcessW(null, new StringBuilder(command), IntPtr.Zero, IntPtr.Zero, false, 0x08000000 | flags, IntPtr.Zero, null, ref s, out p)) throw new System.ComponentModel.Win32Exception();
    return p;
  }
  public static HashSet<int> Seen = new HashSet<int>();
  public static int Run(string command) { PROCESS_INFORMATION p = Start(command, 0); CloseHandle(p.Thread); CloseHandle(p.Process); return p.Pid; }
  // starts the command, held before its first instruction, until one gets a pid of the set; the others end there
  public static Process Until(int[] wanted, string command, int seconds) {
    HashSet<int> set = new HashSet<int>(wanted);
    Stopwatch clock = Stopwatch.StartNew();
    for (Tries = 1; clock.Elapsed.TotalSeconds < seconds; Tries++) {
      PROCESS_INFORMATION p = Start(command, 4);
      Seen.Add(p.Pid);
      // a pid and the id of a thread come from one list: a thread more now and then, so each number gets both uses
      if (Tries % 997 == 0) new System.Threading.Thread(delegate() { }).Start();
      if (set.Contains(p.Pid)) {
        Process found = Process.GetProcessById(p.Pid);
        IntPtr kept = found.Handle;
        ResumeThread(p.Thread); CloseHandle(p.Thread); CloseHandle(p.Process);
        return found;
      }
      TerminateProcess(p.Process, 0); CloseHandle(p.Thread); CloseHandle(p.Process);
    }
    return null;
  }
}
'@
  # a program with no console that starts a child and ends: the child keeps the pid of a process that is no more
  $leaves = Join-Path $work 'leaves.exe'
  Add-Type -OutputAssembly $leaves -OutputType WindowsApplication -IgnoreWarnings -TypeDefinition @'
using System.Diagnostics;
static class Leaves {
  static int Main(string[] given) {
    if (given.Length > 0) { System.Threading.Thread.Sleep(900000); return 0; }
    ProcessStartInfo child = new ProcessStartInfo(System.Reflection.Assembly.GetExecutingAssembly().Location, "stay");
    child.UseShellExecute = false;
    Process.Start(child);
    return 0;
  }
}
'@
  foreach ($n in 1..40) { $null = [Again]::Run("`"$leaves`"") }
  Start-Sleep 8
  $all = @(Get-CimInstance Win32_Process)
  $older = @($all | Where-Object { $_.ParentProcessId -and $_.ParentProcessId -notin $all.ProcessId })
  $gone = @($older.ParentProcessId | Sort-Object -Unique)
  Say "$($older.Count) processes of $($gone.Count) parents that ended, among them $(@($older | Where-Object Name -ne 'leaves.exe' | ForEach-Object { "$($_.Name) of $($_.ParentProcessId)" }) -join ', ')"
  $app = [Again]::Until($gone, "`"$leaves`"", 200)
  Say "$([Again]::Tries) starts took $([Again]::Seen.Count) pids, from $(([Again]::Seen | Measure-Object -Minimum).Minimum) to $(([Again]::Seen | Measure-Object -Maximum).Maximum)"
  if ($app) { Say 'the pid of the app is one that Windows gave out again' }
  else {
    Say 'NOTE: no pid of an ended parent came again. The older process is the real csrss.exe of this machine, with its real birth, and only its parent is changed to the pid of the app'
    $app = Start-Process $leaves -PassThru
    $null = $app.Handle
    $older = @($all | Where-Object Name -eq 'csrss.exe')
    function Get-CimInstance {
      CimCmdlets\Get-CimInstance @args | ForEach-Object {
        if ($_.Name -eq 'csrss.exe') { $_ | Select-Object Name, ProcessId, CreationDate, ExecutablePath, @{ n = 'ParentProcessId'; e = { [uint32]$app.Id } } } else { $_ }
      }
    }
  }
  if (-not $app.WaitForExit(20000)) { throw 'the app did not close' }
  Start-Sleep 2
  Say "the app: pid $($app.Id), born $($app.StartTime.ToString('HH:mm:ss.ffffff')), closed $($app.HasExited)"
  $all = @(Get-CimInstance Win32_Process | Where-Object ParentProcessId -eq $app.Id)
  foreach ($c in $all) { Say "  parent $($c.ParentProcessId): $($c.Name) $($c.ProcessId), born $($c.CreationDate.ToString('HH:mm:ss.ffffff'))" }
  $old = @($all | Where-Object ProcessId -in $older.ProcessId | ForEach-Object ProcessId | Sort-Object)
  $real = @($all | Where-Object ProcessId -notin $older.ProcessId | ForEach-Object ProcessId | Sort-Object)
  Check 'there is an older process and a real child, both with the pid of the app as their parent' ($old -and $real) "older $old, real $real"
  $bystander = Start-Process cmd.exe -ArgumentList '/d /c exit 0' -WindowStyle Hidden -PassThru
  $null = $bystander.Handle
  $null = $bystander.WaitForExit(10000)
  $defaultApp, $localDraft = "$env:ProgramFiles\Ritmelli-none", "$work\draft"
  foreach ($t in 'head', 'base') {
    $text = Get-Given $t 'clean_machine.ps1' '$children'
    foreach ($as in 'the app', 'the second start') {
      $opened, $second = if ($as -eq 'the app') { $app, $null } else { $bystander, $app }
      . ([scriptblock]::Create($text))
      $counted = @(& $children | ForEach-Object ProcessId | Sort-Object)
      $want = if ($t -eq 'head') { $real } else { @($old + $real | Sort-Object) }
      Check "$t, $as`: it counts $(if ($t -eq 'head') { 'the real child only' } else { 'the older process too' })" ("$counted" -eq "$want") "counted $counted"
    }
  }
  Get-Process leaves -ErrorAction SilentlyContinue | Stop-Process -Force
}

Say "===== $(if ($wrong) { "WRONG: $($wrong -join '; ')" } else { 'every check is ok' })"
if ($wrong) { exit 1 }
# the rest of the job has nothing to do here
exit 0
