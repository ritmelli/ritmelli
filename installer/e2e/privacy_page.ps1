# The page of the privacy policy on Windows, for a draft that closes without a merge. It exits with 1 when a check fails.
#Requires -RunAsAdministrator
param([Parameter(Mandatory)][string]$Build)
$ErrorActionPreference = 'Stop'
. "$PSScriptRoot\test_build.ps1"
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes, System.Drawing
Add-Type -Namespace RunMode -Name Native -MemberDefinition @'
[DllImport("user32.dll")] public static extern bool PrintWindow(IntPtr window, IntPtr dc, uint flags);
[DllImport("user32.dll")] public static extern IntPtr SendMessage(IntPtr window, uint message, IntPtr w, IntPtr l);
[DllImport("user32.dll")] public static extern bool SetCursorPos(int x, int y);
[DllImport("user32.dll")] public static extern void mouse_event(uint flags, int x, int y, int data, UIntPtr extra);
[DllImport("user32.dll")] public static extern void keybd_event(byte key, byte scan, uint flags, UIntPtr extra);
[DllImport("user32.dll", CharSet = CharSet.Unicode)] public static extern IntPtr FindWindow(string kind, string title);
[StructLayout(LayoutKind.Sequential)] public struct Pointer { public int Size, Flags; public IntPtr Shape; public int X, Y; }
[DllImport("user32.dll")] public static extern bool GetCursorInfo(ref Pointer pointer);
[DllImport("user32.dll")] public static extern IntPtr LoadCursor(IntPtr from, IntPtr name);
[DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
public static string Under() {
  var p = new Pointer(); p.Size = Marshal.SizeOf(p); GetCursorInfo(ref p);
  return "pointer at " + p.X + "," + p.Y + ", shape " + p.Shape + " (hand is " + LoadCursor(IntPtr.Zero, (IntPtr)32649) + ")";
}
'@
# These two scripts run when they are dot-sourced, so only one function of each comes from them: the photo by PrintWindow,
# and the setup run as SYSTEM by a task, which it deletes
foreach ($from in @('run_mode', 'Save-Window'), @('machine_setup', 'Install-AsSystem')) {
  $ast = [Management.Automation.Language.Parser]::ParseFile("$PSScriptRoot\$($from[0]).ps1", [ref]$null, [ref]$null)
  . ([scriptblock]::Create($ast.Find({ param($n) $n.Name -eq $from[1] }, $true).Extent.Text))
}

# Goes at the end of choices.iss in each setup below but the last two. It writes to the file of /probe= the name of each page and, on the
# page of the policy, its text, the sizes of its letters in twips, its links, and where the last one is on the screen.
$probe = @'

type
  TLetter = record
    Size, Mask, Effects: LongWord;
    Height: Longint;
    Rest: array[0..18] of Longint;
  end;
function LetterAt(Wnd: HWND; Msg, Selection: LongWord; var Letter: TLetter): Longint; external 'SendMessageW@user32.dll stdcall';
function PlaceOf(Wnd: HWND; Msg: LongWord; var Place: TPoint; Index: Longint): Longint; external 'SendMessageW@user32.dll stdcall';
function ToScreen(Wnd: HWND; var Place: TPoint): BOOL; external 'ClientToScreen@user32.dll stdcall';
procedure Say(S: String);
begin
  while not SaveStringToFile(ExpandConstant('{param:probe}'), Utf8Encode(S + #13#10), True) do
    Sleep(50);
end;
<event('CancelButtonClick')>
procedure ProbeCancel(CurPageID: Integer; var Cancel, Confirm: Boolean);
begin
  Confirm := False;
end;
<event('CurPageChanged')>
procedure ProbePage(CurPageID: Integer);
var
  Box: HWND;
  S, Size, Sizes, Links: String;
  Letter: TLetter;
  Place: TPoint;
  I, Last, Down: Integer;
  InLink: Boolean;
begin
  if CurPageID <> wpWelcome then
    Say('page ' + WizardForm.PageNameLabel.Caption + '|' + WizardForm.PageDescriptionLabel.Caption);
  if CurPageID = wpLicense then
    Say('window ' + IntToStr(WizardForm.Handle));
  if CurPageID < 100 then
    Exit;
  Box := TOutputMsgMemoWizardPage(PageFromID(CurPageID)).RichEditViewer.Handle;
  S := TOutputMsgMemoWizardPage(PageFromID(CurPageID)).RichEditViewer.Text;
  SaveStringToFile(ExpandConstant('{param:probe}.page'), Utf8Encode(S), False);
  StringChangeEx(S, #10, '', True);
  Letter.Size := 92;
  SendMessage(Box, 11, 0, 0);
  for I := 1 to Length(S) do begin
    SendMessage(Box, 177, I - 1, I);
    LetterAt(Box, 1082, 1, Letter);
    if Letter.Effects and 1 <> 0 then Size := ' title ' else Size := ' text ';
    Size := Size + IntToStr(Letter.Height);
    if (S[I] <> #13) and (Pos(Size + ' ', Sizes + ' ') = 0) then
      Sizes := Sizes + Size;
    if Letter.Effects and 32 = 0 then
      InLink := False
    else begin
      if not InLink then begin
        Last := I - 1;
        Links := Links + ' ';
      end;
      InLink := True;
      Links := Links + S[I];
    end;
  end;
  SendMessage(Box, 177, 0, 0);
  SendMessage(Box, 277, 6, 0);
  SendMessage(Box, 11, 1, 0);
  Down := SendMessage(Box, 201, Last, 0);
  SendMessage(Box, 182, 0, Down);
  PlaceOf(Box, 214, Place, Last);
  ToScreen(Box, Place);
  SendMessage(Box, 277, 6, 0);
  Say('sizes ' + IntToStr(WizardForm.Font.Size) + Sizes);
  Say('links' + Links);
  Say('last ' + IntToStr(Place.X) + ' ' + IntToStr(Place.Y) + ' ' + IntToStr(Down));
  Say('box ' + IntToStr(Box));
end;
'@
$u = { param($s) [regex]::Unescape($s) }
$rtf, $messages = "AnsiString(Rtf + '}'));", "`r`n[CustomMessages]"
$guard, $failure = "  if WizardSilent then`r`n    Exit;`r`n", "  RaiseException('planted failure');`r`n"
$font, $large = 'WizardForm.Font.Size * 2', @($messages, "`r`n[LangOptions]`r`nDialogFontName=Tahoma`r`nDialogFontSize=12$messages")
# each setup, by what goes out of choices.iss and what comes in, in pairs. The last two hold the whole app of the build
$setups = [ordered]@{
  head = @()
  large = $large
  more = @('Controller"', 'Controller;More"', $messages, "$messages`r`npt.MoreTitle=More`r`nen.MoreTitle=More`r`npt.MoreText=One line.`r`nen.MoreText=One line.")
  tab = '\tx200', ''
  hang = '\fi-200', ''
  paragraph = 'I := 0 to GetArrayLength(Lines)', 'I := 1 to GetArrayLength(Lines)'
  section = 'GetArrayLength(Sections) - 1', '0'
  title = (& $u 'pt.PrivacyTitle=Pol\u00edtica de privacidade'), (& $u 'pt.PrivacyTitle=Licen\u00e7a')
  sentence = 'en.PrivacyDescription=See when', 'en.PrivacyDescription=See how'
  raw = "'\u' + IntToStr(Ord(S[I])) + '?'", 'S[I]'
  late = 'Page(wpLicense', 'Page(wpInfoBefore'
  saves = $rtf, "$rtf`r`n  if not WizardSilent then RegWriteStringValue(HKLM64, 'SOFTWARE\Ritmelli', 'PrivacySeen', '1');"
  typed = $rtf, "AnsiString(Rtf + '}')).RichEditViewer.ReadOnly := False;"
  small = $font, '8'
  fixed = $large + $font + '18'
  unlinked = 'https://github.com/ritmelli/ritmelli/blob/main/PRIVACIDADE.md#', 'github.com/ritmelli/ritmelli/blob/main/PRIVACIDADE.md#'
  guarded = $guard, "$guard$failure"
  unguarded = $guard, $failure
}
$shown = @{
  pt = (& $u 'Licen\u00e7a das vozes'), (& $u 'Pol\u00edtica de privacidade'), (& $u 'Licen\u00e7a'), 'Veja quando o Ritmelli acessa a internet e o que ele faz com os seus dados.'
  en = 'Voices License', 'Privacy Policy', 'License', 'See when Ritmelli connects to the internet and what it does with your data.'
}

# $name, $language and $said come from the Use-Setup that runs the check, or from the end of this file, and $seen from the test.
function Check([string]$Item, [scriptblock]$Test, [switch]$Plant) {
  $script:seen = ''
  $holds = [bool](& $Test) -ne [bool]$Plant
  if (-not $holds) { $script:failed++ }
  Write-Host "$(if ($holds) { 'PASS' } else { 'FAIL' }) item $Item, $name, ${language}: $script:seen"
}
function Read-Said([string]$Word) {
  Get-Content -LiteralPath $said -Encoding UTF8 -ErrorAction SilentlyContinue | Where-Object { $_ -like "$Word *" } | ForEach-Object { $_.Substring($Word.Length + 1) }
}
function Read-Page([string]$File) { @(Get-Content -LiteralPath $File -Encoding UTF8 | ForEach-Object { ($_ -replace '\s+', ' ').Trim() } | Where-Object { $_ }) }
function Test-Text {
  $page, $policy = (Read-Page "$said.page"), (Read-Page "$work\want-$language.txt")
  $script:seen = "$($page.Count) paragraphs, and the policy has $($policy.Count)"
  ($page -join "`n") -ceq ($policy -join "`n") -and "$page" -notmatch '@'
}
function Test-Titles { $script:seen = @(Read-Said page)[1]; $seen -ceq "$($shown[$language][1])|$($shown[$language][3])" }
function Test-Ascii { $script:seen = "$(@([IO.File]::ReadAllBytes("$said.rtf") | Where-Object { $_ -gt 126 }).Count) bytes above 126 in the RTF"; $seen -like '0 *' }
function Test-Order([int[]]$Pages = (0, 1, 2)) { $script:seen = (Read-Said page | ForEach-Object { $_.Split('|')[0] }) -join ', '; $seen -ceq ($shown[$language][$Pages] -join ', ') }
function Test-Kept([string]$Before) { $v = Get-Values $RitmelliKey; $script:seen = "values: $(@($v.Keys | ForEach-Object { "$_ $($v[$_])" }) -join '; ')"; $seen -ceq "values: $Before" }
function Test-Sizes([int]$Points) { $script:seen = Read-Said sizes; $seen -ceq "$Points title $(20 * $Points + 40) text $(20 * $Points)" }
function Test-Links { $script:seen = Read-Said links; $seen -ceq (@([regex]::Matches((Read-Page "$said.page"), 'https?://[^\s)]+|github\.com/[^\s)]+') | ForEach-Object Value) -join ' ') }
function Send-Box([uint32]$Message, [int]$Value) { [int][RunMode.Native]::SendMessage([IntPtr][int]@(Read-Said box)[-1], $Message, [IntPtr]::Zero, [IntPtr]$Value) }
function Get-Top { Send-Box 206 }
function Send-Keys([byte[]]$Keys) {
  foreach ($k in $Keys) { [RunMode.Native]::keybd_event($k, 0, 0, [UIntPtr]::Zero) }
  foreach ($k in $Keys[($Keys.Count - 1)..0]) { [RunMode.Native]::keybd_event($k, 0, 2, [UIntPtr]::Zero) }
  Start-Sleep 1
}
function Send-Mouse([int]$X, [int]$Y, [int]$Wheel) {
  $null = [RunMode.Native]::SetCursorPos($X, $Y)
  Start-Sleep -Milliseconds 300
  foreach ($flag in $(if ($Wheel) { 0x800 } else { 2, 4 })) { [RunMode.Native]::mouse_event($flag, 0, 0, $Wheel, [UIntPtr]::Zero) }
  Start-Sleep 1
}
function Get-Element([string]$Word) { [Windows.Automation.AutomationElement]::FromHandle([IntPtr][int]@(Read-Said $Word)[-1]) }
function Save-Screen([string]$File) {
  $image = [Drawing.Bitmap]::new(1024, 768)
  [Drawing.Graphics]::FromImage($image).CopyFromScreen(0, 0, 0, 0, $image.Size)
  $image.Save($File)
}
function Save-Photo([string]$Step) { Save-Window (Get-Element window) "$work\$name-$language-$Step.png" }

# Opens a setup, accepts the license of the voices, goes on with Enter, runs $Do on the page of the policy and closes it.
function Use-Setup([string]$name, [string]$language, [scriptblock]$Do) {
  $said = "$work\$name-$language.txt"
  Remove-Item -Path "$said*"
  $p = Start-Process -FilePath "$work\$name.exe" -ArgumentList "/LANG=$language", "/probe=`"$said`"" -PassThru
  try {
    if (-not (Wait-Until 60 { Read-Said window })) { throw "$name showed no license page in 60 s" }
    $frame = (Get-Element window).Current.BoundingRectangle
    Send-Mouse ($frame.X + 200) ($frame.Y + 15)
    Send-Keys 0x12, $(if ($language -eq 'pt') { 0x43 } else { 0x41 })
    Send-Keys 0x0D
    if ($name -eq 'late') { Send-Keys 0x0D }
    if (-not (Wait-Until 120 { Read-Said box })) { throw "$name showed no page of the policy in 120 s" }
    & $Do
    $null = [RunMode.Native]::SendMessage([IntPtr][int]@(Read-Said window)[-1], 0x10, [IntPtr]::Zero, [IntPtr]::Zero)
    if (-not $p.WaitForExit(20000)) { throw "$name did not close" }
  } finally {
    if (-not $p.HasExited) { $null = Invoke-Tool taskkill.exe '/T', '/F', '/PID', $p.Id }
  }
}
# The wheel, each photo of the page, and the keys.
function Show-Page {
  $area = (Get-Element box).Current.BoundingRectangle
  Save-Photo start
  Send-Mouse ($area.X + $area.Width / 2) ($area.Y + $area.Height / 2) -120
  Check '5, the wheel' { $script:seen = "the first line in view is $(Get-Top)"; Get-Top }
  Send-Keys 0x11, 0x24
  Save-Photo 00
  for ($n = 1; $n -lt 40; $n++) {
    $top = Get-Top
    Send-Keys 0x22; Save-Photo ('{0:00}' -f $n)
    if ($n -eq 1) { Check '5, Page Down' { $script:seen = "the first line in view is $(Get-Top)"; Get-Top } }
    Send-Keys 0x26; Save-Photo ('{0:00}-up' -f $n)
    if ((Get-Top) -le $top) { break }
  }
  Send-Keys 0x11, 0x23
  Save-Photo end
}
# A click on the last link of the page, the one to the policy. The browser it opens closes.
function Test-Click {
  $link = (Read-Said links).Split(' ')[-1]
  $there = @(Get-Process | ForEach-Object Id)
  [int]$x, [int]$y, [int]$down = (Read-Said last).Split(' ')
  $null = Send-Box 277 0; Send-Keys 0x11, 0x24; $null = Send-Box 182 $down
  Send-Mouse ($x + 4) ($y + 6)
  $script:clicks++
  $box, $front, $window = (Get-Element box).Current.BoundingRectangle, [RunMode.Native]::GetForegroundWindow(), @(Read-Said window)[-1]
  Write-Host "click $clicks, $language, on $($x + 4),$($y + 6), down $down, top $(Get-Top), box $box, $([RunMode.Native]::Under()), front $front, setup $window"
  Save-Screen "$work\click-$clicks-$language.png"
  $opened = Wait-Until 30 { Get-CimInstance Win32_Process | Where-Object { $_.ProcessId -notin $there -and $_.CommandLine -match "$([regex]::Escape($link))`"?\s*$" } | Select-Object -First 1 }
  if (-not $opened) {
    $late = Wait-Until 60 { Get-Process | Where-Object { $_.Id -notin $there -and $_.Name -eq 'msedge' } | Select-Object -First 1 }
    Write-Host "click $clicks, $language, no browser in 30 s; in 60 s more: $([bool]$late)"
    Save-Screen "$work\click-$clicks-$language-late.png"
    if (-not $late) {
      Send-Mouse ($x + 4) ($y + 6)
      $again = Wait-Until 30 { Get-Process | Where-Object { $_.Id -notin $there -and $_.Name -eq 'msedge' } | Select-Object -First 1 }
      Write-Host "click $clicks, $language, clicked again at the same place: $([bool]$again), $([RunMode.Native]::Under())"
    }
  }
  $new = @(Get-Process | Where-Object Id -notin $there)
  $script:seen = "$($opened.CommandLine); new processes: $(($new.Name | Sort-Object -Unique) -join ', ')"
  $new | Where-Object Name -in 'msedge', 'chrome', 'firefox', 'OpenWith' | Stop-Process -Force -ErrorAction SilentlyContinue
  $opened -and $link -like '*/blob/main/PRIVACIDADE.md*'
}
# Types a letter, Delete and Backspace in the box, goes back to the license of the voices and on again. The page then writes
# its text anew.
function Test-Walk([switch]$Plant) {
  $area = (Get-Element box).Current.BoundingRectangle
  Send-Mouse ($area.X + 30) ($area.Y + 15)
  foreach ($key in 0x58, 0x2E, 0x08) { Send-Keys $key }
  Send-Keys 0x12, $(if ($language -eq 'pt') { 0x56 } else { 0x42 })
  Check '5, back' { Wait-Until 10 { Test-Order 0, 1, 0 } }
  Send-Keys 0x0D
  $null = Wait-Until 120 { @(Read-Said box).Count -gt 1 }
  Check '5, on again' { Test-Order 0, 1, 0, 1 }
  Check '5, the text after the keys' { Test-Text } -Plant:$Plant
}
function Test-Place([string]$Before) {
  foreach ($l in 'pt', 'en') {
    Use-Setup head $l {
      Test-Walk
      Send-Keys 0x0D
      Check '5, the order' { Wait-Until 10 { Test-Order 0, 1, 0, 1, 2 } }
      Check '5, the registry' { Test-Kept $Before }
    }
  }
}

# The PC and each file of the installed app, to compare.
function Read-App { $state = Read-State $app; Add-Hashes $state 'file|' $app; $state }
function Test-Same { $script:changed = @(Compare-State $kept (Read-App) '' | ForEach-Object { $_.Split('[')[0] }); -not $changed }
function Test-Planted { [bool](Select-String -LiteralPath "$work\$name.log" -Pattern 'planted failure' -SimpleMatch -Quiet) }
# $name in silence, with the arguments of the update task, as who runs this or as SYSTEM: its exit code.
function Get-Exit([switch]$AsSystem) {
  if ($AsSystem) { return Install-AsSystem "$work\$name.exe" "$work\$name.log" }
  $p = Start-Process -FilePath "$work\$name.exe" -ArgumentList ($Silent + "/LOG=`"$work\$name.log`"") -PassThru
  $null = $p.Handle
  if (-not $p.WaitForExit(600000)) { $null = Invoke-Tool taskkill.exe '/T', '/F', '/PID', $p.Id; throw "$name still ran after 10 min" }
  $p.ExitCode
}
# It exits with 0, puts the exe of the build there and takes out a file that only the version before had.
function Test-Goes([switch]$AsSystem) {
  $old, $exe = "$app\_internal\old.pyd", "$app\ritmelli.exe"
  if (Test-Path -LiteralPath $app) { $null = New-Item -ItemType File -Force $old; [IO.File]::AppendAllText($exe, ' ') }
  $code = Get-Exit -AsSystem:$AsSystem
  $new = (Test-Path -LiteralPath $exe) -and (Get-FileHash -LiteralPath $exe).Hash -eq (Get-FileHash -LiteralPath "$dist\ritmelli\ritmelli.exe").Hash
  $script:seen = "exit code $code, the exe of the build: $new, the old file there: $(Test-Path -LiteralPath $old)"
  $code -eq 0 -and $new -and -not (Test-Path -LiteralPath $old)
}
function Test-Stops {
  $code = Get-Exit
  $null = Test-Same
  $script:seen = "exit code $code, by the planted failure: $(Test-Planted), changed: $($changed -join ' ')"
  $code -eq 1 -and (Test-Planted) -and -not $changed
}
# With the window, the error shows in a box, whose OK ends the setup.
function Test-Box {
  Remove-Item -LiteralPath "$work\$name.log"
  $p = Start-Process -FilePath "$work\$name.exe" -ArgumentList '/LANG=en', "/LOG=`"$work\$name.log`"" -PassThru
  $null = $p.Handle
  $box = Wait-Until 60 { $b = [RunMode.Native]::FindWindow('#32770', 'Error'); if ($b -ne [IntPtr]::Zero) { $b } }
  if ($box) {
    Start-Sleep 1
    Save-Window ([Windows.Automation.AutomationElement]::FromHandle($box)) "$work\$name-box.png"
    $null = [RunMode.Native]::SendMessage($box, 0x10, [IntPtr]::Zero, [IntPtr]::Zero)
  }
  if (-not $p.WaitForExit(20000)) { $null = Invoke-Tool taskkill.exe '/T', '/F', '/PID', $p.Id }
  $null = Test-Same
  $script:seen = "the box: $([bool]$box), exit code $($p.ExitCode), by the planted failure: $(Test-Planted), changed: $($changed -join ' ')"
  $box -and $p.ExitCode -eq 1 -and (Test-Planted) -and -not $changed
}

$failed = $clicks = 0
$info, $null = Get-Build $Build
$app, $clean = "$env:ProgramFiles\Ritmelli", (Read-State "$env:ProgramFiles\Ritmelli")
$dist, $installer = (Resolve-Path $Build).Path, (Resolve-Path "$PSScriptRoot\..").Path
$work = (New-Item -ItemType Directory (Join-Path $env:TEMP "privacy-page-$PID")).FullName
$head = [Text.Encoding]::UTF8.GetString([IO.File]::ReadAllBytes("$installer\choices.iss"))
try {
  # each setup compiles from a copy, so the clone stays as it is
  $null = New-Item -ItemType Directory "$work\installer"
  Get-ChildItem -LiteralPath $installer -File | Copy-Item -Destination "$work\installer"
  Copy-Item "$installer\..\LICENSE" $work
  # of the app, the setups with a page hold only the icon, which they need to compile
  Copy-Item "$dist\ritmelli\_internal\icone\ritmelli.ico" (New-Item -ItemType Directory "$work\dist\ritmelli\_internal\icone")
  Copy-Item "$dist\voices.iss", "$dist\voices-license.txt", "$dist\TERCEIROS.txt" "$work\dist"
  foreach ($made in @('head')) {
    $text, $pairs, $whole = $head, @($setups[$made]), ($made -like '*guarded')
    if (-not $whole) { $pairs += 'CreateOutputMsgMemoPage(', "SaveStringToFile(ExpandConstant('{param:probe}.rtf'), AnsiString(Rtf + '}'), False);`r`n  CreateOutputMsgMemoPage(" }
    for ($i = 0; $i -lt $pairs.Count; $i += 2) {
      if ([regex]::Matches($text, [regex]::Escape($pairs[$i])).Count -ne 1) { throw "$made is not planted once: $($pairs[$i])" }
      $text = $text.Replace($pairs[$i], $pairs[$i + 1])
    }
    [IO.File]::WriteAllBytes("$work\installer\choices.iss", [Text.Encoding]::UTF8.GetBytes($text + $(if (-not $whole) { $probe })))
    & "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe" /Q "/DVersion=$($info.version)" /DTestBuild "/DApp=$(if ($whole) { $dist } else { "$work\dist" })\ritmelli" "/O$work" "/F$made" "$work\installer\ritmelli.iss"
    if ($LASTEXITCODE -ne 0) { throw "ISCC exited with $LASTEXITCODE on $made" }
  }
  uv run --project "$installer\.." python -c @'
import sys
sys.path.insert(0, sys.argv[1])
import choices_test as t
for l in t.CONTACT:
    lines = [p.replace('- ', '\u2022 ', 1) if p.startswith('- ') else p.removeprefix('# ') for p in t.in_the_policy(l)]
    open(sys.argv[2] + '/want-' + l + '.txt', 'w', encoding='utf-8').write('\n'.join(lines))
'@ $installer $work
  if ($LASTEXITCODE -ne 0) { throw "the text of the policy exited with $LASTEXITCODE" }

  Set-TestHook
  foreach ($l in 'pt', 'en') {
    Use-Setup head $l {
      Check 2 { Test-Text }
      Check 3 { Test-Titles }
      Check 4 { Test-Ascii }
      Check 11 { Test-Sizes 9 }
      Check '12, the links' { Test-Links }
      Show-Page
      Check '12, the click' { Test-Click }
    }
  }
  foreach ($l in 'pt', 'en', 'pt', 'en') { Use-Setup head $l { Show-Page; Check '12, the click, once more' { Test-Click } } }
} finally {
  if (Test-Path -LiteralPath $Is1) { try { $null = Invoke-Uninstall $app "$work\uninstall.log" } catch { "the uninstaller: $_" } }
  Remove-TestHook
  $name, $language, $kept = 'the PC', 'at the end', $clean
  Check '13, nothing left' { $null = Test-Same; $script:seen = "left: $($changed -join ' ')"; -not $changed -and -not (Test-Path $app) -and -not (Test-Path -LiteralPath $RitmelliKey) }
  if (Test-Path "$work\*.png") {
    Compress-Archive "$work\*.png" "$work\photos.zip"
    [Convert]::ToBase64String([IO.File]::ReadAllBytes("$work\photos.zip")) -split '(.{4000})' -ne '' | ForEach-Object { "PHOTOS:$_" }
  }
  Remove-Item -LiteralPath $work -Recurse -Force
}
"$failed failed"
exit [int][bool]$failed
