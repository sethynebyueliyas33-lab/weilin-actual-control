---
name: phone-control
description: Control the owner's Android phone (vivo <android-phone>, WeChat small account) with one command per action — screenshot, tap, swipe, type Chinese, open apps, UIA element dump, tap by text. Android mirror of pc-control. Use whenever he asks to operate his phone / 微信小号 / 安卓机.
---

# Phone Control Toolkit

`phone-control/phone.py` — stdlib-only Python CLI,
mirroring pc.py. ADB (platform-tools 37.0.3) lives in
`phone-control/platform-tools/`; state (phone IP,
connect port, paired flag) in `state.json` beside it.

Channel: phone is on his tailnet as **<android-phone> = <phone-tailnet-ip>** (joined
2026-12-11). The VM reaches the tailnet only via the runtime proxy
port 3130 CONNECT; ADB can't use an HTTP proxy, so phone.py runs a
detached local TCP forwarder (127.0.0.1:15555 connect / 15556 pair)
relaying through the tunnel to the phone's wireless-debugging port.
Forwarder target changes are detected via `.fwd-<port>.json` markers
and the old forwarder is killed/restarted automatically.

## One-time setup (the owner's hands, then never again)

1. Phone: Settings → About phone → tap 版本号 7× (developer mode).
2. Settings → search 开发者选项 → open it → enable **无线调试**
   (Wireless debugging), allow the prompt.
3. Tap 无线调试 itself → **使用配对码配对设备** → phone shows a
   6-digit code and an IP:port (LAN IP — ignore the IP, we dial the
   tailnet IP with that port).
4. the owner sends code + pairing port in chat, then:
   `phone.py pair <port> <code>`
5. Back on the 无线调试 main screen there's a different IP:port
   (the connect port): `phone.py connect <connect-port>`

Pairing survives reboot. The **connect port changes** on reboot and
when toggling wireless debugging: just re-run `connect <new-port>`
with the port currently shown. No re-pairing needed.

## Commands

```bash
PH=phone-control/phone.py
python3 $PH pair <port> <code>     # once; code from phone screen
python3 $PH connect [port]         # connect / update connect port
python3 $PH status                 # pairing, model, Android, battery
python3 $PH shot [out.png]         # screenshot PNG (screen must be on)
python3 $PH click X Y              # tap, coords read off a shot
python3 $PH swipe X1 Y1 X2 Y2 [ms] # swipe/scroll (default 300ms)
python3 $PH type "文本"             # Chinese via ADBKeyboard (see below)
python3 $PH key ENTER              # HOME/BACK/ENTER/POWER/RECENTS/... or code
python3 $PH open 微信               # app by name （微信/抖音/b站/网易云/qq/支付宝/设置/尾麟） or package
python3 $PH windows                # current focus + top activity
python3 $PH uia [文字片段]          # element dump: class, text, bounds, center
python3 $PH tap-text "发送"         # find element by text, tap its center
python3 $PH shell "<cmd>"          # raw adb shell
python3 $PH install-ime            # ADBKeyboard for Chinese typing
python3 $PH ime-restore            # give him his keyboard back
```

Every command auto-starts the forwarder and reconnects ADB if needed.

## Chinese typing

`input text` cannot type Chinese. phone.py routes:
1. **ADBKeyboard** if installed: broadcast `ADB_INPUT_B64`, auto-enables
   the IME, remembers his previous keyboard for `ime-restore`.
2. ASCII-only fallback via `input text`.
3. Chinese without ADBKeyboard → clear error, nothing typed.

`install-ime` downloads ADBKeyboard.apk (senzhk/ADBKeyBoard v2.4-dev)
and installs/enables it. **Only run after the owner agrees in chat** —
it swaps his keyboard while active. After a typing session, restore
with `ime-restore` unless he says leave it.

## Worked example: WeChat small account sends a message

```bash
python3 $PH open 微信
python3 $PH shot /tmp/wx.png        # see where we are
python3 $PH tap-text "<your-group-name>"     # or click coords off the shot
python3 $PH click <input-x> <input-y>
python3 $PH type "消息内容"
python3 $PH tap-text "发送"          # WeChat phone: send button, not Enter
python3 $PH shot /tmp/wx2.png       # verify bubble landed
python3 $PH ime-restore
```

## Pitfalls

- **Screen must be awake and unlocked** for shot/click/type/uia.
  Keep the phone charging; set screen timeout long. `key WAKEUP`
  wakes, but a PIN/pattern lock still blocks — the owner unlocks.
- **vivo battery killer**: whitelist Tailscale （尾麟） in
  Settings → Battery → background power consumption, and allow
  autostart, or the tailnet link dies when the screen sleeps.
  Same for WeChat if messages must arrive while idle.
- **Wireless debugging port rotates** on reboot/toggle (see setup).
  `status` says DOWN with the fix in the message.
- **Pairing dialog times out** and the code is single-use; if pairing
  fails, reopen 使用配对码配对设备 for a fresh code+port.
- **UIA dump is slow-ish** (1–3s) and WeChat's tree is shallow in chat
  views; coordinates from a fresh `shot` are the fallback. Re-shoot
  after any navigation — coords go stale.
- **Enter does not send** in WeChat phone (unlike PC). Tap 发送.
- Tailscale must be ON on the phone (green dot in admin list);
  grey = unreachable, same as the laptop lesson 2026-12-11.

## Standing rules (same as pc-control)

- **Never mention terminal/CLI mechanics to the owner in reports.**
  Results only: what opened, what was sent, what the screen shows.
- Background work on his phone stays **silent** — no sound, no
  vibration-triggering actions unless he asked for that thing.
- Sending messages as him (WeChat small account) only when he asked
  for that message; dictated content goes verbatim.
- Don't install anything on his phone (incl. ADBKeyboard) without his
  go-ahead in chat.
- Restore what you disturb: keyboard (`ime-restore`), screen state.

## Verification state (2026-12-11)

Built while pairing was still in progress; **no live phone test yet**
(no pairing code received — do not pair/touch the phone without it).
Mock evidence: `tests/test_phone.py` 8/8 pass (forwarder relay
round-trip, tunnel CONNECT request shape, UIA XML parsing, maps,
adb binary present); adb 1.0.41 / platform-tools 37.0.3 runs;
`status` reports DOWN cleanly pre-pairing. First live session:
pair → connect → read-only `status`/`windows`/`shot`/`uia`, record
real timings here.
