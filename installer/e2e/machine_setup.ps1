# The machine part of the setup on a clean machine, as an administrator, with the hook. It
# refuses a PC where Ritmelli is. The setup makes both SYSTEM tasks as v0.7.0 made them,
# read back field by field, and puts the result of the mic setup in its log. Run again as
# SYSTEM by a temporary task, as the update task runs it, each line of [Run] exits as it did
# for the person who installed. Last, a setup built without the filter DLL exits with 9.
# Usage: machine_setup.ps1 -Build <the folder with build-info.json and the setup> -NoDll <the setup without micfx.dll>
#Requires -RunAsAdministrator
param([Parameter(Mandatory)][string]$Build, [Parameter(Mandatory)][string]$NoDll)
if ($env:GITHUB_EVENT_NAME -eq 'pull_request' -and $env:RUNNER_ENVIRONMENT -eq 'github-hosted' -and
    $env:GITHUB_HEAD_REF -eq 'setup-aftermath-proof' -and $env:GITHUB_BASE_REF -eq 'setup-aftermath') {
  if ((Get-Content -Raw -LiteralPath $env:GITHUB_EVENT_PATH | ConvertFrom-Json).pull_request.base.sha -ne 'ba355b594f4bfb067949c891225403b84cc0535e') { throw 'Unexpected product head' }
  & "$PSScriptRoot\..\..\proof\no_dll.ps1" -Build $Build -NoDll $NoDll
  exit $LASTEXITCODE
}
$ErrorActionPreference = 'Stop'
# Get-Build, Install, the test hook, $Silent and, from crossing_photo.ps1, Wait-Until and the names v0.7.0 left
. "$PSScriptRoot\test_build.ps1"
. "$PSScriptRoot\task_users.ps1"
$null, $setup = Get-Build $Build
$exe = "$env:ProgramFiles\Ritmelli\ritmelli.exe"
$logs = New-Item -ItemType Directory -Force (Join-Path $env:TEMP 'machine-setup')

# The update task runs the setup as SYSTEM. Here a temporary task does, and gives its exit code.
function Install-AsSystem([string]$File, [string]$Log) {
  $task = "RitmelliSetupAsSystem-$PID"
  $action = New-ScheduledTaskAction -Execute $File -Argument (($Silent + "/LOG=`"$Log`"") -join ' ')
  $principal = New-ScheduledTaskPrincipal -UserId 'S-1-5-18' -LogonType ServiceAccount -RunLevel Highest
  Register-ScheduledTask -TaskName $task -Action $action -Principal $principal | Out-Null
  try {
    Start-ScheduledTask -TaskName $task
    # 267011 before the task ran, 267009 while it runs
    $done = Wait-Until 600 { Get-ScheduledTaskInfo -TaskName $task | Where-Object { $_.LastTaskResult -notin 267009, 267011 } }
    if (-not $done) { throw "the setup as SYSTEM still runs after 10 min: $Log" }
    $done.LastTaskResult
  } finally {
    Unregister-ScheduledTask -TaskName $task -Confirm:$false
  }
}

# The exit code of each line of [Run] in a setup log, by its parameters.
function Get-Exits([string]$Log) {
  $exits = [ordered]@{}
  $parameters = $null
  foreach ($line in Get-Content -LiteralPath $Log) {
    if ($line -match 'Parameters: (.*)$') { $parameters = $Matches[1] -replace ' --saida "[^"]*"' }
    elseif ($line -match 'Process exit code: (\d+)' -and $parameters) { $exits[$parameters] = [int]$Matches[1]; $parameters = $null }
  }
  $exits
}

# Each field of a task, as tasks.ps1 reads it: what users may do comes from the ACL Windows enforces.
function Test-Task([string]$Name, [string]$Arguments, [string]$Limit, [string]$Triggers) {
  $task = ([xml](& "$env:SystemRoot\System32\schtasks.exe" /query /tn $Name /xml | Out-String)).Task
  $service = New-Object -ComObject Schedule.Service
  $service.Connect()
  $found = [ordered]@{
    account = $task.Principals.Principal.UserId; level = $task.Principals.Principal.RunLevel
    sddl = $task.RegistrationInfo.SecurityDescriptor
    users = Users $service.GetFolder('\').GetTask($Name).GetSecurityDescriptor(4)
    triggers = @(foreach ($t in $task.Triggers.ChildNodes) { "$($t.LocalName) $($t.Delay)$($t.Repetition.Interval)" }) -join ', '
    limit = $task.Settings.ExecutionTimeLimit; instances = $task.Settings.MultipleInstancesPolicy
    command = $task.Actions.Exec.Command; arguments = $task.Actions.Exec.Arguments
  }
  $want = [ordered]@{
    account = 'S-1-5-18'; level = 'HighestAvailable'; sddl = 'D:(A;;FA;;;SY)(A;;FA;;;BA)(A;;GRGX;;;AU)'
    users = 'read and run'; triggers = $Triggers; limit = $Limit; instances = 'IgnoreNew'
    command = $exe; arguments = $Arguments
  }
  foreach ($field in $want.Keys) {
    if ("$($found[$field])" -ne $want[$field]) { throw "$Name`: $field is '$($found[$field])', not '$($want[$field])'" }
  }
  "$Name`: " + (($want.Keys | ForEach-Object { "$_ $($found[$_])" }) -join '; ')
}

Set-TestHook
try {
  $user = Join-Path $logs 'user.log'
  Install $setup 0 $user
  $lines = @(Select-String -LiteralPath $user -Pattern ' (aparelhos|mic filter): ' | ForEach-Object Line)
  if (-not ($lines -match ' mic filter: ok$') -or -not ($lines -match ' aparelhos: ')) { $lines; throw "the setup log has no 'mic filter: ok' or no 'aparelhos:' line" }
  $lines
  Test-Task $Tasks[0] '--atualizador' 'PT2H' 'LogonTrigger PT2M, TimeTrigger PT4H'
  Test-Task $Tasks[1] '--microfone instala-todos' 'PT5M' ''
  'for the user, the setup logged the mic setup and made both tasks as v0.7.0 did'

  $system = Join-Path $logs 'system.log'
  $code = Install-AsSystem $setup $system
  if ($code -ne 0) { Get-Content -LiteralPath $system -Tail 30; throw "as SYSTEM, the setup exited with $code" }
  $before, $after = (Get-Exits $user), (Get-Exits $system)
  if ((@($after.Keys) -join '|') -ne (@($before.Keys) -join '|')) {
    throw "as SYSTEM, [Run] ran '$(@($after.Keys) -join "', '")', not '$(@($before.Keys) -join "', '")'"
  }
  foreach ($k in $after.Keys) {
    "  $k -> $($after[$k]) as SYSTEM, $($before[$k]) for the user"
    if ($after[$k] -ne 0 -and $before[$k] -eq 0) { throw "as SYSTEM, $k exited with $($after[$k])" }
  }
  'as SYSTEM, each line of [Run] exited as it did for the user'

  $broken = Join-Path $logs 'no-filter-dll.log'
  Install $NoDll 9 $broken
  $why = Select-String -LiteralPath $broken -Pattern 'mic filter: failed: FileNotFoundError' | Select-Object -First 1
  if (-not $why) { Get-Content -LiteralPath $broken -Tail 30; throw 'without the filter DLL, the setup exited with 9 for another reason' }
  "without the filter DLL, the setup exited with 9: $($why.Line)"
} finally {
  Remove-TestHook
}
