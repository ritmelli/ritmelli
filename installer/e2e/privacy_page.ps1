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
'@
# run_mode.ps1 runs when it is dot-sourced, so only its photo by PrintWindow comes from it
$ast = [Management.Automation.Language.Parser]::ParseFile("$PSScriptRoot\run_mode.ps1", [ref]$null, [ref]$null)
. ([scriptblock]::Create($ast.Find({ param($n) $n.Name -eq 'Save-Window' }, $true).Extent.Text))

# Goes at the end of choices.iss. It writes to the file of /probe= that the first page opened and, on the page of the
# policy, which is its box, and to the .page next to it the text of that box.
$probe = @'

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
  Box: TRichEditViewer;
begin
  if CurPageID = wpLicense then
    Say('window ' + IntToStr(WizardForm.Handle));
  if CurPageID < 100 then
    Exit;
  Box := TOutputMsgMemoWizardPage(PageFromID(CurPageID)).RichEditViewer;
  SaveStringToFile(ExpandConstant('{param:probe}.page'), Utf8Encode(Box.Text), False);
  Say('box ' + IntToStr(Box.Handle));
end;
'@

# $language and $said come from the loop at the end.
function Get-Handle([string]$Word) {
  $lines = @(Get-Content -LiteralPath $said -Encoding UTF8 -ErrorAction SilentlyContinue) -like "$Word *"
  if ($lines) { [IntPtr][int]$lines[-1].Split(' ')[1] }
}
function Read-Page([string]$File) { @(Get-Content -LiteralPath $File -Encoding UTF8 | ForEach-Object { ($_ -replace '\s+', ' ').Trim() } | Where-Object { $_ }) }
function Test-Text {
  $page, $policy = (Read-Page "$said.page"), (Read-Page "$work\want-$language.txt")
  $same = ($page -join "`n") -ceq ($policy -join "`n") -and "$page" -notmatch '@'
  Write-Host "$(if ($same) { 'PASS' } else { 'FAIL' }) the text, ${language}: $($page.Count) paragraphs, and the policy has $($policy.Count)"
  $same
}
function Send-Keys([byte[]]$Keys) {
  foreach ($k in $Keys) { [RunMode.Native]::keybd_event($k, 0, 0, [UIntPtr]::Zero) }
  foreach ($k in $Keys[($Keys.Count - 1)..0]) { [RunMode.Native]::keybd_event($k, 0, 2, [UIntPtr]::Zero) }
  Start-Sleep 1
}

$failed = 0
$info, $null = Get-Build $Build
$dist, $installer = (Resolve-Path $Build).Path, (Resolve-Path "$PSScriptRoot\..").Path
$work = (New-Item -ItemType Directory (Join-Path $env:TEMP "privacy-page-$PID")).FullName
try {
  # the setup compiles from a copy, so the clone stays as it is
  $null = New-Item -ItemType Directory "$work\installer"
  Get-ChildItem -LiteralPath $installer -File | Copy-Item -Destination "$work\installer"
  Copy-Item "$installer\..\LICENSE" $work
  # of the app, it holds only the icon, which it needs to compile
  Copy-Item "$dist\ritmelli\_internal\icone\ritmelli.ico" (New-Item -ItemType Directory "$work\dist\ritmelli\_internal\icone")
  Copy-Item "$dist\voices.iss", "$dist\voices-license.txt", "$dist\TERCEIROS.txt" "$work\dist"
  [IO.File]::AppendAllText("$work\installer\choices.iss", $probe)
  & "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe" /Q "/DVersion=$($info.version)" "/DApp=$work\dist\ritmelli" "/O$work" "/Fhead" "$work\installer\ritmelli.iss"
  if ($LASTEXITCODE -ne 0) { throw "ISCC exited with $LASTEXITCODE" }
  uv run --project "$installer\.." python -c @'
import sys
sys.path.insert(0, sys.argv[1])
import choices_test as t
for l in t.CONTACT:
    lines = [p.replace('- ', '\u2022 ', 1) if p.startswith('- ') else p.removeprefix('# ') for p in t.in_the_policy(l)]
    open(sys.argv[2] + '/want-' + l + '.txt', 'w', encoding='utf-8').write('\n'.join(lines))
'@ $installer $work
  if ($LASTEXITCODE -ne 0) { throw "the text of the policy exited with $LASTEXITCODE" }

  foreach ($language in 'pt', 'en') {
    $said = "$work\$language.txt"
    $p = Start-Process -FilePath "$work\head.exe" -ArgumentList "/LANG=$language", "/probe=`"$said`"" -PassThru
    try {
      if (-not (Wait-Until 60 { Get-Handle window })) { throw 'no license page in 60 s' }
      $window = [Windows.Automation.AutomationElement]::FromHandle((Get-Handle window))
      # a click on its title brings the setup to the front, Alt+C or Alt+A accepts the license of the voices, and Enter goes on
      $frame = $window.Current.BoundingRectangle
      $null = [RunMode.Native]::SetCursorPos([int]($frame.X + 200), [int]($frame.Y + 15))
      Start-Sleep -Milliseconds 300
      foreach ($flag in 2, 4) { [RunMode.Native]::mouse_event($flag, 0, 0, 0, [UIntPtr]::Zero) }
      Start-Sleep 1
      Send-Keys 0x12, $(if ($language -eq 'pt') { 0x43 } else { 0x41 })
      Send-Keys 0x0D
      if (-not (Wait-Until 120 { Get-Handle box })) { throw 'no page of the policy in 120 s' }
      if (-not (Test-Text)) { $failed++ }
      # a page with an @ can show the e-mail of the contact, so it gets no photo
      if ("$(Read-Page "$said.page")" -notmatch '@') { Save-Window $window "$work\$language.png" }
      $null = [RunMode.Native]::SendMessage((Get-Handle window), 0x10, [IntPtr]::Zero, [IntPtr]::Zero)
      if (-not $p.WaitForExit(20000)) { throw 'the setup did not close' }
    } finally {
      if (-not $p.HasExited) { $null = Invoke-Tool taskkill.exe '/T', '/F', '/PID', $p.Id }
    }
  }
} finally {
  if (Test-Path "$work\*.png") {
    Compress-Archive "$work\*.png" "$work\photos.zip"
    [Convert]::ToBase64String([IO.File]::ReadAllBytes("$work\photos.zip")) -split '(.{4000})' -ne '' | ForEach-Object { "PHOTOS:$_" }
  }
  Remove-Item -LiteralPath $work -Recurse -Force
}
"$failed failed"
exit [int][bool]$failed
