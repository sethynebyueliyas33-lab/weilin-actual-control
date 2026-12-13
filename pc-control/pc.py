#!/usr/bin/env python3
"""pc.py — one-command control of the owner's Windows PC.

Fast path: resident agent on the PC (agent/muse-pc-agent.ps1, hidden
in his desktop session, 127.0.0.1:8765) reached through a persistent
SSH tunnel (127.0.0.1:18765). Actions are sub-second; screenshot ~1s.
If the agent is down, falls back automatically to the legacy one-shot
schtasks path below (15-45s). Force legacy with --legacy or PC_LEGACY=1;
forbid fallback with --no-fallback. Install agent: install-agent.py.

Channel: SSH over Tailscale (<pc-tailnet-ip>, user <windows-user>) via the CONNECT
proxy helper. GUI work runs in his desktop session through a one-shot
schtasks /IT task. The task launches wscript.exe with a tiny .vbs that
starts PowerShell with window style 0 (SW_HIDE), so NO console window
ever flashes on his screen — `-WindowStyle Hidden` alone still flashed
a console for a frame when schtasks launched powershell.exe directly.
the owner complained about the flashing; never regress this.

Traps baked in:
- SetProcessDPIAware() first, always. Screen is 2560x1600 physical at
  150% scaling; without it coords/screenshots are logical 1707x1067
  and clicks miss.
- Plain SSH lands in session 0 (invisible). Anything GUI goes through
  the schtasks /IT dance in run_desktop().
- Chinese text goes via clipboard paste, never SendKeys typing.
- Background work stays silent. Never open Facebook/Instagram in his
  logged-in local Chrome.

Usage: pc.py <command> [args]   (see --help)
"""
import argparse
import base64
import json
import socket
import os
import random
import string
import struct
import subprocess
import sys
import time

PC_HOST = "<pc-tailnet-ip>"
PC_USER = "<windows-user>"
PROXY_HELPER = "/home/hatch/workspace/tools/tailscale-connect-proxy.py"
SSH_KEY = os.path.expanduser("~/.ssh/id_ed25519")
TEMP_WIN = r"C:\Users\<windows-user>\AppData\Local\Temp"

_RELAY = os.environ.get("PC_SSH_RELAY_PORT")
if _RELAY:
    # Relay fallback: local port forwarded via a same-tailnet relay host to PC:22
    SSH_BASE = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=25",
                "-o", "StrictHostKeyChecking=accept-new",
                "-p", _RELAY, "-i", SSH_KEY, f"{PC_USER}@127.0.0.1"]
    _SSH_TARGET = f"{PC_USER}@127.0.0.1"
else:
    SSH_BASE = [
        "ssh",
        "-o", f"ProxyCommand=python3 {PROXY_HELPER} %h %p",
        "-o", "BatchMode=yes",
        "-o", "ConnectTimeout=25",
        "-i", SSH_KEY,
        f"{PC_USER}@{PC_HOST}",
    ]
    _SSH_TARGET = f"{PC_USER}@{PC_HOST}"


def ssh_run(cmd, timeout=90):
    """Run a plain SSH command on the PC, return stdout text."""
    r = subprocess.run(SSH_BASE + [cmd], capture_output=True,
                       text=True, timeout=timeout)
    if r.returncode != 0:
        raise RuntimeError(f"ssh failed ({r.returncode}): {r.stdout} {r.stderr}")
    return r.stdout


def _rand(n=8):
    return "".join(random.choices(string.ascii_lowercase + string.digits, k=n))


PS_HEADER = r"""
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
Add-Type @"
using System;
using System.Runtime.InteropServices;
public class PcWin32 {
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
[PcWin32]::SetProcessDPIAware() | Out-Null
function Pc-Shot($path) {
  $b = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds
  $bmp = New-Object System.Drawing.Bitmap $b.Width, $b.Height
  $g = [System.Drawing.Graphics]::FromImage($bmp)
  $g.CopyFromScreen($b.Location, [System.Drawing.Point]::Empty, $b.Size)
  $bmp.Save($path, [System.Drawing.Imaging.ImageFormat]::Png)
  $bmp.Dispose(); $g.Dispose()
  return "$($b.Width)x$($b.Height)"
}
function Pc-Click($x, $y) {
  [PcWin32]::SetCursorPos($x, $y) | Out-Null
  Start-Sleep -Milliseconds 150
  [PcWin32]::mouse_event(0x0002,0,0,0,[IntPtr]::Zero)
  [PcWin32]::mouse_event(0x0004,0,0,0,[IntPtr]::Zero)
}
function Pc-Activate($substr) {
  # AppActivate by title substring proved unreliable (returned False with
  # WeChat open behind Chrome). Foreground by window handle instead:
  # match title substring OR process name, restore if minimized, then
  # AttachThreadInput + Alt-key unlock so SetForegroundWindow sticks
  # even though our process doesn't own the current foreground.
  $cands = Get-Process | Where-Object {
    $_.MainWindowHandle -ne 0 -and $_.MainWindowTitle -and
    ($_.MainWindowTitle -like "*$substr*" -or $_.ProcessName -eq $substr)
  }
  # Prefer an exact title match, then shortest title (main window over
  # popups/notifications that happen to contain the substring).
  $p = $cands | Sort-Object @{Expression={ $_.MainWindowTitle -ne $substr }},
                            @{Expression={ $_.MainWindowTitle.Length }} |
       Select-Object -First 1
  if (-not $p) { return $false }
  $h = $p.MainWindowHandle
  for ($i = 0; $i -lt 5; $i++) {
    if ([PcWin32]::IsIconic($h)) { [PcWin32]::ShowWindow($h, 9) | Out-Null }  # SW_RESTORE
    else { [PcWin32]::ShowWindow($h, 5) | Out-Null }                          # SW_SHOW
    # Alt press releases the foreground lock; only on retry, so a
    # first-attempt success never pokes the foreground app's menu bar.
    if ($i -gt 0) {
      [PcWin32]::keybd_event(0x12, 0, 0, [IntPtr]::Zero)
      [PcWin32]::keybd_event(0x12, 0, 2, [IntPtr]::Zero)
    }
    $fg = [PcWin32]::GetForegroundWindow()
    $fgThread = [PcWin32]::GetWindowThreadProcessId($fg, [IntPtr]::Zero)
    $myThread = [PcWin32]::GetCurrentThreadId()
    $attached = $false
    if ($fgThread -ne 0 -and $fgThread -ne $myThread) {
      $attached = [PcWin32]::AttachThreadInput($myThread, $fgThread, $true)
    }
    [PcWin32]::BringWindowToTop($h) | Out-Null
    [PcWin32]::SetForegroundWindow($h) | Out-Null
    if ($attached) { [PcWin32]::AttachThreadInput($myThread, $fgThread, $false) | Out-Null }
    Start-Sleep -Milliseconds 300
    if ([PcWin32]::GetForegroundWindow() -eq $h) { return $true }
  }
  return ([PcWin32]::GetForegroundWindow() -eq $h)
}
"""


def run_desktop(ps_body, wait=4.0, timeout=60, want_png=False):
    """Run PowerShell in the owner's desktop session.

    ps_body may set $PcOut (string) for text output; a screenshot is
    saved when want_png. Returns (text_output, png_bytes_or_None).
    """
    tag = _rand()
    ps_name = f"muse-pc-{tag}.ps1"
    vbs_name = f"muse-pc-{tag}.vbs"
    out_name = f"muse-pc-{tag}.out"
    png_name = f"muse-pc-{tag}.png"
    task = f"MusePC{tag}"

    script = PS_HEADER + f"""
$PcOut = "ok"
try {{
{ps_body}
}} catch {{
  $PcOut = "ERROR: " + $_.Exception.Message
}}
[IO.File]::WriteAllText((Join-Path $env:TEMP "{out_name}"), [string]$PcOut, (New-Object Text.UTF8Encoding($false)))
"""
    if want_png:
        script += f'Pc-Shot (Join-Path $env:TEMP "{png_name}") | Out-Null\n'

    b64 = base64.b64encode(script.encode("utf-8")).decode()
    # Windowless launch: schtasks runs wscript.exe (no console of its
    # own), the .vbs starts PowerShell with window style 0 = SW_HIDE,
    # so the console is created hidden and never flashes. Launching
    # powershell.exe straight from schtasks flashed a console frame
    # even with -WindowStyle Hidden. Wait=False: we poll the .out file.
    vbs = (
        'CreateObject("WScript.Shell").Run '
        f'"powershell -NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass '
        f'-File ""{TEMP_WIN}\\{ps_name}""", 0, False\r\n'
    )
    vbs_b64 = base64.b64encode(vbs.encode("ascii")).decode()
    ssh_run(
        'powershell -NoProfile -Command '
        f'"[IO.File]::WriteAllBytes((Join-Path $env:TEMP \'{ps_name}\'),'
        f'[Convert]::FromBase64String(\'{b64}\'));'
        f'[IO.File]::WriteAllBytes((Join-Path $env:TEMP \'{vbs_name}\'),'
        f'[Convert]::FromBase64String(\'{vbs_b64}\'))"'
        f' && schtasks /create /tn {task} /tr "wscript.exe {TEMP_WIN}\\{vbs_name}"'
        f' /sc once /st 23:59 /it /f && schtasks /run /tn {task}'
    )
    # Poll for the output file, then clean up the task.
    deadline = time.time() + timeout
    time.sleep(wait)
    while True:
        probe = ssh_run(f'if exist {TEMP_WIN}\\{out_name} echo yes')
        if "yes" in probe:
            break
        if time.time() > deadline:
            ssh_run(f'schtasks /delete /tn {task} /f')
            raise RuntimeError(f"desktop script timed out after {timeout}s")
        time.sleep(1.5)
    fetch = (
        'powershell -NoProfile -Command "'
        f'[Convert]::ToBase64String([IO.File]::ReadAllBytes('
        f'(Join-Path $env:TEMP \\"{out_name}\\")))"'
    )
    if want_png:
        fetch += (
            ' && powershell -NoProfile -Command "'
            f'[Convert]::ToBase64String([IO.File]::ReadAllBytes('
            f'(Join-Path $env:TEMP \\"{png_name}\\")))"'
        )
    fetch += (f' & schtasks /delete /tn {task} /f >nul 2>&1'
              f' & del /q {TEMP_WIN}\\{ps_name} {TEMP_WIN}\\{vbs_name}'
              f' {TEMP_WIN}\\{out_name} {TEMP_WIN}\\{png_name} >nul 2>&1')
    raw = ssh_run(fetch, timeout=120)
    lines = [ln.strip() for ln in raw.splitlines() if ln.strip()]
    text = base64.b64decode(lines[0]).decode("utf-8", "replace") if lines else ""
    png = None
    if want_png:
        if len(lines) < 2:
            raise RuntimeError("screenshot fetch returned no image data")
        png = base64.b64decode(lines[1])
    return text, png


def png_dims(data):
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    w, h = struct.unpack(">II", data[16:24])
    return w, h




# ---------------------------------------------------------------- agent client
# Resident agent (fast path). Protocol: line-delimited JSON over an SSH
# port forward; token auth; see agent/muse-pc-agent.ps1.
AGENT_PORT = 8765
LOCAL_PORT = 18765
TOKEN_FILE = os.environ.get(
    "PC_TOKEN_FILE",
    os.path.join(os.path.dirname(os.path.abspath(__file__)), ".agent-token"))


class AgentDown(Exception):
    pass


def _agent_addr():
    """(host, port, needs_tunnel). PC_AGENT_ADDR overrides (mock tests)."""
    override = os.environ.get("PC_AGENT_ADDR")
    if override:
        host, _, port = override.rpartition(":")
        return host, int(port), False
    return "127.0.0.1", LOCAL_PORT, True


def _probe(host, port, timeout=0.6):
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def _ensure_tunnel():
    host, port, needs = _agent_addr()
    if not needs or _probe(host, port):
        return
    subprocess.run(
        SSH_BASE[:-1] + [
            "-f", "-N",
            "-o", "ExitOnForwardFailure=yes",
            "-o", "ServerAliveInterval=30",
            "-o", "ServerAliveCountMax=3",
            "-L", f"{LOCAL_PORT}:127.0.0.1:{AGENT_PORT}",
            _SSH_TARGET,
        ], check=True, timeout=60,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(50):
        if _probe(host, port):
            return
        time.sleep(0.2)
    raise AgentDown("SSH tunnel did not come up")


def _restart_tunnel():
    subprocess.run(["pkill", "-f", f"{LOCAL_PORT}:127.0.0.1:{AGENT_PORT}"],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(0.5)
    _ensure_tunnel()


class AgentConn:
    def __init__(self, timeout=30):
        if not os.path.exists(TOKEN_FILE):
            raise AgentDown("no agent token file (agent not installed?)")
        with open(TOKEN_FILE) as f:
            self.token = f.read().strip()
        _ensure_tunnel()
        host, port, _ = _agent_addr()
        try:
            self.sock = socket.create_connection((host, port), timeout=5)
        except OSError as e:
            raise AgentDown(f"agent connect failed: {e}")
        self.sock.settimeout(timeout)
        self.file = self.sock.makefile("rwb")

    def request(self, cmd, timeout=None, **kw):
        if timeout:
            self.sock.settimeout(timeout)
        req = {"token": self.token, "cmd": cmd}
        req.update(kw)
        t0 = time.time()
        try:
            self.file.write((json.dumps(req, ensure_ascii=False) + "\n").encode("utf-8"))
            self.file.flush()
            line = self.file.readline()
        except OSError as e:
            raise AgentDown(f"agent io failed: {e}")
        if not line:
            raise AgentDown("agent closed connection")
        resp = json.loads(line.decode("utf-8"))
        if os.environ.get("PC_TIMING"):
            print(f"[agent {cmd}: {(time.time()-t0)*1000:.0f}ms wall, "
                  f"{resp.get('ms')}ms agent-side]", file=sys.stderr)
        if not resp.get("ok"):
            if resp.get("error") == "bad token":
                raise AgentDown("agent token mismatch (reinstall agent)")
            raise RuntimeError(resp.get("error", "agent error"))
        return resp["result"]

    def close(self):
        try:
            self.sock.close()
        except OSError:
            pass


def agent_try(cmd, timeout=30, **kw):
    """One agent request with one tunnel-restart retry. Raises AgentDown
    when the fast path is unavailable (caller falls back to legacy)."""
    try:
        conn = AgentConn(timeout=timeout)
    except AgentDown:
        if os.environ.get("PC_AGENT_ADDR"):
            raise
        _restart_tunnel()
        conn = AgentConn(timeout=timeout)
    try:
        return conn.request(cmd, timeout=timeout, **kw)
    finally:
        conn.close()


# ---------------------------------------------------------------- commands

def cmd_shot(args):
    out = args.out or f"/tmp/pc-shot-{int(time.time())}.png"
    _, png = run_desktop("", wait=2.5, want_png=True)
    with open(out, "wb") as f:
        f.write(png)
    dims = png_dims(png)
    print(f"shot: {out} {len(png)} bytes {dims[0]}x{dims[1]}" if dims
          else f"shot: {out} {len(png)} bytes (not a PNG?)")


def cmd_click(args):
    body = f"Pc-Click {args.x} {args.y}\n"
    if args.double:
        body += "Start-Sleep -Milliseconds 250\n" + f"Pc-Click {args.x} {args.y}\n"
    body += f'$PcOut = "clicked {args.x},{args.y}"'
    text, _ = run_desktop(body, wait=2)
    print(text)


def cmd_type(args):
    b64 = base64.b64encode(args.text.encode("utf-8")).decode()
    body = f"""
$old = Get-Clipboard -Raw -ErrorAction SilentlyContinue
Set-Clipboard -Value ([Text.Encoding]::UTF8.GetString([Convert]::FromBase64String("{b64}")))
[System.Windows.Forms.SendKeys]::SendWait("^v")
Start-Sleep -Milliseconds 600
if ($old) {{ Set-Clipboard -Value $old }}
$PcOut = "pasted {len(args.text)} chars"
"""
    text, _ = run_desktop(body, wait=2.5)
    print(text)


def cmd_key(args):
    esc = args.keys.replace('"', '""')
    body = f"""
[System.Windows.Forms.SendKeys]::SendWait("{esc}")
Start-Sleep -Milliseconds 400
$PcOut = "sent keys {esc}"
"""
    text, _ = run_desktop(body, wait=2)
    print(text)


def cmd_open(args):
    tag = _rand()
    task = f"MusePC{tag}"
    path = args.path
    ssh_run(
        f'schtasks /create /tn {task} /tr "\\"{path}\\"" /sc once /st 23:59 /it /f'
        f' && schtasks /run /tn {task}'
    )
    time.sleep(4)
    exe = os.path.basename(path.replace("\\", "/"))
    out = ssh_run(f'tasklist /fi "imagename eq {exe}" & schtasks /delete /tn {task} /f')
    in_console = "Console" in out
    print(f"open: {path} -> {exe} "
          f"{'running in Console session' if in_console else 'NOT seen in Console session'}")
    print(out.strip())


def cmd_windows(args):
    body = r"""
$rows = Get-Process | Where-Object MainWindowTitle |
  Select-Object ProcessName, MainWindowTitle |
  ForEach-Object { "$($_.ProcessName)`t$($_.MainWindowTitle)" }
$PcOut = ($rows -join "`n")
"""
    text, _ = run_desktop(body, wait=2.5)
    print(text)


def cmd_activate(args):
    esc = args.title.replace('"', '""')
    body = f"""
$ok = Pc-Activate "{esc}"
Start-Sleep -Milliseconds 600
$PcOut = "activate [{esc}]: $ok"
"""
    text, _ = run_desktop(body, wait=2)
    print(text)


UIA_PREAMBLE = r"""
Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes
function Pc-UiaRoot($proc) {
  $p = Get-Process $proc -ErrorAction SilentlyContinue |
    Where-Object MainWindowTitle | Select-Object -First 1
  if (-not $p) { throw "process $proc with a window not found" }
  return [System.Windows.Automation.AutomationElement]::FromHandle($p.MainWindowHandle)
}
"""


def cmd_uia(args):
    name_filter = (args.name or "").replace('"', '""')
    body = UIA_PREAMBLE + f"""
$root = Pc-UiaRoot "{args.process}"
$all = $root.FindAll([System.Windows.Automation.TreeScope]::Descendants,
                     [System.Windows.Automation.Condition]::TrueCondition)
$rows = @()
foreach ($e in $all) {{
  $n = $e.Current.Name
  if ("{name_filter}" -and $n -notlike "*{name_filter}*") {{ continue }}
  $r = $e.Current.BoundingRectangle
  $rect = if ([double]::IsInfinity($r.X)) {{ "offscreen" }}
          else {{ "$([int]$r.X),$([int]$r.Y) $([int]$r.Width)x$([int]$r.Height)" }}
  $rows += "$($e.Current.ControlType.ProgrammaticName.Replace('ControlType.',''))`t[$n]`t$rect`tFocusable=$($e.Current.IsKeyboardFocusable)"
}}
$PcOut = "elements: $($rows.Count)`n" + ($rows -join "`n")
"""
    text, _ = run_desktop(body, wait=3, timeout=90)
    print(text)


def _uia_find_body(process, name, action_ps):
    esc_name = name.replace('"', '""')
    return UIA_PREAMBLE + f"""
$root = Pc-UiaRoot "{process}"
$all = $root.FindAll([System.Windows.Automation.TreeScope]::Descendants,
                     [System.Windows.Automation.Condition]::TrueCondition)
$target = $null
foreach ($e in $all) {{ if ($e.Current.Name -eq "{esc_name}") {{ $target = $e; break }} }}
if (-not $target) {{ throw "element [{esc_name}] not found in {process}" }}
{action_ps}
"""


def cmd_focus_edit(args):
    body = _uia_find_body(args.process, args.name, f"""
$target.SetFocus()
Start-Sleep -Milliseconds 500
$PcOut = "focused [{args.name}] in {args.process}"
""")
    text, _ = run_desktop(body, wait=3)
    print(text)


def cmd_invoke(args):
    body = _uia_find_body(args.process, args.name, f"""
$pat = $target.GetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern)
$pat.Invoke()
Start-Sleep -Milliseconds 800
$PcOut = "invoked [{args.name}] in {args.process}"
""")
    text, _ = run_desktop(body, wait=3)
    print(text)


def cmd_ps(args):
    body = f"""
$PcOut = (& {{ {args.script} }} *>&1 | Out-String -Width 300)
"""
    text, _ = run_desktop(body, wait=3, timeout=120)
    print(text.rstrip())


def cmd_ssh(args):
    print(ssh_run(args.cmd).rstrip())


AGENT_TIMEOUTS = {"shot": 20, "uia": 60, "ps": 180, "open": 30}


def _agent_dispatch(args):
    """Run args.cmd via the resident agent. Returns True if handled,
    False if the agent is down and caller should use the legacy path.
    Agent-reported errors (element not found etc.) raise, no fallback:
    the legacy path would fail the same way, slower."""
    cmd = args.cmd
    if cmd == "ssh":
        return False
    timeout = AGENT_TIMEOUTS.get(cmd, 30)
    try:
        if cmd == "shot":
            r = agent_try("shot", timeout=timeout)
            png = base64.b64decode(r["png_b64"])
            out = args.out or f"/tmp/pc-shot-{int(time.time())}.png"
            with open(out, "wb") as f:
                f.write(png)
            dims = png_dims(png)
            print(f"shot: {out} {len(png)} bytes {dims[0]}x{dims[1]}" if dims
                  else f"shot: {out} {len(png)} bytes (not a PNG?)")
        elif cmd == "click":
            print(agent_try("click", timeout=timeout, x=args.x, y=args.y,
                            double=bool(args.double)))
        elif cmd == "type":
            print(agent_try("type", timeout=timeout, text=args.text))
        elif cmd == "key":
            print(agent_try("key", timeout=timeout, keys=args.keys))
        elif cmd == "open":
            print(agent_try("open", timeout=timeout, path=args.path))
        elif cmd == "windows":
            print(agent_try("windows", timeout=timeout))
        elif cmd == "activate":
            print(agent_try("activate", timeout=timeout, title=args.title))
        elif cmd == "uia":
            print(agent_try("uia", timeout=timeout, process=args.process,
                            name=args.name))
        elif cmd == "focus-edit":
            print(agent_try("focus_edit", timeout=timeout,
                            process=args.process, name=args.name))
        elif cmd == "invoke":
            print(agent_try("invoke", timeout=timeout,
                            process=args.process, name=args.name))
        elif cmd == "ps":
            print(str(agent_try("ps", timeout=timeout,
                                script=args.script)).rstrip())
        else:
            return False
    except AgentDown as e:
        if getattr(args, "no_fallback", False):
            raise RuntimeError(f"agent unavailable: {e}")
        print(f"[pc.py: agent unavailable ({e}); legacy path]", file=sys.stderr)
        return False
    return True


def cmd_agent_status(args):
    try:
        print(agent_try("ping", timeout=10))
    except AgentDown as e:
        print(f"agent down: {e}")
        sys.exit(1)


def cmd_batch(args):
    """Read a JSON array (or JSON lines) of actions from stdin, run them
    over one agent connection. Each item: {"cmd": "click", "x": 1, "y": 2}
    shot items may carry "out": path. Prints one result per line."""
    raw = sys.stdin.read().strip()
    if not raw:
        raise RuntimeError("batch: no actions on stdin")
    if raw.startswith("["):
        actions = json.loads(raw)
    else:
        actions = [json.loads(ln) for ln in raw.splitlines() if ln.strip()]
    conn = AgentConn(timeout=60)
    try:
        for a in actions:
            cmd = a.pop("cmd").replace("-", "_")
            out = a.pop("out", None)
            timeout = AGENT_TIMEOUTS.get(cmd, 30)
            r = conn.request(cmd, timeout=timeout, **a)
            if cmd == "shot":
                png = base64.b64decode(r["png_b64"])
                out = out or f"/tmp/pc-shot-{int(time.time())}.png"
                with open(out, "wb") as f:
                    f.write(png)
                dims = png_dims(png)
                print(f"shot: {out} {len(png)} bytes "
                      f"{dims[0]}x{dims[1]}" if dims else f"shot: {out}")
            else:
                print(r)
            sys.stdout.flush()
    finally:
        conn.close()


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--legacy", action="store_true",
                    help="skip resident agent, use one-shot path")
    ap.add_argument("--no-fallback", action="store_true",
                    help="fail instead of falling back when agent is down")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("shot", help="screenshot desktop to PNG")
    p.add_argument("out", nargs="?", help="output path (default /tmp/pc-shot-<ts>.png)")
    p.set_defaults(fn=cmd_shot)

    p = sub.add_parser("click", help="click physical-pixel coords (from a shot)")
    p.add_argument("x", type=int); p.add_argument("y", type=int)
    p.add_argument("--double", action="store_true")
    p.set_defaults(fn=cmd_click)

    p = sub.add_parser("type", help="paste text via clipboard (Chinese-safe)")
    p.add_argument("text")
    p.set_defaults(fn=cmd_type)

    p = sub.add_parser("key", help='SendKeys syntax, e.g. "{ENTER}" "^v" "{F11}"')
    p.add_argument("keys")
    p.set_defaults(fn=cmd_key)

    p = sub.add_parser("open", help="launch exe/path in his desktop session")
    p.add_argument("path")
    p.set_defaults(fn=cmd_open)

    p = sub.add_parser("windows", help="list processes with window titles")
    p.set_defaults(fn=cmd_windows)

    p = sub.add_parser("activate", help="bring window to front by title substring")
    p.add_argument("title")
    p.set_defaults(fn=cmd_activate)

    p = sub.add_parser("uia", help="dump UIA elements of a process window")
    p.add_argument("process", help="process name, e.g. Weixin or chrome")
    p.add_argument("name", nargs="?", help="only elements whose name contains this")
    p.set_defaults(fn=cmd_uia)

    p = sub.add_parser("focus-edit", help="UIA SetFocus on element by exact name")
    p.add_argument("process"); p.add_argument("name")
    p.set_defaults(fn=cmd_focus_edit)

    p = sub.add_parser("invoke", help="UIA InvokePattern on element by exact name")
    p.add_argument("process"); p.add_argument("name")
    p.set_defaults(fn=cmd_invoke)

    p = sub.add_parser("ps", help="run PowerShell in desktop session, capture output")
    p.add_argument("script")
    p.set_defaults(fn=cmd_ps)

    p = sub.add_parser("ssh", help="plain SSH command (session 0, no GUI)")
    p.add_argument("cmd")
    p.set_defaults(fn=cmd_ssh)

    p = sub.add_parser("agent-status", help="ping resident agent")
    p.set_defaults(fn=cmd_agent_status)

    p = sub.add_parser("batch", help="run JSON actions from stdin, one connection")
    p.set_defaults(fn=cmd_batch)

    args = ap.parse_args()
    try:
        if (args.cmd not in ("agent-status", "batch")
                and not args.legacy and not os.environ.get("PC_LEGACY")
                and _agent_dispatch(args)):
            return
        args.fn(args)
    except Exception as e:
        print(f"pc.py error: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
