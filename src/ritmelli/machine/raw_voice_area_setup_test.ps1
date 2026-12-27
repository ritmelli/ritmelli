# What raw_voice_area_setup_test.py asks of Windows on a runner of GitHub Actions, one -Part at a time: the copy of the
# script, the PC before a case, the watch of a run, and what the photo cannot read from Python. Nothing here comes from
# raw_voice_area.ps1 nor from crossing_photo.ps1: they are what the test looks at.
param([string]$Part, [string]$Work, [string]$Out, [string]$Script, [string]$Without, [string]$Hook, [switch]$OldDll, [int]$Id)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
if ($env:GITHUB_ACTIONS -ne 'true' -or $env:RUNNER_ENVIRONMENT -ne 'github-hosted') { throw 'only on a runner of GitHub Actions' }
$App, $Values = "$env:ProgramFiles\Ritmelli", 'HKLM:\SOFTWARE\Ritmelli'
$Safe = "$env:ProgramFiles\RawVoiceArea"

function Get-Hash([string]$File) { (Get-FileHash -LiteralPath $File).Hash.ToLowerInvariant() }

switch ($Part) {
  # The body of Get-SilentDevices goes, and with -Without one step of the way back goes too: nothing else.
  'copy' {
    $text, $tokens, $errors = [IO.File]::ReadAllText($Script), $null, $null
    $ast = [Management.Automation.Language.Parser]::ParseInput($text, [ref]$tokens, [ref]$errors)
    if ($errors) { throw ($errors -join '; ') }
    $named = { param($name) @($ast.FindAll({ $args[0] -is [Management.Automation.Language.FunctionDefinitionAst] }, $true) | Where-Object Name -eq $name) }
    $found = @(& $named 'Get-SilentDevices')
    if ($found.Count -ne 1) { throw "the script has $($found.Count) functions Get-SilentDevices, not one" }
    $cuts = @([pscustomobject]@{ From = $found[0].Body.Extent.StartOffset; To = $found[0].Body.Extent.EndOffset; New = '{ }' })
    if ($Without) {
      $back = @(& $named 'Restore-Pc')
      if ($back.Count -ne 1) { throw "the script has $($back.Count) functions Restore-Pc, not one" }
      $steps = @($back[0].FindAll({ $args[0] -is [Management.Automation.Language.HashtableAst] }, $true) | ForEach-Object { $_.KeyValuePairs } | Where-Object { $_.Item1.Value -eq $Without })
      if ($steps.Count -ne 1) { throw "the way back has $($steps.Count) steps '$Without', not one" }
      $cuts += [pscustomobject]@{ From = $steps[0].Item1.Extent.StartOffset; To = $steps[0].Item2.Extent.EndOffset; New = '' }
    }
    foreach ($cut in $cuts | Sort-Object From -Descending) { $text = $text.Remove($cut.From, $cut.To - $cut.From).Insert($cut.From, $cut.New) }
    $null = [Management.Automation.Language.Parser]::ParseInput($text, [ref]$tokens, [ref]$errors)
    if ($errors) { throw "the copy: $($errors -join '; ')" }
    [IO.File]::WriteAllText($Out, $text, [Text.UTF8Encoding]::new($false))
    "copied, with $($cuts.Count) change"
  }
  # The audio service as filter_dll.ps1 starts it, the hook that was asked for, and with -OldDll the PC of an update that
  # kept its DLL: other bytes, and another digest of the sources.
  'prepare' {
    Set-Service audiosrv -StartupType Manual
    Start-Service audiosrv
    Remove-Item -LiteralPath "$Values\Atualizador" -Recurse -ErrorAction SilentlyContinue
    if ($Hook -ne 'none') {
      $null = New-Item -Path "$Values\Atualizador"
      $null = New-ItemProperty -LiteralPath "$Values\Atualizador" -Name Manifesto -Value $Hook -PropertyType String
    }
    $dll, $key = "$App\microfone\micfx.dll", "$Values\Microfone"
    if ($OldDll -and (Get-Hash $dll) -eq (Get-Hash "$App\_internal\microfone\micfx.dll")) {
      $was = Get-ItemProperty -LiteralPath $key
      if ($was._dll_sha256 -cne (Get-Hash $dll) -or $was._sources -cnotmatch '^[0-9a-f]{64}$') { throw "the digests of the setup are not of the form of the test: $($was._dll_sha256) $($was._sources)" }
      $tail = [IO.File]::Open($dll, 'Append')
      try { $tail.Write([Text.Encoding]::ASCII.GetBytes('an older one'), 0, 12) } finally { $tail.Dispose() }
      $older = -join ([Security.Cryptography.SHA256]::Create().ComputeHash([Text.Encoding]::ASCII.GetBytes('older sources')) | ForEach-Object { $_.ToString('x2') })
      Set-ItemProperty -LiteralPath $key -Name _sources -Value $older
      Set-ItemProperty -LiteralPath $key -Name _dll_sha256 -Value (Get-Hash $dll)
    }
    $now = Get-ItemProperty -LiteralPath $key
    "the PC: new files belong to $([Security.Principal.WindowsIdentity]::GetCurrent().Owner), audiosrv $((Get-Service audiosrv).Status), the hook '$Hook', micfx.dll $(Get-Hash $dll), _dll_sha256 $($now._dll_sha256), _sources $($now._sources), the one of the setup $(Get-Hash "$App\_internal\microfone\micfx.dll")"
  }
  # What happens on the PC while a run goes on, each with its time, and a file for each moment at which the test acts
  'watch' {
    $line = { param($text) [IO.File]::AppendAllText("$Work\timeline.txt", "$([DateTime]::UtcNow.ToString('HH:mm:ss.fff')) $text`r`n") }
    $mark = { param($name) if (-not (Test-Path -LiteralPath "$Work\$name")) { $null = New-Item -Path "$Work\$name" -ItemType File; & $line "MARK $name" } }
    $was, $backRan, $backEnded, $turn, $all, $noted = @{}, $false, $false, 0, @{}, $null
    $children = { $key = [Microsoft.Win32.Registry]::CurrentUser.OpenSubKey('SOFTWARE'); $key.GetSubKeyNames(); $key.Dispose() }
    $old = @(& $children)
    & $line 'the watch starts'
    while (-not (Test-Path -LiteralPath "$Work\stop-watch")) {
      $now, $inBack, $setups = @{}, $false, $false
      foreach ($p in @(Get-Process -Name 'ritmelli', 'Ritmelli-*' -ErrorAction SilentlyContinue)) {
        $path = try { "$($p.Path)" } catch { '' }
        $k = "process $($p.Name) $($p.Id)"
        $now[$k] = if ($path) { "runs, from $(Split-Path -Parent $path)" } elseif ($was[$k]) { $was[$k] } else { 'runs' }
        if ($p.Name -ne 'ritmelli') { $setups = $true }
        if ($path -like "$Safe\Ritmelli-*-setup.exe") { $inBack = $true }
        if ($p.Name -eq 'ritmelli' -and $backRan) { & $mark 'the-setup-ends' }
        if ($p.Name -eq 'ritmelli' -and $p.MainWindowTitle -eq 'Ritmelli') { & $mark 'the-app-is-open' }
      }
      if ($turn++ % 10 -eq 0) { foreach ($v in Get-Service) { $all["service $($v.Name)"] = "$($v.Status)" } }
      foreach ($k in $all.Keys) { $now[$k] = $all[$k] }
      foreach ($name in 'audiosrv', 'AudioEndpointBuilder') { $now["service $name"] = "$((Get-Service $name).Status)" }
      $now['the hook'] = "$([Microsoft.Win32.Registry]::GetValue('HKEY_LOCAL_MACHINE\SOFTWARE\Ritmelli\Atualizador', 'Manifesto', 'no Manifesto'))"
      $now['_sources'] = "$([Microsoft.Win32.Registry]::GetValue('HKEY_LOCAL_MACHINE\SOFTWARE\Ritmelli\Microfone', '_sources', 'absent'))"
      $run = [Microsoft.Win32.Registry]::CurrentUser.OpenSubKey('SOFTWARE\Microsoft\Windows\CurrentVersion\Run')
      $now['the key Run of the user'] = if ($run) { $run.Dispose(); 'there' } else { 'absent' }
      $now['new keys of the user'] = @(& $children | Where-Object { $old -notcontains $_ } | ForEach-Object { "$_ ($(@(Get-ChildItem -LiteralPath "HKCU:\SOFTWARE\$_" -Recurse -Name) -join ', '))" }) -join ' '
      $now['note.json'] = "$(Test-Path -LiteralPath "$Safe\note.json")"
      foreach ($k in @($now.Keys) + @($was.Keys) | Sort-Object -Unique) {
        if (-not $was.Count -and $k -like 'service *' -and $k -notlike '*audio*') { continue }
        if ($now[$k] -ne $was[$k]) { & $line "${k}: $(if ($now.ContainsKey($k)) { $now[$k] } else { 'gone' })" }
        if ($was.Count -and $k -like '*of the user' -and $now[$k] -ne $was[$k]) {
          & $line "  begun in the 2 min before: $(@(Get-CimInstance Win32_Process | Where-Object { $_.CreationDate -gt (Get-Date).AddMinutes(-2) } | ForEach-Object { "$($_.Name) $($_.CreationDate.ToString('HH:mm:ss'))" }) -join ', ')"
        }
      }
      if (-not $noted -and $now['note.json'] -eq 'True') { try { $noted = ([IO.File]::ReadAllText("$Safe\note.json") | ConvertFrom-Json).'tree|_sources' -replace '^String:' } catch { $noted = $null } }
      if ($backRan -and $noted -and $now['_sources'] -eq $noted -and $was['_sources'] -ne $noted) { & $mark 'the-dll-is-back' }
      $was = $now
      if ($inBack) { $backRan = $true; & $mark 'in-the-setup' }
      if ($backRan -and -not $setups) { $backEnded = $true }
      if ($backEnded -and $now['service audiosrv'] -ne 'Running') { & $mark 'in-the-dll' }
      Start-Sleep -Milliseconds 30
    }
    & $line 'the watch ends'
  }
  'kill' { Stop-Process -Id $Id -Force; "Stop-Process -Force on $Id" }
  # The part of the photo that comes from Windows and not from a file or the registry
  'photo' {
    $ours = '^(ritmelli\.exe|Ritmelli-.*|unins\d{3}\..*|_unins\.tmp|msedgewebview2\.exe)$'
    $running = { @(Get-CimInstance Win32_Process | Where-Object Name -match $ours | ForEach-Object Name) }
    $clock = [Diagnostics.Stopwatch]::StartNew()
    $first = @(& $running)
    $left = $first
    while ($left.Count -and $clock.Elapsed.TotalSeconds -lt 20) { Start-Sleep -Milliseconds 500; $left = @(& $running) }
    "running as the photo starts: $(if ($first) { $first -join ', ' } else { 'nothing of Ritmelli' })$(if ($first) { "; after $([math]::Round($clock.Elapsed.TotalSeconds, 1)) s: $(if ($left) { $left -join ', ' } else { 'nothing' })" })"
    $seen = [ordered]@{}
    foreach ($v in Get-CimInstance Win32_Service) {
      $seen["service|$($v.Name)|state"] = "$($v.State)"
      $seen["service|$($v.Name)|start"] = "$($v.StartMode)$(if ($v.DelayedAutoStart) { ', delayed' })"
    }
    $service = New-Object -ComObject Schedule.Service
    $service.Connect()
    $folders = New-Object Collections.Queue
    $folders.Enqueue($service.GetFolder('\'))
    while ($folders.Count) {
      $folder = $folders.Dequeue()
      foreach ($each in $folder.GetFolders(0)) { $folders.Enqueue($each) }
      foreach ($task in $folder.GetTasks(1)) {
        $seen["task|$($task.Path)"] = if ($task.Path -match 'ritmelli') { "enabled $($task.Enabled), rights $($task.GetSecurityDescriptor(7)), $($task.Xml)" } else { 'a task' }
      }
    }
    foreach ($path in @($App, "$App\atualizacao", "$App\vozes", "$App\microfone") + @(Get-ChildItem -LiteralPath "$App\microfone" -Recurse -Force -ErrorAction SilentlyContinue | ForEach-Object FullName)) {
      if (Test-Path -LiteralPath $path) { $seen["rights|$($path.Substring($env:ProgramFiles.Length + 1))"] = "$((Get-Acl -LiteralPath $path).Sddl)" }
    }
    $all, $parent = @(Get-CimInstance Win32_Process), @{}
    foreach ($p in $all) { $parent[[int]$p.ProcessId] = [int]$p.ParentProcessId }
    $mine, $up = @($PID), $PID
    while ($parent[$up] -and $mine -notcontains $parent[$up]) { $up = $parent[$up]; $mine += $up }
    foreach ($p in $all) {
      if ($mine -contains $p.ProcessId -or $p.Name -notmatch "$ours|^(powershell|pwsh|python\w*|uv)\.exe$") { continue }
      $k = "process|$($p.Name)|$($p.CommandLine)"
      $seen[$k] = "$(1 + [int]$seen[$k])"
    }
    [IO.File]::WriteAllText($Out, ($seen | ConvertTo-Json -Compress), [Text.UTF8Encoding]::new($false))
  }
  default { throw "no part $Part" }
}
