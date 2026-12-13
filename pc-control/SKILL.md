---
name: pc-control
description: Control the owner's Windows PC with one command per action — screenshot, click, type, keys, open apps, UIA element focus/invoke, desktop-session PowerShell. Use whenever he asks to operate his computer （打开 X / 控制我的电脑 / 给某人发微信 / 在他电脑上干活）.
---

# PC Control Toolkit

`pc-control/pc.py` — stdlib-only Python CLI. Every action
is one command; the schtasks dance, base64 delivery, DPI handling, and
cleanup are internal.

**Fast path (resident agent, built 2026-12-11):** a PowerShell agent
(`agent/muse-pc-agent.ps1`) runs hidden in his desktop session, started
at logon by scheduled task `MusePcAgent` via wscript.exe (window style
0 — no console ever appears). It listens on `127.0.0.1:8765` only; pc.py
reaches it through a persistent SSH tunnel (`127.0.0.1:18765`, spawned
detached on first use, restarted once automatically if stale). Protocol
is line-delimited JSON with a shared token (VM `.agent-token` 0600,
PC `%LOCALAPPDATA%\MusePcAgent\token.txt` user-only ACL; never print
it). Assemblies/UIA stay warm in the agent, so actions are in-process:
expected sub-second per action, screenshot ~1s (PNG over tunnel).
**Live measured 2026-12-13 (via relay host, VM direct path flapping):**
windows 0.86–0.92s wall (agent-side 41–51ms), batch5 2.84s,
shot 2560×1600 3.0s, legacy same-day 14.7s. Re-verified same day:
ping 0.84s, windows 1.01s, batch5 2.60s, shot 1.98s, no console
window on screen (window list + screenshot checked). Relay: forward a local
port via a same-tailnet relay host to PC:22, set PC_SSH_RELAY_PORT=<port>.
Installer writes chunked base64 (cmd.exe 8191-char cap). `PC_TIMING=1` prints per-action wall +
agent-side ms to stderr.

Install / uninstall / status (idempotent, silent, one shot over SSH):

```bash
python3 pc-control/install-agent.py install
python3 pc-control/install-agent.py status
python3 pc-control/install-agent.py uninstall
python3 pc-control/pc.py agent-status
```

**Fallback:** if the agent is down/unreachable/token-mismatched, pc.py
automatically uses the legacy one-shot path (15–45s per command, SSH
roundtrips dominate) and notes it on stderr. Agent-reported errors
(element not found etc.) do NOT fall back. `--legacy` / `PC_LEGACY=1`
forces the old path; `--no-fallback` fails fast instead. Batch related
steps into one `batch` call (JSON array on stdin, one connection) or
one `ps` call instead of many single clicks.

## Commands

```bash
PC=pc-control/pc.py
python3 $PC shot [out.png]          # screenshot -> PNG (default /tmp/pc-shot-<ts>.png)
python3 $PC click X Y [--double]    # physical-pixel coords, read off a shot
python3 $PC type "文本"              # clipboard paste (Chinese-safe), restores clipboard
python3 $PC key "{ENTER}"           # SendKeys syntax: ^v, {F11}, ^0, #{UP}...
python3 $PC open "E:\steam\steam.exe"   # launch in his desktop, verify Console session
python3 $PC windows                 # processes with window titles
python3 $PC activate 微信            # bring window to front by title substring
python3 $PC uia Weixin [名字片段]     # dump UIA elements: type, name, rect, focusable
python3 $PC focus-edit chrome 消息   # UIA SetFocus by exact element name
python3 $PC invoke Weixin 进入微信    # UIA InvokePattern by exact element name
python3 $PC ps "<powershell>"       # run in desktop session, capture output
python3 $PC ssh "<cmd>"             # plain SSH (session 0, no GUI)
python3 $PC agent-status            # ping resident agent (fast path health)
echo '[{"cmd":"activate","title":"微信"},{"cmd":"click","x":920,"y":965},
       {"cmd":"type","text":"hi"},{"cmd":"key","keys":"{ENTER}"},
       {"cmd":"shot","out":"/tmp/wx.png"}]' | python3 $PC batch
                                    # many actions, one connection, fast
```

## How it works

- Fast path: resident agent (above). Same action semantics and output
  strings as legacy; `open` verifies the process landed in a non-zero
  session; agent is single-instance (mutex), logs to
  `%LOCALAPPDATA%\MusePcAgent\agent.log`, `shutdown` cmd for uninstall.
  Why PowerShell, not Python: zero install dependency on his PC and
  UIA/clipboard/SendKeys are native; warm process removes the per-call
  Add-Type cost that made one-shots slow.
- Legacy path (fallback): SSH to `<windows-user>@<pc-tailnet-ip>` (his PC on his tailnet) through
  `~/workspace/tools/tailscale-connect-proxy.py` as ProxyCommand (reads
  `HTTPS_PROXY`, swaps to port 3130, CONNECTs; credentials never printed).
  sshd on his PC autostarts; firewall `OpenSSH-Server-In-TCP` is
  tailnet-only (`100.64.0.0/10`); VM key in `administrators_authorized_keys`.
- GUI work: the .ps1 is base64-written to his `%TEMP%` over SSH (avoids all
  quoting/encoding traps), run via a one-shot `schtasks /create ... /it`
  task (interactive = his desktop session), output read back as base64,
  task and temp files deleted. Unique names per run.
- **Windowless guarantee (2026-12-11, he complained — never regress):**
  the scheduled task launches `wscript.exe` with a tiny .vbs that starts
  PowerShell via `WScript.Shell.Run cmd, 0, False` (window style 0 =
  SW_HIDE), so no console window ever appears on his screen. Launching
  `powershell.exe -WindowStyle Hidden` straight from schtasks still
  flashed a console frame — that is what he saw popping up. The only
  window that may appear is the app he asked to open (`open` command)
  or the window `activate` brings to front.
- Screenshot: `System.Drawing` CopyFromScreen -> PNG in %TEMP% -> base64
  over SSH -> decoded locally. Click: user32 `SetCursorPos` + `mouse_event`.
  Typing Chinese: save clipboard, `Set-Clipboard`, SendKeys `^v`, restore.

## Traps (all verified 2026-12-11, do not rediscover)

1. **Session 0**: plain SSH (and GUI apps launched from it) land in
   session 0 — invisible on his screen. Anything visual must go through
   the schtasks /IT route (pc.py does this for everything except `ssh`).
2. **DPI**: screen is 2560×1600 physical at 150% scaling. PowerShell must
   call `SetProcessDPIAware()` before anything else, or screenshots come
   back logical 1707×1067 and click coordinates miss by 1.5×. With it,
   shot = 2560×1600 and click coords are the shot's physical pixels.
   UIA rects are physical pixels too.
3. **Quoting**: never inline Chinese or nested quotes into an SSH command
   line — cmd.exe will eat it. Base64 the whole script (pc.py does).
   PS 5.1 `WriteAllText` with `[Text.Encoding]::UTF8` adds a BOM; pc.py
   uses `UTF8Encoding($false)`.
4. **`timeout /t` fails under SSH** ("Input redirection is not
   supported"). Sleep locally instead.
5. **Activate by handle, not AppActivate**: `WScript.Shell.AppActivate`
   by title substring returned False with WeChat open behind Chrome
   (2026-12-11). pc.py's `activate` matches title substring OR process
   name, restores if minimized, then `AttachThreadInput` + Alt-key
   foreground unlock + `SetForegroundWindow`, and verifies
   `GetForegroundWindow()` actually became the target before returning
   True. `windows` first if unsure what's open.
6. **UIA beats coordinates** when elements have names: Chrome's Muse
   chat input is an Edit named `消息`; WeChat exposes buttons （进入微信，
   通讯录， chat rows). `uia <proc> [filter]` to inspect, then
   `focus-edit` / `invoke`. Coordinates from a fresh `shot` are the
   fallback — re-shoot after any window move/resize, coords go stale.
7. **Enter sends** in both WeChat PC and Muse web chat. Paste, verify
   with a shot if unsure, then `key "{ENTER}"`.
8. **Agent live-verified 2026-12-13:** installed on the real PC,
   healthy in the desktop session, no console window on screen;
   real timings in the fast-path section above. If the agent is
   unreachable pc.py falls back to legacy (stderr note).

## Standing rules

- **Never mention terminal/CLI mechanics to the owner in reports**
  (2026-12-11, his explicit order: popping terminal windows hurt his
  eyes and he doesn't want to hear about them). Report results only —
  what opened, what was sent, what the screen shows. No command names,
  no script/schtasks/SSH talk in user-facing text.
- Background work on his PC stays **silent** — no sound, ever, unless he
  explicitly asked for the thing that makes sound (e.g. opening Steam).
- Never open Facebook/Instagram in his logged-in local Chrome.
- His username / real name / school never go into public posts; mask
  terminal output cards.
- Sending messages as him (WeChat, Muse chat) only when he asked for
  that message; content he dictates goes verbatim.
- Restore what you disturb: if you fullscreen/zoom/resize his windows
  while hunting for an input, put it back (`key "{F11}"`, `key "^0"`).

## Worked examples (all done live 2026-12-11)

Open Steam on his desktop:

```bash
python3 $PC open "E:\steam\steam.exe"     # verified PID in Console session
```

Send a WeChat message to himself (<your-wechat-name>):

```bash
python3 $PC open "D:\Weixin\Weixin.exe"   # login screen if not logged in
python3 $PC shot /tmp/wx.png              # read button coords off the shot
python3 $PC click 1280 927                # 进入微信 (or: invoke Weixin 进入微信)
python3 $PC shot /tmp/wx2.png             # find the chat row
python3 $PC click 920 965                 # open <your-wechat-name> chat
python3 $PC type "卧槽，我是你的电脑，我在微信上给你发消息了"
python3 $PC key "{ENTER}"
python3 $PC shot /tmp/wx3.png             # verify green bubble landed
```

Message Muse chat from his PC (the computer talks to the agent):

```bash
python3 $PC activate Muse
python3 $PC focus-edit chrome 消息
python3 $PC type "卧槽，我是你的电脑，我自己给你发消息了"
python3 $PC key "{ENTER}"
```

Put a file on his desktop and open it in front of him:

```bash
python3 $PC ps "[IO.File]::WriteAllText((Join-Path \$env:USERPROFILE 'Desktop\提示词.txt'),'内容',(New-Object Text.UTF8Encoding(\$false)))"
python3 $PC open "notepad.exe"   # then activate + type, or open the file via ps Start-Process
```

## Device profile + standing rules

Keep a local `profile.json` (never commit it): display size/scaling,
app paths, verified click coords, windowless-launch rule. Update it
with every verified layout fact.

Standing rules: one-shot completion (batch whole tasks into one
connection), request-to-landing under one minute, no random popups,
silent, single driver per machine. On PC return: verify windowless
launch, install resident agent, measure real speed, check direct
vs relay. Entry-blocked triage: machine online + tailnet up + port
22 timeout (not refused) = firewall drop; typical trap is OpenSSH
Server allowed on Private profile only while the tailnet adapter is
Public. See `manuals/troubleshooting.md`.
