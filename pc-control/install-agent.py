#!/usr/bin/env python3
"""install-agent.py — install/uninstall/status for the resident PC agent.

Runs from the VM over the existing SSH channel. Install is idempotent
and silent on his screen: files land in %LOCALAPPDATA%\\MusePcAgent,
a logon scheduled task launches the agent hidden via wscript.exe
(window style 0), and it is started immediately in his desktop session.
The agent listens on 127.0.0.1:8765 only; the VM reaches it through an
SSH port forward. Shared token: VM-side .agent-token (0600), PC-side
token.txt with inheritance removed, current user only. Never printed.

Usage: install-agent.py [install|uninstall|status]
"""
import base64
import json
import os
import secrets
import socket
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
AGENT_PS1 = os.path.join(HERE, "agent", "muse-pc-agent.ps1")
TOKEN_FILE = os.path.join(HERE, ".agent-token")
PC_HOST = "<pc-tailnet-ip>"
PC_USER = "<windows-user>"
PROXY_HELPER = "/home/hatch/workspace/tools/tailscale-connect-proxy.py"
SSH_KEY = os.path.expanduser("~/.ssh/id_ed25519")
AGENT_PORT = 8765
LOCAL_PORT = 18765
INSTALL_DIR = r"%LOCALAPPDATA%\MusePcAgent"  # expanded PC-side where noted
_install_dir_abs = None


def install_dir_abs():
    """Absolute install dir. Task Scheduler does not reliably expand
    %LOCALAPPDATA% in a task action, so resolve it once over SSH and
    use absolute paths in schtasks/icacls/rmdir and the .vbs."""
    global _install_dir_abs
    if _install_dir_abs is None:
        out = ssh_run('powershell -NoProfile -Command "$env:LOCALAPPDATA"')
        _install_dir_abs = out.strip() + r"\MusePcAgent"
    return _install_dir_abs
TASK = "MusePcAgent"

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
    r = subprocess.run(SSH_BASE + [cmd], capture_output=True,
                       text=True, timeout=timeout)
    if r.returncode != 0:
        raise RuntimeError(f"ssh failed ({r.returncode}): {r.stdout} {r.stderr}")
    return r.stdout


def ensure_token():
    if os.path.exists(TOKEN_FILE):
        with open(TOKEN_FILE) as f:
            tok = f.read().strip()
        if tok:
            return tok
    tok = secrets.token_hex(32)
    fd = os.open(TOKEN_FILE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(tok + "\n")
    os.chmod(TOKEN_FILE, 0o600)
    return tok


def write_remote_file(relpath, data_bytes):
    """Write a file under the install dir via chunked base64.

    cmd.exe caps the command line (~8191 chars); a 12KB script as one
    base64 blob exceeds it ("The command line is too long", 2026-12-13).
    Append 4000-char chunks to a .b64 temp, then decode in one go.
    """
    b64 = base64.b64encode(data_bytes).decode()
    chunks = [b64[i:i+4000] for i in range(0, len(b64), 4000)] or [""]
    ssh_run(
        'powershell -NoProfile -Command "'
        f"$d=[Environment]::ExpandEnvironmentVariables('{INSTALL_DIR}');"
        "New-Item -ItemType Directory -Force $d | Out-Null;"
        f"[IO.File]::WriteAllText((Join-Path $d '{relpath}.b64'),'')\""
    )
    for c in chunks:
        ssh_run(
            'powershell -NoProfile -Command "'
            f"$d=[Environment]::ExpandEnvironmentVariables('{INSTALL_DIR}');"
            f"[IO.File]::AppendAllText((Join-Path $d '{relpath}.b64'),'{c}')\""
        )
    ssh_run(
        'powershell -NoProfile -Command "'
        f"$d=[Environment]::ExpandEnvironmentVariables('{INSTALL_DIR}');"
        f"$b=[IO.File]::ReadAllText((Join-Path $d '{relpath}.b64'));"
        f"[IO.File]::WriteAllBytes((Join-Path $d '{relpath}'),"
        "[Convert]::FromBase64String($b));"
        f"Remove-Item (Join-Path $d '{relpath}.b64')\""
    )


def ensure_tunnel():
    """Make sure 127.0.0.1:LOCAL_PORT forwards to the agent via SSH."""
    def probe():
        try:
            with socket.create_connection(("127.0.0.1", LOCAL_PORT), timeout=1):
                return True
        except OSError:
            return False
    if probe():
        return
    subprocess.run(
        SSH_BASE[:-1] + [
            "-f", "-N",
            "-o", "ExitOnForwardFailure=yes",
            "-o", "ServerAliveInterval=30",
            "-o", "ServerAliveCountMax=3",
            "-L", f"{LOCAL_PORT}:127.0.0.1:{AGENT_PORT}",
            _SSH_TARGET,
        ], check=True, timeout=60)
    for _ in range(50):
        if probe():
            return
        time.sleep(0.2)
    raise RuntimeError("SSH tunnel did not come up")


def agent_ping(token, timeout=10):
    ensure_tunnel()
    with socket.create_connection(("127.0.0.1", LOCAL_PORT), timeout=timeout) as s:
        s.settimeout(timeout)
        f = s.makefile("rwb")
        f.write((json.dumps({"token": token, "cmd": "ping"}) + "\n").encode())
        f.flush()
        line = f.readline()
    resp = json.loads(line.decode("utf-8"))
    if not resp.get("ok"):
        raise RuntimeError(f"agent ping failed: {resp}")
    return resp


def agent_shutdown(token):
    try:
        ensure_tunnel()
        with socket.create_connection(("127.0.0.1", LOCAL_PORT), timeout=5) as s:
            s.settimeout(5)
            f = s.makefile("rwb")
            f.write((json.dumps({"token": token, "cmd": "shutdown"}) + "\n").encode())
            f.flush()
            f.readline()
    except Exception:
        pass  # not running is fine


def install():
    token = ensure_token()
    with open(AGENT_PS1, "rb") as f:
        agent_src = f.read()
    d = install_dir_abs()
    vbs = (
        'CreateObject("WScript.Shell").Run '
        '"powershell -NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass '
        f'-File ""{d}\\muse-pc-agent.ps1""", 0, False\r\n'
    )
    # Stop any running agent first so the .ps1 can be replaced cleanly.
    agent_shutdown(token)
    write_remote_file("muse-pc-agent.ps1", agent_src)
    write_remote_file("launch.vbs", vbs.encode("ascii"))
    write_remote_file("token.txt", (token + "\n").encode())
    ssh_run(
        f'icacls "{d}\\token.txt" /inheritance:r '
        f'/grant:r "%USERNAME%:F" >nul'
    )
    ssh_run(
        f'schtasks /create /tn {TASK} /tr '
        f'"wscript.exe {d}\\launch.vbs" '
        f'/sc onlogon /it /f && schtasks /run /tn {TASK}'
    )
    # Health check through the tunnel; agent needs a moment to warm up.
    last = None
    for _ in range(15):
        try:
            resp = agent_ping(token)
            print(f"agent installed and healthy: {resp['result']} "
                  f"(ping {resp['ms']}ms agent-side)")
            return
        except Exception as e:
            last = e
            time.sleep(2)
    raise RuntimeError(f"agent did not become healthy: {last}")


def uninstall():
    token = ensure_token()
    agent_shutdown(token)
    time.sleep(1)
    ssh_run(
        f'schtasks /delete /tn {TASK} /f 2>nul & '
        f'rmdir /s /q "{install_dir_abs()}" 2>nul & echo uninstalled'
    )
    print("agent uninstalled (task + files removed)")


def status():
    token = ensure_token()
    try:
        out = ssh_run(f'schtasks /query /tn {TASK} /fo list 2>nul | findstr /C:"Status"')
        print("logon task:", out.strip() or "not found")
    except Exception as e:
        print("logon task: unknown", e)
    try:
        resp = agent_ping(token)
        print(f"agent healthy: {resp['result']} (ping {resp['ms']}ms agent-side)")
    except Exception as e:
        print("agent not reachable:", e)


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "install"
    try:
        {"install": install, "uninstall": uninstall, "status": status}[cmd]()
    except KeyError:
        print(__doc__)
        sys.exit(2)
    except Exception as e:
        print(f"install-agent error: {e}", file=sys.stderr)
        sys.exit(1)
