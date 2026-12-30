# Throwaway: runs the scenario of the PR as it is, with the msys2.ps1 of the base, and with each change by hand, each in
# its own Windows PowerShell process. The two files it needs sit at the end, and are checked by their blob ids.
$ErrorActionPreference = 'Stop'
$me = [IO.File]::ReadAllText($PSCommandPath)
function Blob($text) {
  $body = [Text.Encoding]::ASCII.GetBytes($text.Replace("`r`n", "`n"))
  [byte[]]$all = [Text.Encoding]::ASCII.GetBytes("blob $($body.Length)`0") + $body
  -join ([Security.Cryptography.SHA1]::Create().ComputeHash($all) | ForEach-Object { $_.ToString('x2') })
}
function Kept($name, $blob) {
  $text = [regex]::Match($me, "(?s)<#KEPT $name\r?\n(.*?)KEPT $name#>").Groups[1].Value
  if ((Blob $text) -ne $blob) { throw "$name is $(Blob $text), and not $blob" }
  $text
}
$scenario = Kept 'scenario' '9ff23d0d1de0310456b621dc3849f96133f1ac80'
$base = Kept 'base' '29e4c509fe1ea1e425cf9de3b487d7e0f8beb172'
$head = [IO.File]::ReadAllText((Resolve-Path "$PSScriptRoot\..\msys2.ps1").Path)
if ((Blob $head) -ne 'a826c6ef4a279d8307d669872860417e68976870') { throw "msys2.ps1 is $(Blob $head), and not the one of the head" }
"PowerShell $($PSVersionTable.PSVersion) $($PSVersionTable.PSEdition); the three files have the blob ids expected"

$top = Join-Path $env:RUNNER_TEMP "changes-$PID"
$script:rows = @()
function Run($name, $text) {
  $dir = Join-Path $top ($name -replace '\W+', '-')
  $null = New-Item -ItemType Directory "$dir\installer\e2e"
  [IO.File]::WriteAllText("$dir\installer\msys2.ps1", $text)
  [IO.File]::WriteAllText("$dir\installer\e2e\download.ps1", $scenario)
  $errors = $null
  $null = [Management.Automation.Language.Parser]::ParseFile("$dir\installer\msys2.ps1", [ref]$null, [ref]$errors)
  if ($errors) { throw "${name}: the changed file does not parse: $errors" }
  "=== $name"
  if ($text -ne $head) {
    Compare-Object ($head -split "`r?`n") ($text -split "`r?`n") | Where-Object { $name -ne 'base' } |
      ForEach-Object { "    $(if ($_.SideIndicator -eq '<=') { '-' } else { '+' }) $($_.InputObject.Trim())" }
  }
  $ErrorActionPreference = 'Continue'
  $out = @(& powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$dir\installer\e2e\download.ps1" 2>&1 | ForEach-Object { "$_" })
  $code = $LASTEXITCODE
  $ErrorActionPreference = 'Stop'
  $lines = @($out -match '^\[(ok|FAILED)\] ')
  $lines | ForEach-Object { "    $_" }
  if ($lines.Count -ne 9) { "    whole output:"; $out | ForEach-Object { "    | $_" } }
  $bad = @($lines -match '^\[FAILED\]' | ForEach-Object { ($_ -split ' ')[1] })
  $script:rows += "RESULT $name | exit $code | ok $(@($lines -match '^\[ok\]').Count) of $($lines.Count) | failed: $($bad -join ', ')"
}
function Change($name, $old, $new) {
  $times = ($head.Length - $head.Replace($old, '').Length) / $old.Length
  if ($times -ne 1) { throw "${name}: the text to change is there $times times" }
  $text = $head.Replace($old, $new)
  if ($text -ceq $head) { throw "${name}: nothing changed" }
  Run $name $text
}

Run 'unchanged' $head
if ($script:rows[0] -ne 'RESULT unchanged | exit 0 | ok 9 of 9 | failed: ') { throw "the unchanged run did not pass: $($script:rows[0])" }
Run 'base' $base
Change 'two tries' '$WAITS = 5, 15' '$WAITS = @(5)'
Change 'four tries' '$WAITS = 5, 15' '$WAITS = 5, 15, 15'
Change 'no wait' 'Start-Sleep $WAITS[$n]' ''
Change 'no 429' ' -or $status -eq 429' ''
Change 'a 4xx tried again' '$status -ge 500' '$status -ge 400'
Change 'no 5xx' '$status -ge 500 -or ' ''
Change 'only 503 of the 5xx' '$status -ge 500' '$status -eq 503'
Change 'no check of the size' 'if ($came -lt $all) { throw [Net.WebException]::new("Only $came of $all bytes came.") }' ''
Change 'no reset connection' ' -or $e.HResult -eq 0x80131620' ''
Change 'every IOException tried again' '$e.HResult -eq 0x80131620' '$e -is [IO.IOException]'
Change 'no failed connection' ' -or ($e -is [Net.WebException] -and $status -eq 0)' ''
Change 'no time limit' ' -TimeoutSec $ANSWER' ''
Change 'no sha256 check' 'if ($h -ne $p.Sha) { Remove-Item $arq; throw "$(Split-Path $arq -Leaf) veio com hash $h, e nao $($p.Sha)" }' ''
# not on the card: the scenario reads its least wait from the same list
Change 'extra - waits of zero' '$WAITS = 5, 15' '$WAITS = 0, 0'
Remove-Item $top -Recurse
$script:rows
'All the runs ended. The step fails on purpose here: the rest of this Build proves nothing.'
exit 1
<#KEPT scenario
# Baixa of installer\msys2.ps1 against a server of this script, which gives each case its own answers: how many times
# it asks, the file it gives and the error it ends with. The waits are shorter than the real ones, and as many. The
# files go to a new folder in the temp folder, which the finally removes.
# Usage, in the Windows PowerShell 5.1 of the build: download.ps1
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
. "$PSScriptRoot\..\msys2.ps1"
$WAITS = @($WAITS | ForEach-Object { $_ / 5 })
$ANSWER = 2

$server = {
  param($listener, $replies, $asked)
  $ErrorActionPreference = 'Stop'
  $ok = "HTTP/1.1 200 OK`r`nContent-Length: 14`r`nConnection: close`r`n`r`n"
  function Send($text) { $bytes = [Text.Encoding]::ASCII.GetBytes($text); $stream.Write($bytes, 0, $bytes.Length) }
  while ($true) {
    $client = $listener.AcceptTcpClient()
    try {
      $stream = $client.GetStream()
      $reader = [IO.StreamReader]::new($stream)
      $case = $reader.ReadLine().Split('/')[1]
      while ($reader.ReadLine()) { }
      $null = $asked.Add($case)
      switch ($replies[$case][@($asked -eq $case).Count - 1]) {
        'whole' { Send "${ok}the whole file" }
        'other' { Send "${ok}the other file" }
        'half' { Send "${ok}the who" }
        'reset' { Send "${ok}the who"; Start-Sleep 1; $client.Client.Close(0) }
        'late' { Start-Sleep 3; Send "${ok}the whole file" }
        default { Send "HTTP/1.1 $_ No`r`nContent-Length: 2`r`nConnection: close`r`n`r`nNo" }
      }
    } catch { } finally { $client.Close() }   # the client of a late answer is gone
  }
}

# $Asks: the requests the server must get. $Fails: a part of the error, when the download must fail.
function Assert-Download([string]$Case, [object[]]$Reply, [int]$Asks, [string]$Fails, [string]$To = $folder) {
  $replies[$Case] = $Reply
  $said, $file = '', $null
  $clock = [Diagnostics.Stopwatch]::StartNew()
  try { $file = Baixa @{ Url = "$url/$Case/$Case.bin"; Sha = $sha } $To } catch { $said = $_.Exception.Message }
  $seconds = $clock.Elapsed.TotalSeconds
  $got = @($asked -eq $Case).Count
  $least = ($WAITS | Select-Object -First ($Asks - 1) | Measure-Object -Sum).Sum
  $ends = if ($Fails) { $said -match $Fails } else { -not $said -and (Get-Content $file -Raw) -eq 'the whole file' }
  $ok = $ends -and $got -eq $Asks -and $seconds -ge $least - 0.1
  "[$(if ($ok) { 'ok' } else { 'FAILED' })] $Case ($Reply): $got requests of $Asks, in $([math]::Round($seconds, 1)) s. $said"
  if (-not $ok) { $script:failed += $Case }
}

$failed = @()
$sha = '820480309f460664c2771eedec77663260b7da322f7d11f8b2fff2691e778242'   # of 'the whole file'
$replies, $asked = [hashtable]::Synchronized(@{}), [Collections.ArrayList]::Synchronized([Collections.ArrayList]::new())
$folder = Join-Path ([IO.Path]::GetTempPath()) "ritmelli-download-$PID"
$null = New-Item -ItemType Directory $folder
$listener = [Net.Sockets.TcpListener]::new([Net.IPAddress]::Loopback, 0)
$shell = [powershell]::Create().AddScript($server).AddArgument($listener).AddArgument($replies).AddArgument($asked)
try {
  $listener.Start()
  $url = "http://127.0.0.1:$($listener.LocalEndpoint.Port)"
  $null = $shell.BeginInvoke()
  Assert-Download busy (503, 503, 'whole') 3
  Assert-Download down (503, 503, 503, 'whole') 3 '503'
  Assert-Download limited (429, 500, 'whole') 3
  Assert-Download missing (404, 'whole') 1 '404'
  Assert-Download cut ('half', 'whole') 2
  Assert-Download reset ('reset', 'whole') 2
  Assert-Download late ('late', 'whole') 2
  Assert-Download changed ('other', 'whole') 1 'veio com hash'
  Assert-Download disk ('whole', 'whole') 1 'nowhere' "$folder\nowhere"
} finally {
  $listener.Stop()
  $shell.Dispose()
  Remove-Item $folder -Recurse
}
if ($failed) { throw "failed: $($failed -join ', ')" }
KEPT scenario#>
<#KEPT base
# O MSYS2 dos compiladores (o ffmpeg\compila.ps1 e o bootloader\compila.ps1), numa pasta propria
# (%LOCALAPPDATA%\ritmelli-msys2): nada se instala no Windows e nada pede administrador. Para tirar, e so apagar a pasta.
# Uso, no comeco de outro script: . (Join-Path $PSScriptRoot '..\msys2.ps1'); PreparaMsys2 '<pacotes do pacman>'
# Deixa $raiz (a pasta onde o Baixa grava quando nao recebe outra), $bash e $ucrt64 (a bin\ do gcc que gera exe do Windows).

# versao fixa, conferindo o hash. Para trocar de versao: a URL e o hash (o publicado, ou Get-FileHash)
$MSYS2 = @{ Url = 'https://github.com/msys2/msys2-installer/releases/download/2026-09-27/msys2-base-x86_64-20260927.sfx.exe'
            Sha = 'AD336CCCFDA47758B5E15CDA993FBBA421115CB0B126697DAEF1EE4DFE37209F' }

$raiz = Join-Path $env:LOCALAPPDATA 'ritmelli-msys2'
$bash = Join-Path $raiz 'msys64\usr\bin\bash.exe'
$ucrt64 = Join-Path $raiz 'msys64\ucrt64\bin'

# baixa (se ainda nao esta aqui com o hash certo) e confere
function Baixa($p, $pasta = $raiz) {
  $arq = Join-Path $pasta (Split-Path $p.Url -Leaf)
  if (-not (Test-Path $arq) -or (Get-FileHash $arq -Algorithm SHA256).Hash -ne $p.Sha) {
    Write-Host "baixando $(Split-Path $arq -Leaf)..."
    Invoke-WebRequest $p.Url -OutFile $arq -UseBasicParsing
    $h = (Get-FileHash $arq -Algorithm SHA256).Hash
    if ($h -ne $p.Sha) { Remove-Item $arq; throw "$(Split-Path $arq -Leaf) veio com hash $h, e nao $($p.Sha)" }
  }
  return $arq
}

# o bash do MSYS2 no ambiente UCRT64, o do gcc que gera exe do Windows. Como no monta.ps1: dos programas de fora, vale
# so o codigo de saida
function Bash($nome, $cmd) {
  $antes = $ErrorActionPreference; $ErrorActionPreference = 'Continue'
  $env:MSYSTEM = 'UCRT64'; $env:CHERE_INVOKING = '1'
  try { & $bash -lc $cmd 2>&1 | ForEach-Object { "$_" } } finally { $ErrorActionPreference = $antes }
  if ($LASTEXITCODE -ne 0) { throw "$nome saiu com $LASTEXITCODE" }
}

# extrai o MSYS2 na primeira vez, atualiza e instala os pacotes que faltam
function PreparaMsys2($pacotes) {
  New-Item -ItemType Directory -Force $raiz | Out-Null
  if (-not (Test-Path $bash)) {
    $sfx = Baixa $MSYS2
    'extraindo o MSYS2...'
    & $sfx -y "-o$raiz" | Out-Null
    Bash 'msys2' 'true'   # a primeira vez cria as chaves do pacman
  }
  # a primeira atualizacao troca o proprio pacman e o runtime do MSYS2, e fecha o bash no meio, com erro: a segunda
  # volta termina o resto
  'atualizando o MSYS2...'
  try { Bash 'pacman' 'pacman -Syuu --noconfirm' } catch { 'o MSYS2 trocou o proprio nucleo e fechou; mais uma volta' }
  Bash 'pacman' 'pacman -Syuu --noconfirm'
  Bash 'pacman' "pacman -S --needed --noconfirm $pacotes"
}
KEPT base#>
