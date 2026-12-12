#Requires -RunAsAdministrator
param(
  [Parameter(Mandatory)][string]$SetupExe,
  [Parameter(Mandatory)][string]$OutDir
)
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)

Add-Type -AssemblyName System.Drawing
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes

Add-Type @"
using System;
using System.Collections.Generic;
using System.Drawing;
using System.Runtime.InteropServices;
using System.Text;

public static class WinGui {
    [StructLayout(LayoutKind.Sequential)]
    public struct RECT {
        public int Left;
        public int Top;
        public int Right;
        public int Bottom;
    }

    public delegate bool EnumWindowsProc(IntPtr hWnd, IntPtr lParam);

    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    public static extern IntPtr FindWindow(string lpClassName, string lpWindowName);

    [DllImport("user32.dll")]
    public static extern bool EnumWindows(EnumWindowsProc lpEnumFunc, IntPtr lParam);

    [DllImport("user32.dll")]
    public static extern bool SetForegroundWindow(IntPtr hWnd);

    [DllImport("user32.dll")]
    public static extern bool ShowWindow(IntPtr hWnd, int nCmdShow);

    [DllImport("user32.dll")]
    public static extern bool GetWindowRect(IntPtr hWnd, out RECT lpRect);

    [DllImport("user32.dll")]
    public static extern bool PrintWindow(IntPtr hWnd, IntPtr hdcBlt, uint nFlags);

    [DllImport("user32.dll")]
    public static extern bool EnumChildWindows(IntPtr hWndParent, EnumWindowsProc lpEnumFunc, IntPtr lParam);

    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    public static extern int GetWindowText(IntPtr hWnd, StringBuilder lpString, int nMaxCount);

    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    public static extern int GetClassName(IntPtr hWnd, StringBuilder lpClassName, int nMaxCount);

    [DllImport("user32.dll")]
    public static extern bool IsWindowVisible(IntPtr hWnd);

    [DllImport("user32.dll")]
    public static extern bool IsWindowEnabled(IntPtr hWnd);

    [DllImport("user32.dll")]
    public static extern IntPtr SendMessage(IntPtr hWnd, uint Msg, IntPtr wParam, IntPtr lParam);

    public const uint BM_CLICK = 0x00F5;

    public static IntPtr FindWizard() {
        IntPtr h = FindWindow("TWizardForm", null);
        if (h != IntPtr.Zero && IsWindowVisible(h)) return h;
        return IntPtr.Zero;
    }

    public static List<string> DumpTopWindows() {
        var list = new List<string>();
        EnumWindows((h, l) => {
            if (!IsWindowVisible(h)) return true;
            var cls = new StringBuilder(256);
            GetClassName(h, cls, cls.Capacity);
            var txt = new StringBuilder(512);
            GetWindowText(h, txt, txt.Capacity);
            list.Add(String.Format("top hwnd={0} class={1} title={2}", h.ToInt64(), cls, txt));
            return true;
        }, IntPtr.Zero);
        return list;
    }

    public static string CaptureWindow(IntPtr hWnd, string printPath, string screenPath) {
        ShowWindow(hWnd, 9);
        SetForegroundWindow(hWnd);
        System.Threading.Thread.Sleep(500);
        RECT rc;
        GetWindowRect(hWnd, out rc);
        int w = rc.Right - rc.Left;
        int h = rc.Bottom - rc.Top;
        int uniquePrint = 0;
        using (var bmp = new Bitmap(w, h)) {
            using (var g = Graphics.FromImage(bmp)) {
                IntPtr hdc = g.GetHdc();
                PrintWindow(hWnd, hdc, 2);
                g.ReleaseHdc(hdc);
            }
            bmp.Save(printPath, System.Drawing.Imaging.ImageFormat.Png);
            var colors = new HashSet<int>();
            for (int y = 0; y < h; y += 8)
                for (int x = 0; x < w; x += 8)
                    colors.Add(bmp.GetPixel(x, y).ToArgb());
            uniquePrint = colors.Count;
        }
        int uniqueScreen = 0;
        using (var bmp2 = new Bitmap(w, h)) {
            using (var g = Graphics.FromImage(bmp2)) {
                g.CopyFromScreen(rc.Left, rc.Top, 0, 0, new Size(w, h));
            }
            bmp2.Save(screenPath, System.Drawing.Imaging.ImageFormat.Png);
            var colors = new HashSet<int>();
            for (int y = 0; y < h; y += 8)
                for (int x = 0; x < w; x += 8)
                    colors.Add(bmp2.GetPixel(x, y).ToArgb());
            uniqueScreen = colors.Count;
        }
        return String.Format("{0}x{1} uniquePrint={2} uniqueScreen={3}", w, h, uniquePrint, uniqueScreen);
    }

    public static List<string> DumpChildren(IntPtr parent) {
        var list = new List<string>();
        EnumChildWindows(parent, (h, l) => {
            if (!IsWindowVisible(h)) return true;
            var cls = new StringBuilder(256);
            GetClassName(h, cls, cls.Capacity);
            var txt = new StringBuilder(4096);
            GetWindowText(h, txt, txt.Capacity);
            bool en = IsWindowEnabled(h);
            string s = txt.ToString().Replace("\r", "\\r").Replace("\n", "\\n");
            list.Add(String.Format("hwnd={0} class={1} enabled={2} text={3}", h.ToInt64(), cls, en, s));
            return true;
        }, IntPtr.Zero);
        return list;
    }

    public static IntPtr FindVisibleChildByText(IntPtr parent, string classContains, string textContains) {
        IntPtr found = IntPtr.Zero;
        EnumChildWindows(parent, (h, l) => {
            if (!IsWindowVisible(h)) return true;
            var cls = new StringBuilder(256);
            GetClassName(h, cls, cls.Capacity);
            var txt = new StringBuilder(4096);
            GetWindowText(h, txt, txt.Capacity);
            string c = cls.ToString();
            string t = txt.ToString().Replace("&", "");
            if (c.IndexOf(classContains, StringComparison.OrdinalIgnoreCase) >= 0 &&
                t.IndexOf(textContains, StringComparison.OrdinalIgnoreCase) >= 0) {
                found = h;
                return false;
            }
            return true;
        }, IntPtr.Zero);
        return found;
    }
}
"@ -ReferencedAssemblies System.Drawing

function Wait-Until([int]$Seconds, [string]$Desc, [scriptblock]$Cond) {
  $deadline = (Get-Date).AddSeconds($Seconds)
  while ((Get-Date) -lt $deadline) {
    $res = & $Cond
    if ($res) { return $res }
    Start-Sleep -Milliseconds 250
  }
  "Visible top windows at timeout:"
  [WinGui]::DumpTopWindows() | ForEach-Object { $_ }
  throw "Timed out after $Seconds s waiting for: $Desc"
}

function Get-UIText([IntPtr]$hwnd) {
  $lines = [WinGui]::DumpChildren($hwnd)
  $el = [System.Windows.Automation.AutomationElement]::FromHandle($hwnd)
  $all = $el.FindAll([System.Windows.Automation.TreeScope]::Descendants, [System.Windows.Automation.Condition]::TrueCondition)
  $uia = @()
  foreach ($item in $all) {
    try {
      $c = $item.Current
      if (-not $c.IsOffscreen) {
        $n = ($c.Name -replace "`r", "\r" -replace "`n", "\n")
        $uia += "UIA type=$($c.ControlType.ProgrammaticName) cls=$($c.ClassName) en=$($c.IsEnabled) name=$n"
      }
    } catch {}
  }
  return @("=== Win32 Visible Children ===") + $lines + @("", "=== UIA Visible Descendants ===") + $uia
}

function Dump-UI([IntPtr]$hwnd, [string]$tag) {
  $combined = Get-UIText $hwnd
  $utf8NoBom = [Text.UTF8Encoding]::new($false)
  [IO.File]::WriteAllLines((Join-Path $OutDir "$tag-ui.txt"), $combined, $utf8NoBom)
  "--- $tag ---"
  $combined | ForEach-Object { $_ }
  return $combined -join "`n"
}

function Wait-PageText([IntPtr]$hwnd, [int]$Seconds, [string]$Needle) {
  $null = Wait-Until $Seconds "page containing '$Needle'" {
    $txt = ([WinGui]::DumpChildren($hwnd)) -join "`n"
    if ($txt -like "*$Needle*") { return $true }
    return $false
  }
}

function Click-Button([IntPtr]$hwnd, [string]$label) {
  $btn = Wait-Until 30 "enabled button '$label'" {
    $b = [WinGui]::FindVisibleChildByText($hwnd, 'Button', $label)
    if ($b -ne [IntPtr]::Zero -and [WinGui]::IsWindowEnabled($b)) { return $b }
    return $null
  }
  "Clicking button '$label' (hwnd=$($btn.ToInt64()))"
  [WinGui]::SetForegroundWindow($hwnd) | Out-Null
  Start-Sleep -Milliseconds 150
  $el = [System.Windows.Automation.AutomationElement]::FromHandle($btn)
  $pat = $null
  if ($el.TryGetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern, [ref]$pat)) {
    $pat.Invoke()
  } else {
    [WinGui]::SendMessage($btn, [WinGui]::BM_CLICK, [IntPtr]::Zero, [IntPtr]::Zero) | Out-Null
  }
}

$cc = [char]0x00E7  # c-cedilla
$aa = [char]0x00E1  # a-acute
$at = [char]0x00E3  # a-tilde
$ii = [char]0x00ED  # i-acute
$avancar = "Avan${cc}ar"
$licenca = "Licen${cc}a"

New-Item -ItemType Directory -Force $OutDir | Out-Null

# Set test hook required by /DTestBuild setup
$hookKey = 'HKLM:\SOFTWARE\Ritmelli\Atualizador'
New-Item -Path $hookKey -Force | Out-Null
New-ItemProperty -LiteralPath $hookKey -Name Manifesto -Value 'http://127.0.0.1:8765/v0.900.1/manifest.json' -Force | Out-Null

$logFile = Join-Path $OutDir 'setup-gui.log'
$proc = $null
try {
  "Launching $SetupExe /LANG=pt /LOG=`"$logFile`""
  $proc = Start-Process -FilePath $SetupExe -ArgumentList '/LANG=pt', "/LOG=`"$logFile`"" -PassThru
  $null = $proc.Handle

  $hwnd = Wait-Until 60 'TWizardForm window' {
    $h = [WinGui]::FindWizard()
    if ($h -ne [IntPtr]::Zero) { return $h }
    return $null
  }
  "Found TWizardForm hwnd=$($hwnd.ToInt64())"

  # Page 1: InfoBefore (Licenca)
  Wait-PageText $hwnd 30 $licenca
  Start-Sleep -Milliseconds 400
  $null = Dump-UI $hwnd 'page1-infobefore'
  Click-Button $hwnd $avancar

  # Page 2: License (Licenca das vozes) - select "Eu aceito o contrato"
  Wait-PageText $hwnd 30 "${licenca} das vozes"
  Start-Sleep -Milliseconds 400
  $null = Dump-UI $hwnd 'page2-license'
  $radio = Wait-Until 30 "radio 'Eu aceito'" {
    $r = [WinGui]::FindVisibleChildByText($hwnd, 'Radio', 'Eu aceito')
    if ($r -ne [IntPtr]::Zero) { return $r }
    return $null
  }
  "Selecting radio 'Eu aceito' (hwnd=$($radio.ToInt64()))"
  $rEl = [System.Windows.Automation.AutomationElement]::FromHandle($radio)
  $selPat = $null
  if ($rEl.TryGetCurrentPattern([System.Windows.Automation.SelectionItemPattern]::Pattern, [ref]$selPat)) {
    $selPat.Select()
  } else {
    [WinGui]::SendMessage($radio, [WinGui]::BM_CLICK, [IntPtr]::Zero, [IntPtr]::Zero) | Out-Null
  }
  Start-Sleep -Milliseconds 300
  Click-Button $hwnd $avancar

  # Page 3: Select Additional Tasks (Selecionar tarefas adicionais)
  Wait-PageText $hwnd 30 'Selecionar tarefas adicionais'
  Start-Sleep -Milliseconds 400
  $null = Dump-UI $hwnd 'page3-tasks'
  Click-Button $hwnd $avancar

  # Page 4: Ready to Install (Pronto para instalar) - SCREENSHOT 1
  Wait-PageText $hwnd 30 'Pronto para instalar'
  $null = Wait-Until 30 "Instalar button on Ready page" {
    $b = [WinGui]::FindVisibleChildByText($hwnd, 'Button', 'Instalar')
    if ($b -ne [IntPtr]::Zero -and [WinGui]::IsWindowEnabled($b)) { return $b }
    return $null
  }
  Start-Sleep -Milliseconds 800
  $readyDump = Dump-UI $hwnd 'ready'
  $readyInfo = [WinGui]::CaptureWindow($hwnd, (Join-Path $OutDir 'ready.png'), (Join-Path $OutDir 'ready-screen.png'))
  "Captured ready.png: $readyInfo"

  $wantReady1 = "O instalador est${aa} pronto para come${cc}ar a instalar o Ritmelli no seu computador."
  $wantReady2 = "Durante a instala${cc}${at}o, o som do computador pode ser interrompido por alguns segundos."
  if ($readyDump -notmatch [regex]::Escape('Pronto para instalar')) { throw "Ready page missing 'Pronto para instalar'" }
  if ($readyDump -notmatch [regex]::Escape($wantReady1)) { throw "Ready page missing corrected ReadyLabel1" }
  if ($readyDump -notmatch [regex]::Escape($wantReady2)) { throw "Ready page missing Ritmelli ReadyLabel2a" }
  if ($readyDump -cmatch '(?i)\bpra\b') { throw "Ready page contains informal 'pra'" }

  # Click Instalar -> downloads voices + installs
  Click-Button $hwnd 'Instalar'
  "Waiting for installation and voice download to reach Finished page..."

  # Page 5: Finished (Concluindo o assistente de instalacao do Ritmelli) - SCREENSHOT 2
  $null = Wait-Until 360 "Concluir button on Finished page" {
    if ($proc.HasExited) { throw "Setup exited prematurely with code $($proc.ExitCode)" }
    $b = [WinGui]::FindVisibleChildByText($hwnd, 'Button', 'Concluir')
    if ($b -ne [IntPtr]::Zero -and [WinGui]::IsWindowEnabled($b)) { return $b }
    return $null
  }
  Start-Sleep -Milliseconds 800
  $finishedDump = Dump-UI $hwnd 'finished'
  $finishedInfo = [WinGui]::CaptureWindow($hwnd, (Join-Path $OutDir 'finished.png'), (Join-Path $OutDir 'finished-screen.png'))
  "Captured finished.png: $finishedInfo"

  $wantFinHead = "Concluindo o assistente de instala${cc}${at}o do Ritmelli"
  $wantFinBody = "O Ritmelli foi instalado e est${aa} dispon${ii}vel no menu Iniciar."
  $wantClickFin = "Clique em Concluir para sair do instalador."
  if ($finishedDump -notmatch [regex]::Escape($wantFinHead)) { throw "Finished page missing corrected FinishedHeadingLabel" }
  if ($finishedDump -notmatch [regex]::Escape($wantFinBody)) { throw "Finished page missing Ritmelli FinishedLabel" }
  if ($finishedDump -notmatch [regex]::Escape($wantClickFin)) { throw "Finished page missing corrected ClickFinish" }
  if ($finishedDump -cmatch '(?i)\bpra\b') { throw "Finished page contains informal 'pra'" }

  # Uncheck "Abrir o Ritmelli" before clicking Concluir so ritmelli.exe does not launch
  $unchecked = $false
  $el = [System.Windows.Automation.AutomationElement]::FromHandle($hwnd)
  $all = $el.FindAll([System.Windows.Automation.TreeScope]::Descendants, [System.Windows.Automation.Condition]::TrueCondition)
  foreach ($item in $all) {
    try {
      if ($item.Current.Name -like '*Abrir o Ritmelli*') {
        $tPat = $null
        if ($item.TryGetCurrentPattern([System.Windows.Automation.TogglePattern]::Pattern, [ref]$tPat)) {
          if ($tPat.Current.ToggleState -eq [System.Windows.Automation.ToggleState]::On) {
            $tPat.Toggle()
            $unchecked = $true
            "Unchecked 'Abrir o Ritmelli' via TogglePattern"
          } else {
            $unchecked = $true
          }
        }
      }
    } catch {}
  }
  if (-not $unchecked) {
    $chkList = [WinGui]::FindVisibleChildByText($hwnd, 'CheckListBox', '')
    if ($chkList -ne [IntPtr]::Zero) {
      $cEl = [System.Windows.Automation.AutomationElement]::FromHandle($chkList)
      try {
        $cEl.SetFocus()
        Start-Sleep -Milliseconds 150
        [System.Windows.Forms.SendKeys]::SendWait(' ')
        Start-Sleep -Milliseconds 200
        "Sent Space to CheckListBox to uncheck postinstall run"
      } catch {}
    }
  }

  Click-Button $hwnd 'Concluir'
  if (-not $proc.WaitForExit(30000)) {
    throw "Setup did not exit within 30 s after clicking Concluir"
  }
  "Setup exited cleanly with code $($proc.ExitCode)"
  if ($proc.ExitCode -ne 0) {
    throw "Setup exited with code $($proc.ExitCode), expected 0"
  }
  Get-Process -Name ritmelli -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
  "GUI PROOF PASSED"
} finally {
  if ($proc -and -not $proc.HasExited) {
    Stop-Process -Id $proc.Id -Force -ErrorAction SilentlyContinue
  }
  Get-Process -Name ritmelli -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
  Remove-Item -LiteralPath 'HKLM:\SOFTWARE\Ritmelli' -Recurse -Force -ErrorAction SilentlyContinue
}
