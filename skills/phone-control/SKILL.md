---
name: phone-control
description: Control Thornton's Android phone (vivo v2301a, WeChat small account) with one command per action — screenshot, tap, swipe, type Chinese, open apps, UIA element dump, tap by text. Android mirror of pc-control. Use whenever he asks to operate his phone / 微信小号 / 安卓机.
---

# Phone Control Toolkit

`~/workspace/tools/phone-control/phone.py` — stdlib-only Python CLI,
mirroring pc.py. ADB (platform-tools 37.0.3) lives in
`~/workspace/tools/phone-control/platform-tools/`; state (phone IP,
connect port, paired flag) in `state.json` beside it.

Channel: phone is on his tailnet as **v2301a = <phone-tailnet-ip>** (joined
2026-12-11). The VM reaches the tailnet only via the runtime proxy
port 3130 CONNECT; ADB can't use an HTTP proxy, so phone.py runs a
detached local TCP forwarder (127.0.0.1:15555 connect / 15556 pair)
relaying through the tunnel to the phone's wireless-debugging port.
Forwarder target changes are detected via `.fwd-<port>.json` markers
and the old forwarder is killed/restarted automatically.

## One-time setup (Thornton's hands, then never again)

1. Phone: Settings → About phone → tap 版本号 7× (developer mode).
2. Settings → search 开发者选项 → open it → enable **无线调试**
   (Wireless debugging), allow the prompt.
3. Tap 无线调试 itself → **使用配对码配对设备** → phone shows a
   6-digit code and an IP:port (LAN IP — ignore the IP, we dial the
   tailnet IP with that port).
4. Thornton sends code + pairing port in chat, then:
   `phone.py pair <port> <code>`
5. Back on the 无线调试 main screen there's a different IP:port
   (the connect port): `phone.py connect <connect-port>`

Pairing survives reboot. The **connect port changes** on reboot and
when toggling wireless debugging: just re-run `connect <new-port>`
with the port currently shown. No re-pairing needed.

## Commands

```bash
PH=~/workspace/tools/phone-control/phone.py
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
and installs/enables it. **Only run after Thornton agrees in chat** —
it swaps his keyboard while active. After a typing session, restore
with `ime-restore` unless he says leave it.

## Worked example: WeChat small account sends a message

```bash
python3 $PH open 微信
python3 $PH shot /tmp/wx.png        # see where we are
python3 $PH tap-text "x的小基地"     # or click coords off the shot
python3 $PH click <input-x> <input-y>
python3 $PH type "消息内容"
python3 $PH tap-text "发送"          # WeChat phone: send button, not Enter
python3 $PH shot /tmp/wx2.png       # verify bubble landed
python3 $PH ime-restore
```

## Pitfalls

- **Screen must be awake and unlocked** for shot/click/type/uia.
  Keep the phone charging; set screen timeout long. `key WAKEUP`
  wakes, but a PIN/pattern lock still blocks — Thornton unlocks.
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

- **Never mention terminal/CLI mechanics to Thornton in reports.**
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

## Eyes: structured screen sharing (2026-12-11, Thornton's order)

Vision is the **UI structure**, not screenshots. Screenshots are the
fallback for tree-blind surfaces (games/video/canvas, WeChat chat view).

```bash
python3 $PH screen            # front app + top elements (one dump)
python3 $PH see [文字]         # compact element list, text first
python3 $PH see --cached      # instant: read state file, no dump
python3 $PH state             # same, full summary
python3 $PH find "发送"        # element bounds/center by text
python3 $PH wait-text "发送" 30 # poll until text appears
python3 $PH watch             # continuous structure feed: polls tree,
                              # keeps screen-state.json always current,
                              # prints only changes (run detached)
python3 $PH eyes [watch]      # resident muse-eyes APK stream (instant,
                              # event-driven) once installed+enabled
python3 $PH tap-text "发送"    # see -> tap by label, no coords needed
```

Workflow: `see`/`state` → `tap-text` → `wait-text` → verify with
`screen`. Only `shot` when the tree is blind.

Measured 2026-12-11 on his phone: one uiautomator dump ≈ 4–10s
(relay variance; dump itself is the cost), so polling `watch`
refreshes every ~5–10s. `state`/`see --cached` read in <0.1s.
The resident accessibility APK (muse-eyes, socket :27183, token in
`eyes-token.txt` 0600) pushes changes event-driven — no dump cost;
install/enable needs Thornton's go-ahead (see EYES-APK.md).

Disk hygiene: `shot` writes ONE rolling file (`/tmp/phone-eye.png`,
overwritten every time; `--jpg` = half-size JPEG ~70KB vs PNG
~480KB). Never timestamped screenshot piles. State file is ~8KB,
overwritten atomically.

App launching: `open` resolves the launcher component + `am start`
(monkey silently no-ops from Settings on vivo/Android 16). vivo
应用分身： `open 微信` taps 微信 in the resolver, `open 微信小号`
taps Ⅱ·微信 (the clone). Verified front via tree/activity, no shot.

Known tree blindness: WeChat main UI returns an empty uiautomator
tree (0 elements) — use `windows`/`screen` package check + rolling
`shot --jpg` there until the resident eyes APK is enabled
(accessibility sees what uiautomator cannot).

## Speed (2026-12-11, Thornton: request→done under 1 minute)

- `batch "open 微信小号; see; tap-text 发送; wait-text 已发送 20"` —
  many actions, ONE process, ONE warm connection, per-step timings.
  Always batch multi-step work; never one process per action.
- `keepalive [20]` — hold adb connection warm (echo every 20s,
  auto-reconnect) so first action isn't cold. Run detached.
- `ping [n]` — route latency proof. Measured 2026-12-11: tunnel
  CONNECT 565–786ms, adb shell echo RTT median 754ms → relayed/slow
  path (direct would be tens of ms). Batching + resident eyes are
  how we stay fast despite the route; if RTT drops, everything
  speeds up for free.
- Cost model measured: shell echo ~0.75s, uiautomator dump 4–10s
  (the bottleneck), state-file read <0.1s, resident eyes snapshot
  ~route RTT only. Screenshot PNG ~480KB / half-size JPG ~70KB,
  single rolling file.
- E2E target: open→see→tap→type in one batch, well under 60s.

## Touch-point gestures (2026-12-11, Thornton: 人手操控的感觉）

Gestures are compiled into ONE on-device script of
`input motionevent DOWN/MOVE/UP` calls — one tunnel round trip per
gesture, timing executed on the phone. Paths carry a velocity curve
(ease-out flick / ease-in fling / ease-in-out drag), a smooth
perpendicular hand-wobble (±3px, zero at both ends), and non-uniform
point spacing. Route evaluation: `input swipe` is linear/robotic
(kept only as the name — `swipe` now runs the human path);
`sendevent` raw needs root (denied on this ROM, /dev/input is
root:input); accessibility `dispatchGesture` in the muse-eyes APK
is the true touch channel (multi-touch pinch) once installed.

```bash
python3 $PH tap X Y                    # human tap, ~90ms press, jitter
python3 $PH flick up [900] [280]       # thumb scroll / next video
python3 $PH fling X1 Y1 X2 Y2 [180]    # accelerating throw, momentum
python3 $PH swipe X1 Y1 X2 Y2 [300]    # eased swipe
python3 $PH longpress X Y [600]
python3 $PH drag X1 Y1 X2 Y2 [900]     # hold-pickup, slow move, settle
python3 $PH pinch X Y [0.5] [500]      # eyes APK only (multi-touch)
python3 $PH gesture "x1,y1 x2,y2 x3,y3 [ms]"   # free-form waypoint path
python3 $PH warm                       # warm-up + latency print
python3 $PH profile [--refresh]        # device profile (see below)
# batch DSL accepts all of the above: batch "warm; flick up; sleep 2; flick up"
```

Measured live 2026-12-11 in WeChat 视频号： tap 0.51–0.73s wall,
flick 900px 1.37–1.85s, swipe 1.47s, warm echo 0.51s — all include
the relay-route RTT (~0.5–0.75s floor; direct path would cut most of
it). Gesture execution itself is 180–350ms on-device; the rest is
route + per-call device cost. Batch of 6 steps: 9.4s total.

**Canvas/game apps need press-taps (2026-12-12, xiangqi vs AI).**
Games render on canvas: eyes `see` returns 0 elements, board read
from screenshots only, grid coords calibrated from a full shot and
verified against the game's own selection dots before moving.
Plain `input tap` and eyes `click` are ignored by the game (no
piece selection, dialog/menu buttons dead); drag-to-move also
fails. Use a timed same-point press: `input swipe X Y X Y 150`
(120–200ms). A move is two presses: select piece (screenshot-
confirm selection), then press target square; verify the move
counter incremented — unchanged counter = move did not land
(selection failed / illegal target silently ignored / channel
down; classify before retrying). Touch layer can freeze mid-game
(screen alive, clock ticking, zero tap feedback): kill and
relaunch, unfinished-game dialog resumes the position. Full
record: `manuals/troubleshooting.md` game section.

## Device profile — environment familiarity

`~/workspace/tools/phone-control/profile.json` (refresh from device:
`phone.py profile --refresh`): screen 1260×2800 @560dpi; users
0=机主 / 666=XSpace / 999=应用分身 (WeChat clone = user 999,
label Ⅱ·微信）; verified WeChat coords (tabs y=2620: 微信 185 /
通讯录 475 / 发现 785 / 我 1100; 发现→视频号 630,560; chat input
565,2615; 发送 1150,2615; back 70,190); IME restore target
（微信输入法）; gesture tuning (jitter 3px, 14 points). Commands read
the profile so actions land first try; update it whenever a layout
fact is verified live. PC twin: `~/workspace/tools/pc-control/profile.json`.

## Standing rules added 2026-12-11 (Thornton)

- Know both machines' environments better over time; keep profiles
  current with every verified fact.
- One-shot completion: batch a whole task into one warm connection;
  request→landing under one minute.
- High control volume, no random popups, silent. Touch-point feel:
  like a hand on the phone, not a robot tapping coordinates.
- Keep the connection warm (`keepalive` detached during active
  work, `warm` before a burst) so no action pays cold-start.

## Speed first + no-repeat (2026-12-11 05:50/05:55, Thornton hard rules)

- **SPEED IS THE FIRST STANDARD.** Command→landed **≤45s hard cap**,
  routine target seconds. `batch` enforces the budget (aborts with
  route-switch advice); every step timed. Debugging exists to get
  faster. Borrowed from GitHub: scrcpy (Genymobile) — encode at the
  source, ship small data; openatx/uiautomator2 + minicap/minitouch
  — resident on-device agent channel instead of per-action adb.
- **Eyes are part of Muse by default** (resident muse-eyes APK
  installed + accessibility ON, verified 2026-12-11): structure
  first, always. Screenshot only for tree-blind video surfaces and
  then ONLY the small on-device JPEG (`shot` default = eyes agent
  takeScreenshot→downscale→JPEG, tens of KB). Full-res PNG over the
  relay measured ~40s — banned except `--full` on explicit need.
  Video playback page = 0 structure elements (pure video surface);
  record it with `record <seconds>` (on-device H.264 screenrecord
  720×1600, small MP4 pull; 5s clip = 20KB, 9.5s total measured).
  NOTE: eyes `shot` cmd needs the rebuilt APK; vivo install
  intercept demands Thornton's identity verification （继续安装需
  身份验证） — his fingerprint/password, never bypass. Until he
  taps it, `shot` falls back to screencap small-JPEG (~24–45s).
- **Default WeChat = 微信2** (clone, user 999, KK). `open 微信`
  goes straight to the clone; only `open 微信大号` means user 0.
  System default set 2026-12-11 （应用分身→微信→默认使用→分身应用）:
  no 微信1/微信2 chooser ever. Verified: open 3.67s, no popup
  (was 11.3s with chooser auto-tap).
- **NO REPEAT OPERATIONS** (05:55): one pass, land it perfectly,
  nothing popping around on his phone. Mechanism: eyes-confirm
  current state BEFORE acting, then one batch; already in target
  state = don't tap again; install/chooser popups pre-handled so
  they never flash on screen; a failed action gets diagnosed
  before any retry, never blind-retry; **parent and child agents
  never drive the same phone concurrently** (2026-12-11 collision:
  parent tapped share while child reinstalled eyes — intercept page
  ate the share tap). One driver at a time, hand over explicitly.

## 2026-12-12 双路通道与中转恢复

- 眼睛隧道与 ADB 无线调试互相独立，一条断另一条可能活，
  分别探活再下结论。眼睛活可看屏点按；ADB 活可推图/shell。
- VM→手机新连接断、同 tailnet 云端机能探到手机时，
  `ssh -L` 经云端机中转 ADB 端口恢复推图与操控
  （2026-12-12 实测换头像成功）。
- 无线调试端口会变：connect 失败先分型
  （端口变/尾麟没开/VM 路径断）再动手，不盲重试。
- screencap 多显示警告走 stderr，截图落盘 pull 或 exec-out，
  不让警告污染图片。推图后发媒体扫描广播再进相册选择器。
- 单驱动铁律不变：跨窗口转派任务回执原窗口，批量逐项报。

**Touch injection default (2026-12-12, root-caused).** adb shell
`input` injection (tap / same-point swipe press / motionevent
DOWN-UP) fails mid-session on canvas board layers: menus respond,
board ignores, no selection dots, move counter unchanged; kill/
relaunch or cache-clear only revives briefly. Eyes APK
`dispatchGesture` tap is stable — verified 3 consecutive moves,
then a full 83-move winning game with zero board-layer failures.
`phone.py click/tap` therefore default to eyes dispatchGesture
(~100ms, 0.42–0.55s wall), adb input only as fallback; eyes
commands must not depend on direct ADB being up. `sendevent`
raw touch needs root (denied), not needed. If a piece won't
select, change piece or nudge coords — never blind-retry the
same coordinate. Full record: `manuals/troubleshooting.md`
touch-injection section.

## Heal / slots / port discovery (2026-12-13)

- **heal.py is the recovery layer**: `check` (dual-route
  probe: eyes + adb separately, one down != phone down),
  `relay` (SSH -L via same-tailnet relay host when the VM
  direct path dies), `eyes_recover` (force-stop eyes +
  accessibility off->on + snapshot elements>0 verify).
  Local relay ports are allocated by sequential pair trial
  from 15560 upward, skipping occupied pairs, writing the
  winning pair to state; never kill an occupant you did
  not spawn (exact PID + cmdline check only).
- **Eyes slot exhaustion**: old APK has 4 connection slots
  and no SoTimeout; half-open dead connections from relay
  flaps fill all slots (snapshot cache alive, gesture/ping
  dead, one 51s stall cost a whole game round). Recover
  via adb: force-stop + accessibility restart. Root fix is
  APK v1.2 (slots 8 + SoTimeout 60s), source in repo,
  install needs the owner's identity verification tap.
- **Wireless-debugging port discovery**: connect port
  rotates on reboot/toggle (recorded 37477 -> 39689).
  heal scans the ephemeral range via the relay host and
  adb-verifies each candidate (open port != adb); full
  scan 44.6s, known-port verify 0.9s. Pairing survives;
  no re-pairing for a port change.
- **Clash TUN kills both routes**: a TUN-mode proxy app on
  the phone grabs the tailnet traffic (single VPN slot);
  adb + eyes die together while the phone is alive.
  Classify as owner-side VPN preemption, do not blind-retry
  heal relay, do not report phone offline. Driving rule:
  no Clash TUN while driving; wireless debugging stays on
  (adb_wifi_enabled=1, 7-day timeout, wifi_sleep=2,
  always-on VPN + whitelist) -- the "wireless must not
  drop" requirement.
- **Visible touch points (games)**: `show_touches=1` +
  `pointer_location=1` makes touch dots and the coordinate
  bar visible on screen for owner verification; read back
  both values after setting. Cost: the coordinate bar can
  cover top-of-screen buttons.
- **heal main-port trap (bug, 2026-12-13)**: if relay main
  port 15557 is held by our own ssh mux forwarding, heal
  judged the occupant "not mine" and refused takeover,
  stalling recovery. Correct path: fall through to the
  sequential pair allocator and hang a fresh pair instead
  of stopping at the main port.
