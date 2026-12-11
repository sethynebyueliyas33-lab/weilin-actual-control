<#
  muse-pc-agent.ps1 — resident PC-control agent for the owner's Windows PC.

  Runs hidden in his interactive desktop session (logon scheduled task ->
  wscript.exe -> this script, window style 0, no console ever appears).
  Listens on 127.0.0.1 only; the VM reaches it through an SSH port
  forward, so no firewall hole is opened. Every request must carry the
  shared token from token.txt next to this script.

  Protocol: line-delimited JSON, UTF-8, one request per line:
    {"token":"...","cmd":"click","x":920,"y":965}
  Response, one line:
    {"ok":true,"result":"clicked 920,965","ms":12}
    {"ok":false,"error":"...","ms":3}
  shot result is an object: {"png_b64":"...","w":2560,"h":1600,"bytes":N}

  Warm by design: WinForms/Drawing/UIA assemblies and the Win32 type are
  loaded once at startup, so each action is in-process work only — no
  schtasks, no script delivery, no polling. DPI-aware from the first
  line: coordinates and screenshots are physical pixels (2560x1600).
#>
param(
  [int]$Port = 8765,
  [string]$TokenPath = "",
  [string]$LogPath = ""
)
if (-not $TokenPath) { $TokenPath = Join-Path $PSScriptRoot "token.txt" }
if (-not $LogPath) { $LogPath = Join-Path $PSScriptRoot "agent.log" }

$ErrorActionPreference = "Stop"
$script:Version = "1.0.0"
$script:Started = Get-Date

# ---- single instance -------------------------------------------------
$mutex = New-Object System.Threading.Mutex($false, "MusePcAgentSingleton")
if (-not $mutex.WaitOne(0)) { exit 0 }

function Write-Log($msg) {
  try {
    $line = "{0} {1}`r`n" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $msg
    [IO.File]::AppendAllText($LogPath, $line)
    if ((Get-Item $LogPath -ErrorAction SilentlyContinue).Length -gt 1MB) {
      $tail = Get-Content $LogPath -Tail 200
      [IO.File]::WriteAllLines($LogPath, $tail)
    }
  } catch {}
}

# ---- warm assemblies + Win32 (once) ----------------------------------
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes
Add-Type @"
using System;
using System.Runtime.InteropServices;
public class PcAgentWin32 {
  [DllImport("user32.dll")] public static extern bool SetCursorPos(int x, int y);
  [DllImport("user32.dll")] public static extern void mouse_event(uint f, uint dx, uint dy, uint d, IntPtr e);
  [DllImport("user32.dll")] public static extern bool SetProcessDPIAware();
  [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr h);
  [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
  [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr h, int cmd);
  [DllImport("user32.dll")] public static extern bool IsIconic(IntPtr h);
  [DllImport("user32.dll")] public static extern bool BringWindowToTop(IntPtr h);
  [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr h, IntPtr pid);
  [DllImport("user32.dll")] public static extern bool AttachThreadInput(uint idAttach, uint idAttachTo, bool fAttach);
  [DllImport("user32.dll")] public static extern void keybd_event(byte vk, byte scan, uint flags, IntPtr extra);
  [DllImport("kernel32.dll")] public static extern uint GetCurrentThreadId();
}
"@
[PcAgentWin32]::SetProcessDPIAware() | Out-Null

$script:Token = ([IO.File]::ReadAllText($TokenPath)).Trim()
if (-not $script:Token) { Write-Log "empty token, exiting"; exit 1 }

# ---- actions ----------------------------------------------------------
function Action-Shot {
  $b = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds
  $bmp = New-Object System.Drawing.Bitmap $b.Width, $b.Height
  $g = [System.Drawing.Graphics]::FromImage($bmp)
  try {
    $g.CopyFromScreen($b.Location, [System.Drawing.Point]::Empty, $b.Size)
    $ms = New-Object IO.MemoryStream
    $bmp.Save($ms, [System.Drawing.Imaging.ImageFormat]::Png)
    $bytes = $ms.ToArray()
    return [ordered]@{
      png_b64 = [Convert]::ToBase64String($bytes)
      w = $b.Width; h = $b.Height; bytes = $bytes.Length
    }
  } finally { $g.Dispose(); $bmp.Dispose() }
}

function Do-Click($x, $y) {
  [PcAgentWin32]::SetCursorPos([int]$x, [int]$y) | Out-Null
  Start-Sleep -Milliseconds 60
  [PcAgentWin32]::mouse_event(0x0002,0,0,0,[IntPtr]::Zero)
  [PcAgentWin32]::mouse_event(0x0004,0,0,0,[IntPtr]::Zero)
}

function Action-Activate($substr) {
  # Handle-based foreground (AppActivate proved unreliable). Same logic
  # as pc.py legacy Pc-Activate: title substring OR process name,
  # restore if minimized, AttachThreadInput + Alt unlock on retry,
  # verify GetForegroundWindow before claiming success.
  $cands = Get-Process | Where-Object {
    $_.MainWindowHandle -ne 0 -and $_.MainWindowTitle -and
    ($_.MainWindowTitle -like "*$substr*" -or $_.ProcessName -eq $substr)
  }
  $p = $cands | Sort-Object @{Expression={ $_.MainWindowTitle -ne $substr }},
                            @{Expression={ $_.MainWindowTitle.Length }} |
       Select-Object -First 1
  if (-not $p) { return "activate [$substr]: False" }
  $h = $p.MainWindowHandle
  for ($i = 0; $i -lt 5; $i++) {
    if ([PcAgentWin32]::IsIconic($h)) { [PcAgentWin32]::ShowWindow($h, 9) | Out-Null }
    else { [PcAgentWin32]::ShowWindow($h, 5) | Out-Null }
    if ($i -gt 0) {
      [PcAgentWin32]::keybd_event(0x12, 0, 0, [IntPtr]::Zero)
      [PcAgentWin32]::keybd_event(0x12, 0, 2, [IntPtr]::Zero)
    }
    $fg = [PcAgentWin32]::GetForegroundWindow()
    $fgThread = [PcAgentWin32]::GetWindowThreadProcessId($fg, [IntPtr]::Zero)
    $myThread = [PcAgentWin32]::GetCurrentThreadId()
    $attached = $false
    if ($fgThread -ne 0 -and $fgThread -ne $myThread) {
      $attached = [PcAgentWin32]::AttachThreadInput($myThread, $fgThread, $true)
    }
    [PcAgentWin32]::BringWindowToTop($h) | Out-Null
    [PcAgentWin32]::SetForegroundWindow($h) | Out-Null
    if ($attached) { [PcAgentWin32]::AttachThreadInput($myThread, $fgThread, $false) | Out-Null }
    Start-Sleep -Milliseconds 200
    if ([PcAgentWin32]::GetForegroundWindow() -eq $h) { return "activate [$substr]: True" }
  }
  return "activate [$substr]: $([PcAgentWin32]::GetForegroundWindow() -eq $h)"
}

function Get-UiaRoot($proc) {
  $p = Get-Process $proc -ErrorAction SilentlyContinue |
    Where-Object MainWindowTitle | Select-Object -First 1
  if (-not $p) { throw "process $proc with a window not found" }
  return [System.Windows.Automation.AutomationElement]::FromHandle($p.MainWindowHandle)
}

function Find-UiaElement($proc, $name) {
  $root = Get-UiaRoot $proc
  $all = $root.FindAll([System.Windows.Automation.TreeScope]::Descendants,
                       [System.Windows.Automation.Condition]::TrueCondition)
  foreach ($e in $all) { if ($e.Current.Name -eq $name) { return $e } }
  throw "element [$name] not found in $proc"
}

function Invoke-Action($req) {
  switch ($req.cmd) {
    "ping" {
      $b = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds
      return [ordered]@{
        version = $script:Version; pid = $PID
        session = (Get-Process -Id $PID).SessionId
        uptime_s = [int]((Get-Date) - $script:Started).TotalSeconds
        screen = "$($b.Width)x$($b.Height)"
      }
    }
    "shot" { return Action-Shot }
    "click" {
      Do-Click $req.x $req.y
      if ($req.double) { Start-Sleep -Milliseconds 180; Do-Click $req.x $req.y }
      return "clicked $($req.x),$($req.y)"
    }
    "type" {
      $old = Get-Clipboard -Raw -ErrorAction SilentlyContinue
      Set-Clipboard -Value ([string]$req.text)
      [System.Windows.Forms.SendKeys]::SendWait("^v")
      Start-Sleep -Milliseconds 400
      if ($old) { Set-Clipboard -Value $old }
      return "pasted $([string]$req.text | Measure-Object -Character | Select-Object -ExpandProperty Characters) chars"
    }
    "key" {
      [System.Windows.Forms.SendKeys]::SendWait([string]$req.keys)
      Start-Sleep -Milliseconds 150
      return "sent keys $($req.keys)"
    }
    "open" {
      $path = [string]$req.path
      Start-Process -FilePath $path
      Start-Sleep -Milliseconds 1500
      $exe = [IO.Path]::GetFileNameWithoutExtension($path)
      $procs = Get-Process $exe -ErrorAction SilentlyContinue |
        Where-Object { $_.SessionId -ne 0 }
      if ($procs) { return "open: $path -> $exe.exe running in Console session (pid $($procs[0].Id))" }
      return "open: $path -> $exe.exe NOT seen in Console session"
    }
    "windows" {
      $rows = Get-Process | Where-Object MainWindowTitle |
        ForEach-Object { "$($_.ProcessName)`t$($_.MainWindowTitle)" }
      return ($rows -join "`n")
    }
    "activate" { return Action-Activate ([string]$req.title) }
    "uia" {
      $root = Get-UiaRoot ([string]$req.process)
      $all = $root.FindAll([System.Windows.Automation.TreeScope]::Descendants,
                           [System.Windows.Automation.Condition]::TrueCondition)
      $rows = @()
      foreach ($e in $all) {
        $n = $e.Current.Name
        if ($req.name -and $n -notlike "*$($req.name)*") { continue }
        $r = $e.Current.BoundingRectangle
        $rect = if ([double]::IsInfinity($r.X)) { "offscreen" }
                else { "$([int]$r.X),$([int]$r.Y) $([int]$r.Width)x$([int]$r.Height)" }
        $rows += "$($e.Current.ControlType.ProgrammaticName.Replace('ControlType.',''))`t[$n]`t$rect`tFocusable=$($e.Current.IsKeyboardFocusable)"
      }
      return "elements: $($rows.Count)`n" + ($rows -join "`n")
    }
    "focus_edit" {
      $t = Find-UiaElement ([string]$req.process) ([string]$req.name)
      $t.SetFocus()
      Start-Sleep -Milliseconds 300
      return "focused [$($req.name)] in $($req.process)"
    }
    "invoke" {
      $t = Find-UiaElement ([string]$req.process) ([string]$req.name)
      $pat = $t.GetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern)
      $pat.Invoke()
      Start-Sleep -Milliseconds 500
      return "invoked [$($req.name)] in $($req.process)"
    }
    "ps" {
      $sb = [ScriptBlock]::Create([string]$req.script)
      $out = (& $sb *>&1 | Out-String -Width 300)
      return $out.TrimEnd()
    }
    "clipboard_get" { return [string](Get-Clipboard -Raw -ErrorAction SilentlyContinue) }
    "clipboard_set" { Set-Clipboard -Value ([string]$req.text); return "clipboard set" }
    "batch" {
      $results = @()
      foreach ($sub in $req.actions) {
        try { $results += [ordered]@{ ok = $true; result = (Invoke-Action $sub) } }
        catch { $results += [ordered]@{ ok = $false; error = $_.Exception.Message } }
      }
      return $results
    }
    "shutdown" { $script:Shutdown = $true; return "shutting down" }
    default { throw "unknown cmd: $($req.cmd)" }
  }
}

# ---- server loop -------------------------------------------------------
$listener = New-Object System.Net.Sockets.TcpListener(
  [System.Net.IPAddress]::Loopback, $Port)
$listener.Start()
Write-Log "agent v$script:Version listening on 127.0.0.1:$Port pid=$PID"
$script:Shutdown = $false

while (-not $script:Shutdown) {
  $client = $null
  try {
    $client = $listener.AcceptTcpClient()
    $client.ReceiveTimeout = 120000
    $client.SendTimeout = 120000
    $stream = $client.GetStream()
    $reader = New-Object IO.StreamReader($stream, [Text.Encoding]::UTF8)
    $writer = New-Object IO.StreamWriter($stream, (New-Object Text.UTF8Encoding($false)))
    $writer.AutoFlush = $true
    while (-not $script:Shutdown) {
      $line = $reader.ReadLine()
      if ($null -eq $line) { break }
      if (-not $line.Trim()) { continue }
      $sw = [Diagnostics.Stopwatch]::StartNew()
      try {
        $req = $line | ConvertFrom-Json
        if ($req.token -ne $script:Token) { throw "bad token" }
        $result = Invoke-Action $req
        $resp = [ordered]@{ ok = $true; result = $result; ms = $sw.ElapsedMilliseconds }
      } catch {
        $resp = [ordered]@{ ok = $false; error = $_.Exception.Message; ms = $sw.ElapsedMilliseconds }
      }
      $writer.WriteLine(($resp | ConvertTo-Json -Compress -Depth 6))
      if ($resp.ok -eq $false -and $resp.error -eq "bad token") { break }
    }
  } catch {
    Write-Log "connection error: $($_.Exception.Message)"
  } finally {
    if ($client) { $client.Close() }
  }
}
$listener.Stop()
Write-Log "agent stopped"
