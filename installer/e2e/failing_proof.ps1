# What the installed app of this Build tells of an update task that keeps failing. It wants a machine without Ritmelli.
# Usage: failing_proof.ps1 -Build <the folder with build-info.json and the setup> -Case rounds|versions
# rounds: real rounds of the installed task, as SYSTEM, with nothing listening at the address of its manifest.
# versions: states written by hand. The app of another version is this one, with another number in its version.txt.
#Requires -RunAsAdministrator
param([Parameter(Mandatory)][string]$Build, [Parameter(Mandatory)][ValidateSet('rounds', 'versions')][string]$Case)
. "$PSScriptRoot\test_build.ps1"
$task, $script:wrong = 'Ritmelli Atualiza', 0

function Say([bool]$Ok, [string]$What) {
  if (-not $Ok) { $script:wrong++ }
  Write-Host ('{0:HH:mm:ss} {1} {2}' -f [DateTime]::UtcNow, $(if ($Ok) { 'ok   ' } else { 'WRONG' }), $What)
}

# A new data folder: the app that opens on it has no journal and no bookmark.
function New-Data([string]$Name) {
  $env:LOCALAPPDATA = (New-Item -ItemType Directory "$work\$Name\local").FullName
  $env:XDG_CACHE_HOME = (New-Item -ItemType Directory "$work\$Name\cache").FullName
  $script:logs, $script:seen = "$env:LOCALAPPDATA\Ritmelli\logs", 0
}

# A state written by hand, as a round of so many days ago would leave it.
function Set-Left([int]$DaysAgo, [string]$Estado, [string]$Offer, [hashtable]$Failed, [hashtable]$More = @{}) {
  $day = [DateTime]::Now.AddDays(-$DaysAgo)
  $nova = if ($Offer) { @{ versao = $Offer } }
  $left = @{ estado = $Estado; nova = $nova; falhas = $Failed; quando = $day.ToString('s') } + $More
  [IO.File]::WriteAllText($file, (ConvertTo-Json $left -Depth 9))
  [IO.File]::SetLastWriteTime($file, $day)
}

# A real round of the installed task.
function Invoke-Round {
  $null = Enable-ScheduledTask -TaskName $task
  $last = (Get-ScheduledTaskInfo -TaskName $task).LastRunTime
  Start-ScheduledTask -TaskName $task
  $done = Wait-Until 120 {
    Get-ScheduledTaskInfo -TaskName $task | Where-Object { $_.LastRunTime -ne $last -and $_.LastTaskResult -notin 267009, 267011 }
  }
  $null = Disable-ScheduledTask -TaskName $task
  $left = Get-Content -LiteralPath $file -Raw -Encoding UTF8 | ConvertFrom-Json
  $who = (Get-ScheduledTask -TaskName $task).Principal.UserId
  $system = $who -in 'SYSTEM', 'NT AUTHORITY\SYSTEM', 'S-1-5-18'
  Say ($system -and $done.LastTaskResult -eq 0 -and $left.erro -and $left.fault.where -eq 'check') "a round as ${who}: exit code $($done.LastTaskResult), $($left.erro), falhas $(ConvertTo-Json $left.falhas -Compress)"
}

# What the journal has more than at the last call, of the updater and of its reader, in its order.
function Read-Told {
  $left = (Get-Content -LiteralPath $file -Raw -Encoding UTF8 | ConvertFrom-Json).fault.fault | ConvertTo-Json -Depth 9 -Compress
  $all = @(Get-Content -LiteralPath "$logs\diagnostics.jsonl" -Encoding UTF8 | ForEach-Object { ConvertFrom-Json $_ })
  $told = foreach ($each in $all | Select-Object -Skip $script:seen) {
    if ($each.code -like 'updater.*') { "$($each.code) days $($each.numbers.days) setups_failed $($each.numbers.setups_failed)" }
    if ($each.kind -eq 'fault' -and ($each.process -eq 'updater' -or $each.where -like 'aftermath.*')) {
      $same = if (($each.fault | ConvertTo-Json -Depth 9 -Compress) -eq $left) { 'as the state has it' } else { 'CHANGED' }
      "fault $($each.process) $($each.where) $($each.fault.type) $same"
    }
  }
  $script:seen = $all.Count
  if ($told) { $told -join ', ' } else { 'nothing' }
}

# The reads of the state by the app, as Windows logged them, in seconds after its start.
function Get-Reads($App) {
  Get-WinEvent -FilterHashtable @{ LogName = 'Security'; Id = 4663; StartTime = $App.StartTime } -ErrorAction SilentlyContinue |
    Where-Object { $_.Properties[6].Value -like '*\estado.json' -and [long]$_.Properties[10].Value -eq $App.Id } |
    Sort-Object TimeCreated | ForEach-Object { [math]::Round(($_.TimeCreated - $App.StartTime).TotalSeconds, 1) }
}

# The app opens, reads the state as many times as there are texts in $Expected, each with what that read tells, and closes.
# Its two readers of the state open the file one right after the other, so each read is logged twice.
function Test-Opening([string]$What, [string[]]$Expected) {
  $script:proofApp = Start-Process -FilePath $exe -WorkingDirectory $where -PassThru
  $app = $script:proofApp
  $null = $app.Handle
  for ($n = 1; $n -le $Expected.Count; $n++) {
    $reads = @(Wait-Until 660 { $found = @(Get-Reads $app); if ($found.Count -ge 2 * $n) { $found } })
    Start-Sleep 3
    $told = Read-Told
    Say ($reads.Count -eq 2 * $n -and $told -eq $Expected[$n - 1]) "$What, read $n, $($reads[-1]) s after the app opened: $told"
  }
  $closed = Wait-Until 60 { try { $null = Send-Command 'http://127.0.0.1:8799' 'shutdown' -Timeout 10 } catch { }; $app.WaitForExit(5000) }
  if (-not $closed) { throw 'the app did not close' }
  $told, $kept = (Read-Told), (Get-Content -LiteralPath "$logs\aftermath.json" | Where-Object { $_ -like '{"updater":*' })
  $now = ($kept | ConvertFrom-Json).updater.seen -eq (Get-FileHash -LiteralPath $file).Hash
  Say ($closed -and $app.ExitCode -eq 0 -and $told -eq 'nothing' -and $now) "  it closed with exit code $($app.ExitCode) and told $told more; the bookmark is of this state: $now, $($kept -replace '"seen": "(.{7}).*?"', '"seen": "$1"')"
}

function Get-FileAudit {
  $csv = Join-Path $env:RUNNER_TEMP "$([guid]::NewGuid()).csv"
  try {
    $result = Invoke-Tool auditpol.exe '/backup', "/file:$csv"
    if ($result.Code) { throw "auditpol /backup exited with $($result.Code). $($result.Out)" }
    $rows = @(Import-Csv -LiteralPath $csv | Where-Object { $_.PSObject.Properties.Value -contains $category })
    if ($rows.Count -ne 1) { throw "Expected one File System audit policy row, found $($rows.Count)" }
    $value = @($rows[0].PSObject.Properties.Value)[-1]
    if ($value -notmatch '^[0-3]$') { throw 'Invalid File System audit setting in the backup' }
    [int]$value
  } finally {
    if (Test-Path -LiteralPath $csv) { Remove-Item -LiteralPath $csv -Force }
    if (Test-Path -LiteralPath $csv) { throw 'The temporary audit policy backup remains' }
  }
}

# Only this regression check substitutes auditpol. The report can omit the numeric setting.
function Test-FileAudit {
  function Invoke-Tool([string]$Exe, [string[]]$Argv) {
    $header = 'Machine Name,Policy Target,Subcategory,Subcategory GUID,Inclusion Setting,Exclusion Setting'
    $row = "RUNNER,System,File System,$category,Failure,"
    if ($Argv[0] -eq '/get') { return [pscustomobject]@{ Code = 0; Out = "$header`r`n$row" } }
    if ($Exe -ne 'auditpol.exe' -or $Argv[0] -ne '/backup' -or $Argv[1] -notlike '/file:*') { throw 'Unexpected audit command' }
    "$header,Setting Value", "$row,2" | Set-Content -LiteralPath $Argv[1].Substring(6) -Encoding Unicode
    [pscustomobject]@{ Code = 0; Out = '' }
  }
  if ((Get-FileAudit) -ne 2) { throw 'Lost the failure audit bit' }
}

function Set-FileAudit([string]$Success) {
  $result = Invoke-Tool auditpol.exe '/set', "/subcategory:$category", "/success:$Success"
  if ($result.Code) { throw $result.Out }
}

# One cleanup failure must not prevent the others from running.
function Restore([string]$What, [scriptblock]$Action) {
  try { & $Action } catch { Say $false "$What failed. $_" }
}

$info, $setup = Get-Build (Resolve-Path $Build).Path
$where = "$env:ProgramFiles\Ritmelli"
$exe, $file = "$where\ritmelli.exe", "$where\atualizacao\estado.json"
$folder, $versionFile = (Split-Path $file), "$where\_internal\version.txt"
if ((Test-Path -LiteralPath $Local) -or (Get-Listeners)) { throw 'use a fresh runner with port 8799 free' }
$before = Read-State $where
if ($before.Keys -match '^(task|link)\|') { throw 'a Ritmelli task or shortcut already exists' }
$category = '{0CCE921D-69AE-11D9-BED3-505054503030}'
Test-FileAudit
$policy = Get-FileAudit
$oldData, $oldCache = $env:LOCALAPPDATA, $env:XDG_CACHE_HOME
$script:proofApp, $originalVersion, $originalAudit = $null, $null, $null
$work = (New-Item -ItemType Directory (Join-Path $env:RUNNER_TEMP ([guid]::NewGuid().ToString()))).FullName
try {
  New-Data $Case
  Set-TestHook
  $null = New-ItemProperty -LiteralPath $HookKey -Name SoHttps -PropertyType DWord -Value 0
  Install $setup 0 "$work\setup.log"
  $null = Disable-ScheduledTask -TaskName $task
  $sha = (Get-FileHash -LiteralPath $exe).Hash
  Say ($sha -eq $info.artifacts.'ritmelli.exe'.sha256) "installed $($info.version) of the commit $($info.commit), ritmelli.exe with the sha256 $sha"
  $originalVersion = [IO.File]::ReadAllBytes($versionFile)
  $null = New-Item -ItemType Directory -Force $folder
  $acl = [IO.Directory]::GetAccessControl($folder, 'Audit')
  $originalAudit = $acl.GetSecurityDescriptorBinaryForm()
  $sacl = $acl.GetSecurityDescriptorSddlForm('Audit')
  if (-not ($policy -band 1)) { Set-FileAudit 'enable' }
  if ((Get-FileAudit) -ne ($policy -bor 1)) { throw 'auditing did not start' }
  $everyone = New-Object Security.Principal.SecurityIdentifier 'S-1-1-0'
  $acl.AddAuditRule((New-Object Security.AccessControl.FileSystemAuditRule $everyone, 'ReadData', 'ContainerInherit, ObjectInherit', 'None', 'Success'))
  [IO.Directory]::SetAccessControl($folder, $acl)
  if ($Case -eq 'rounds') {
    $offline = 'fault updater check URLError as the state has it, updater.failing days {0} setups_failed 2'
    Set-Left 4 'parado' '' @{ '0.899.9' = 4; '0.900.5' = 1; '0.900.7' = 1 }
    Invoke-Round
    [IO.File]::SetLastWriteTime($file, [DateTime]::Now.AddDays(-3))
    Test-Opening 'a round that failed 3 days ago' ($offline -f 0), 'nothing'
    Test-Opening 'the app opened again' 'nothing'
    Invoke-Round
    Test-Opening 'a round that failed now' ($offline -f 3)
  } else {
    $one, $both = @{ '0.900.9' = 1 }, @{ '0.900.9' = 1; '0.900.10' = 1 }
    $frames = @([ordered]@{ file = 'update/client.py'; function = '_download'; line = 1; ours = $true })
    $refused = [ordered]@{ type = 'Refused'; frames = $frames; causes = @(); numbers = @{} }
    $past = @{ erro = 'x'; fault = @{ kind = 'fault'; opens = $true; where = 'download'; fault = $refused } }
    Set-Left 9 'pronta' '0.900.10' $one
    Test-Opening 'the setup of 0.900.9 failed, and 0.900.10 is on offer' 'updater.failing days 0 setups_failed 1'
    Set-Left 8 'pronta' '0.900.10' $one
    Test-Opening 'a later round with the same count' 'nothing'
    Set-Left 5 'pronta' '0.900.10' $both
    Test-Opening 'the setup of 0.900.10 failed too' 'updater.failing days 0 setups_failed 2'
    [IO.File]::WriteAllText($versionFile, '0.900.9')
    Set-Left 4 'pronta' '0.900.10' $both
    Test-Opening 'the app is now 0.900.9' 'nothing'
    Set-Left 3 'parado' '' $both
    Test-Opening 'the offer of 0.900.10 is taken back' 'nothing'
    Set-Left 2 'pronta' '0.900.10' $both
    Test-Opening 'and given again' 'nothing'
    Set-Left 1 'parado' '0.900.9' $both $past
    Test-Opening 'a failed download of 0.900.9, which the app already has' 'nothing'
    [IO.File]::WriteAllBytes($versionFile, $originalVersion)
    New-Data 'control'
    Test-Opening "the same state, in the app of $($info.version) with no bookmark" 'fault updater download Refused as the state has it, updater.failing days 0 setups_failed 2'
  }
} finally {
  Restore 'close the proof app' {
    if ($proofApp -and -not $proofApp.HasExited) {
      $proofApp.Kill()
      if (-not $proofApp.WaitForExit(30000)) { throw 'the proof process is still running' }
    }
  }
  Restore 'stop the test task' {
    if (Get-ScheduledTask -TaskName $task -ErrorAction SilentlyContinue) {
      $null = Disable-ScheduledTask -TaskName $task
      if ((Get-ScheduledTask -TaskName $task).State -eq 'Running') {
        Stop-ScheduledTask -TaskName $task
        if (-not (Wait-Until 60 { (Get-ScheduledTask -TaskName $task).State -ne 'Running' })) { throw 'task still running' }
      }
    }
  }
  Restore 'restore the build version' {
    if ($null -ne $originalVersion -and $Case -eq 'versions') {
      [IO.File]::WriteAllBytes($versionFile, $originalVersion)
      if ([Convert]::ToBase64String([IO.File]::ReadAllBytes($versionFile)) -cne [Convert]::ToBase64String($originalVersion)) { throw 'version differs' }
    }
  }
  Restore 'restore folder auditing' {
    if ($null -ne $originalAudit) {
      $acl.SetSecurityDescriptorBinaryForm($originalAudit, 'Audit')
      [IO.Directory]::SetAccessControl($folder, $acl)
      $current = [IO.Directory]::GetAccessControl($folder, 'Audit')
      if ($current.GetSecurityDescriptorSddlForm('Audit') -cne $sacl) { throw 'folder audit rules differ' }
    }
  }
  Restore 'restore File System auditing' {
    if ($null -ne $originalAudit -and -not ($policy -band 1)) { Set-FileAudit 'disable' }
    if ((Get-FileAudit) -ne $policy) { throw 'audit policy differs' }
  }
  Restore 'uninstall the test build' {
    if (Test-Path -LiteralPath "$where\unins000.exe") { $null = Invoke-Uninstall $where "$work\uninstall.log" }
    if ((Get-Busy $where) -or (Test-Path -LiteralPath $where) -or (Test-Path -LiteralPath $Is1)) { throw 'the test installation remains' }
  }
  Restore 'remove the test hook' {
    Remove-TestHook
    if (Test-Path -LiteralPath $RitmelliKey) { throw 'the registry key remains' }
  }
  $env:LOCALAPPDATA, $env:XDG_CACHE_HOME = $oldData, $oldCache
  Restore 'remove temporary data' {
    $gone = Wait-Until 60 {
      Remove-Item -LiteralPath $work -Recurse -Force -ErrorAction SilentlyContinue
      -not (Test-Path -LiteralPath $work)
    }
    if (-not $gone -or $env:LOCALAPPDATA -cne $oldData -or $env:XDG_CACHE_HOME -cne $oldCache) { throw 'temporary data or settings remain' }
  }
  Restore 'compare the machine with its original state' {
    $diff = @(Compare-State $before (Read-State $where) '')
    if ($diff -or (Test-Path -LiteralPath $Local) -or (Get-Listeners)) { throw "unexpected changes. $diff" }
  }
}
Write-Host $(if ($wrong) { "${Case}: $wrong WRONG" } else { "${Case}: all as expected" })
exit [int][bool]$wrong
