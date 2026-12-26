# Item 2: 0.900.1 is installed, one file of vozes is damaged and github.com is cut in the hosts file. The task Ritmelli
# Atualiza starts the setup of 0.900.2, which exits with 1, and the app opens.
#Requires -RunAsAdministrator
param([Parameter(Mandatory)][string]$From, [Parameter(Mandatory)][string]$Work)
. "$PSScriptRoot\two_versions.ps1"
function Get-Addresses { try { @([Net.Dns]::GetHostAddresses('github.com') | ForEach-Object { "$_" }) } catch { @("none: $($_.Exception.InnerException.Message)") } }
$hosts = "$env:SystemRoot\System32\drivers\etc\hosts"
$cut = $false
try {
  Install-First
  $voice = Get-ChildItem -LiteralPath "$app\vozes" -Recurse -File | Sort-Object Length | Select-Object -Last 1
  $file = [IO.File]::Open($voice.FullName, 'Open', 'ReadWrite')
  try { $null = $file.Seek(1000, 'Begin'); $byte = $file.ReadByte(); $null = $file.Seek(1000, 'Begin'); $file.WriteByte($byte -bxor 255) } finally { $file.Close() }
  Say "damaged one byte of $($voice.Name), $($voice.Length) bytes"

  $original = [IO.File]::ReadAllBytes($hosts)
  $hash = (Get-FileHash -LiteralPath $hosts).Hash
  $line = '127.0.0.1 github.com'
  Say "hosts before: $($original.Length) bytes, SHA-256 $hash; github.com is $(Get-Addresses); the line that goes in, and comes out at the end: $line"
  $cut = $true
  [IO.File]::WriteAllBytes($hosts, $original + [Text.Encoding]::ASCII.GetBytes("`r`n$line`r`n"))
  $null = Invoke-Tool ipconfig.exe @('/flushdns')
  Check "github.com is cut: $(Get-Addresses)" ("$(Get-Addresses)" -eq '127.0.0.1')

  Resume-Server
  $began = Get-Date
  $code = Invoke-Round 600
  $s = Get-RunState
  Check 'the task started the setup of 0.900.2' ($code -eq 0 -and $s.estado -eq 'instalando' -and $s.versao -eq '0.900.2' -and $s.log -eq 'instalador-0.900.2.log')
  if (-not (Wait-Until 600 { -not (Get-Process -Id $s.pid -ErrorAction SilentlyContinue) })) { throw 'the setup still runs after 10 min' }
  $ended = Wait-Until 20 { Get-SetupExit $s.pid $began }
  Check "the setup, pid $($s.pid), of the user $($ended.User), exited with $($ended.Code)" ($ended -and $ended.Code -eq 1)
  $text = @(Get-Content -LiteralPath "$app\atualizacao\$($s.log)" -Encoding UTF8)
  $text | Where-Object { $_ -match 'voices: |protected folder: |mic filter|Installation process' } | ForEach-Object { Write-Host "  setup log: $_" }
  $lost = '^.*?   voices: not downloaded: '
  Check "its log says that the voices did not download, and ritmelli.exe is still $(Get-Product)" ([bool]($text -match $lost) -and (Get-Product) -eq '0.900.1')

  # the error, each word of it with a digit or a sign, and each three words in a row
  $reason = ($text -match $lost)[0] -replace $lost
  $parts = $reason -split '\s+'
  $words = @($reason, 'github', 'voices-', 'vozes', 'instalador') + @($parts | ForEach-Object { $_.Trim('.,:;()"''') } | Where-Object { $_.Length -ge 4 -and $_ -match '[\d./\\:_-]' })
  for ($i = 0; $i + 2 -lt $parts.Count; $i++) { $words += $parts[$i..($i + 2)] -join ' ' }
  Set-Draft 'two'
  $null = Invoke-Opening 'the first opening'
  $told = Get-Reasons 'setup.*'
  Show $told
  Check "one $($told[0].code), with no number" ($told.Count -eq 1 -and $told[0].code -eq 'setup.voices_not_downloaded' -and -not @($told[0].numbers.PSObject.Properties).Count)
  Check 'the mic setup of 0.900.1 went well and tells nothing' ((Get-Reasons 'mic_setup.*').Count -eq 0)
  Test-Private 'item 2' $words
  $null = Invoke-Opening 'the second opening'
  Check 'the second opening added none' ((Get-Reasons 'setup.*').Count -eq 1)
} catch { Show-Failure $_ } finally {
  if ($cut) {
    [IO.File]::WriteAllBytes($hosts, $original)
    $null = Invoke-Tool ipconfig.exe @('/flushdns')
    $back = (Get-FileHash -LiteralPath $hosts).Hash
    Check "hosts is back: $((Get-Item -LiteralPath $hosts).Length) bytes, SHA-256 $back; github.com is $(Get-Addresses)" ($back -eq $hash -and "$(Get-Addresses)" -notmatch '127\.0\.0\.1|none')
  }
  try { Stop-Server } catch { Say "the server: $_" }
  Remove-TestHook
}
Complete-Proof 'ITEM 2'
