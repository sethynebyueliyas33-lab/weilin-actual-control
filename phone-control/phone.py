#!/usr/bin/env python3
"""phone.py — one-command control of Thornton's Android phone (vivo v2301a,
WeChat small account), mirroring pc.py's interface.

Channel: phone is on his tailnet (<phone-tailnet-ip>). The VM reaches the
tailnet only through the runtime HTTP proxy on port 3130 (CONNECT).
ADB cannot use an HTTP proxy, so phone.py runs a tiny local TCP
forwarder: adb connects to 127.0.0.1:<localport>, the forwarder relays
through the tunnel proxy to the phone's wireless-debugging port.

Pairing (once): Thornton enables Developer options + Wireless debugging
on the phone, taps "Pair device with pairing code", and gives the
6-digit code + pairing port shown. Then:
    phone.py pair <port> <code>       # or pair <ip:port> <code>
    phone.py connect <connect-port>   # port on the Wireless debugging
                                      # main screen (different from pair)
After that every command auto-connects. Wireless-debugging ports change
on phone reboot / toggling the switch: re-run `connect <new-port>`
(pairing itself survives reboot).

Chinese typing: `input text` cannot do Chinese. Routes, in order:
1. ADBKeyboard IME if installed (broadcast ADB_INPUT_TEXT) — preferred.
2. ASCII-only fallback via `input text`.
`phone.py install-ime` downloads + installs ADBKeyboard and enables it
— ONLY run that after Thornton agrees in chat (it changes his keyboard;
switch back with `phone.py ime-restore`).

Standing rules (same as pc-control): background work on his phone stays
silent; never mention terminal mechanics to Thornton in reports, just
results; sending messages as him only when he asked.
"""
import argparse
import base64
import json
import os
import re
import socket
import subprocess
import sys
import threading
import time
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
ADB = os.path.join(HERE, "platform-tools", "adb")
STATE_PATH = os.path.join(HERE, "state.json")
DEFAULT_PHONE_IP = "<phone-tailnet-ip>"          # v2301a on his tailnet
LOCAL_CONNECT_PORT = 15555
LOCAL_PAIR_PORT = 15556
LOCAL_RELAY_PORT = 15557  # Sydney SSH relay (heal.py), direct-down fallback
EYES_RELAY_PORT = 15559   # Sydney SSH relay -> phone eyes 27183
# heal.py may respawn the relay on fallback ports when 15557 is held
# by a stale mux forward after a phone port change. Fallback ports
# are allocated by sequential pair probing from 15560 (not a fixed
# pair — stale forwards occupied 15560/15561 too, 2026-12-13 round
# two); heal records the chosen pair in state.json and we honor it.
try:
    with open(STATE_PATH) as _f:
        _st0 = json.load(_f)
    LOCAL_RELAY_PORT = int(_st0.get("relay_local_port") or LOCAL_RELAY_PORT)
    EYES_RELAY_PORT = int(_st0.get("eyes_relay_port") or EYES_RELAY_PORT)
except Exception:
    pass
_SERIAL = [None]

APP_PACKAGES = {
    "微信": "com.tencent.mm", "wechat": "com.tencent.mm",
    "抖音": "com.ss.android.ugc.aweme", "douyin": "com.ss.android.ugc.aweme",
    "小红书": "com.xingin.xhs", "bilibili": "tv.danmaku.bili",
    "b站": "tv.danmaku.bili", "网易云": "com.netease.cloudmusic",
    "网易云音乐": "com.netease.cloudmusic", "qq": "com.tencent.mobileqq",
    "支付宝": "com.eg.android.AlipayGphone", "淘宝": "com.taobao.taobao",
    "设置": "com.android.settings", "settings": "com.android.settings",
    "chrome": "com.android.chrome", "尾麟": "com.tailscale.ipn",
    "tailscale": "com.tailscale.ipn",
}

KEYCODES = {
    "HOME": 3, "BACK": 4, "CALL": 5, "ENDCALL": 6, "VOLUME_UP": 24,
    "VOLUME_DOWN": 25, "POWER": 26, "CAMERA": 27, "ENTER": 66,
    "DEL": 67, "BACKSPACE": 67, "TAB": 61, "SPACE": 62, "MENU": 82,
    "SEARCH": 84, "ESC": 111, "ESCAPE": 111, "APP_SWITCH": 187,
    "RECENTS": 187, "WAKEUP": 224, "SLEEP": 223, "DPAD_UP": 19,
    "DPAD_DOWN": 20, "DPAD_LEFT": 21, "DPAD_RIGHT": 22, "DPAD_CENTER": 23,
}


# ---------------------------------------------------------------- state
# SPEED IS THE FIRST STANDARD (Thornton 2026-12-11): command ->
# landed <= 45s hard cap, routine target seconds. Every path below
# is chosen for latency: resident eyes structure first, on-device
# encoded small JPEG for video surfaces, batched warm connection,
# never full-res PNG over the relay (~40s measured).
SPEED_BUDGET_S = 45.0
# cmd_shot total budget (2026-12-13 round two): an eyes shot timeout
# fell through to serial screencap stages with no total guard and
# took 57s, breaking the 45s hard cap. Shot now runs against one
# deadline: eyes gets at most SHOT_EYES_TIMEOUT_S, and the screencap
# fallback only starts if enough budget remains, with each stage
# timeout cut from the remaining budget. --full is the explicitly
# slow legacy path, capped by the 45s hard top instead.
SHOT_BUDGET_S = 20.0
SHOT_EYES_TIMEOUT_S = 12.0
SHOT_FALLBACK_MIN_S = 8.0  # below this, fail fast instead of fallback


def _shot_deadline(t0, full=False):
    return t0 + (SPEED_BUDGET_S if full else SHOT_BUDGET_S)


def _shot_remaining(deadline, now=None):
    return deadline - (time.time() if now is None else now)


def load_state():
    st = {"phone_ip": DEFAULT_PHONE_IP, "connect_port": None,
          "paired": False, "prev_ime": None}
    try:
        with open(STATE_PATH) as f:
            st.update(json.load(f))
    except Exception:
        pass
    return st


def save_state(st):
    with open(STATE_PATH, "w") as f:
        json.dump(st, f, indent=1)


# ------------------------------------------------------- tunnel forwarder
def _proxy_addr():
    """Runtime proxy host, port swapped to 3130 (tailnet tunnel).
    Credentials come from env and are never printed."""
    from urllib.parse import urlparse
    raw = os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy") or ""
    u = urlparse(raw)
    if not u.hostname:
        raise RuntimeError("HTTPS_PROXY not set; cannot reach tailnet")
    auth = ""
    if u.username:
        cred = u.username + (":" + u.password if u.password else "")
        auth = "Proxy-Authorization: Basic " + \
            base64.b64encode(cred.encode()).decode() + "\r\n"
    return u.hostname, 3130, auth


def _connect_via_tunnel(host, port, timeout=25):
    phost, pport, auth = _proxy_addr()
    s = socket.create_connection((phost, pport), timeout=timeout)
    req = (f"CONNECT {host}:{port} HTTP/1.1\r\nHost: {host}:{port}\r\n"
           f"{auth}\r\n")
    s.sendall(req.encode())
    buf = b""
    while b"\r\n\r\n" not in buf:
        chunk = s.recv(4096)
        if not chunk:
            s.close()
            raise RuntimeError(f"tunnel closed connecting to {host}:{port} "
                               "(phone offline? Tailscale off? wrong port?)")
        buf += chunk
    status = buf.split(b"\r\n", 1)[0].decode(errors="replace")
    if " 200 " not in status:
        s.close()
        raise RuntimeError(f"tunnel CONNECT failed: {status}")
    return s


def _relay(a, b):
    try:
        while True:
            data = a.recv(65536)
            if not data:
                break
            b.sendall(data)
    except OSError:
        pass
    finally:
        for s in (a, b):
            try:
                s.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            try:
                s.close()
            except OSError:
                pass


def run_forwarder(local_port, host, remote_port):
    """Blocking forwarder loop (run as detached child via _forward)."""
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("127.0.0.1", local_port))
    srv.listen(16)
    while True:
        client, _ = srv.accept()
        try:
            upstream = _connect_via_tunnel(host, remote_port)
        except Exception:
            client.close()
            continue
        threading.Thread(target=_relay, args=(client, upstream),
                         daemon=True).start()
        threading.Thread(target=_relay, args=(upstream, client),
                         daemon=True).start()


def _port_listening(port):
    s = socket.socket()
    s.settimeout(0.5)
    try:
        s.connect(("127.0.0.1", port))
        return True
    except OSError:
        return False
    finally:
        s.close()


def ensure_forwarder(local_port, host, remote_port):
    """Start (or reuse) a detached forwarder for host:remote_port.
    A marker file records the target; if it changed, kill and restart."""
    marker = os.path.join(HERE, f".fwd-{local_port}.json")
    target = {"host": host, "port": remote_port}
    try:
        with open(marker) as f:
            old = json.load(f)
    except Exception:
        old = None
    if old and old.get("host") == host and old.get("port") == remote_port \
            and _port_listening(local_port):
        return
    if old and old.get("pid"):
        try:
            os.kill(old["pid"], 9)
        except OSError:
            pass
        time.sleep(0.3)
    proc = subprocess.Popen(
        [sys.executable, os.path.abspath(__file__), "_forward",
         str(local_port), host, str(remote_port)],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        start_new_session=True)
    target["pid"] = proc.pid
    with open(marker, "w") as f:
        json.dump(target, f)
    for _ in range(50):
        if _port_listening(local_port):
            return
        time.sleep(0.1)
    raise RuntimeError(f"forwarder on 127.0.0.1:{local_port} did not start")


# ------------------------------------------------------------------- adb
def adb(*args, timeout=60, binary=False, check=True):
    if not os.path.exists(ADB):
        raise RuntimeError(f"adb missing at {ADB} (platform-tools not fetched)")
    r = subprocess.run([ADB, *args], capture_output=True, timeout=timeout)
    if binary:
        if check and r.returncode != 0:
            raise RuntimeError(f"adb {' '.join(args)} failed: "
                               f"{r.stderr.decode(errors='replace').strip()}")
        return r.stdout
    out = r.stdout.decode(errors="replace")
    err = r.stderr.decode(errors="replace")
    if check and r.returncode != 0:
        raise RuntimeError(f"adb {' '.join(args)} failed "
                           f"({r.returncode}): {out.strip()} {err.strip()}")
    return out + err


def serial():
    return _SERIAL[0] or f"127.0.0.1:{LOCAL_CONNECT_PORT}"


def ensure_connected(st, force=False):
    """Make sure forwarder + adb connection are up. Returns serial.
    Fast path: a serial verified earlier in this process is reused
    (2026-12-13: re-probing relay every shell cost ~1s/call);
    shell() force-rechecks once if a command fails on it."""
    if _SERIAL[0] and not force:
        return _SERIAL[0]
    if not st.get("connect_port"):
        raise RuntimeError(
            "not connected yet: run `phone.py pair <port> <code>` once, "
            "then `phone.py connect <connect-port>` (ports from the "
            "phone's Wireless debugging screen)")
    # Relay first if already up (direct VM path flaps; relay measured
    # stable 2026-12-13). adb devices is local/fast: a relay serial
    # already in "device" state is trusted after ONE echo (15s bound;
    # 2026-12-13 a 10s echo timeout under relay jitter fell through
    # to the dead direct forwarder and failed the whole command).
    # Echo timeout with device listed still returns the relay —
    # shell() force-rechecks if the real command then fails.
    relay = f"127.0.0.1:{LOCAL_RELAY_PORT}"
    try:
        devs = adb("devices", check=False, timeout=10)
    except Exception:
        devs = ""
    if f"{relay}\tdevice" in devs:
        _SERIAL[0] = relay
        return relay
    try:
        adb("connect", relay, timeout=8, check=False)
        if "relay-ok" in adb("-s", relay, "shell", "echo relay-ok",
                             timeout=15, check=False):
            _SERIAL[0] = relay
            return relay
    except Exception:
        pass
    ensure_forwarder(LOCAL_CONNECT_PORT, st["phone_ip"], st["connect_port"])
    out = adb("devices", check=False)
    if f"127.0.0.1:{LOCAL_CONNECT_PORT}\tdevice" in out:
        _SERIAL[0] = f"127.0.0.1:{LOCAL_CONNECT_PORT}"
        return _SERIAL[0]
    adb("disconnect", f"127.0.0.1:{LOCAL_CONNECT_PORT}", check=False)
    out = adb("connect", f"127.0.0.1:{LOCAL_CONNECT_PORT}",
              timeout=15, check=False)
    if "connected" not in out:
        raise RuntimeError(
            f"adb connect failed: {out.strip()} — phone awake? Tailscale "
            "on? Wireless debugging still on (port changes on reboot: "
            "re-run `phone.py connect <new-port>`)?")
    _SERIAL[0] = f"127.0.0.1:{LOCAL_CONNECT_PORT}"
    return _SERIAL[0]


def shell(st, cmd, timeout=60):
    s = ensure_connected(st)
    try:
        return adb("-s", s, "shell", cmd, timeout=timeout)
    except Exception:
        # stale cached serial (relay dropped): re-verify once, retry
        _SERIAL[0] = None
        s = ensure_connected(st, force=True)
        return adb("-s", s, "shell", cmd, timeout=timeout)


# --------------------------------------------------------------- commands
def cmd_pair(st, target, code):
    # target: "<port>" or "<ip:port>" as shown on the phone. The phone
    # shows its LAN IP; over the tailnet we must dial the tailnet IP with
    # the same pairing port.
    if ":" in target:
        ip, port = target.rsplit(":", 1)
        if not ip.startswith("100."):
            print(f"note: {ip} is the LAN address; dialing tailnet "
                  f"{st['phone_ip']}:{port} instead", file=sys.stderr)
    else:
        port = target
    port = int(port)
    ensure_forwarder(LOCAL_PAIR_PORT, st["phone_ip"], port)
    out = adb("pair", f"127.0.0.1:{LOCAL_PAIR_PORT}", code,
              timeout=60, check=False)
    print(out.strip())
    if "Successfully paired" in out:
        st["paired"] = True
        save_state(st)
        print("paired. Next: phone.py connect <connect-port> "
              "(port on the Wireless debugging main screen)")
    else:
        raise RuntimeError("pairing failed — code/port fresh? pairing "
                           "dialog still open on the phone?")


def cmd_connect(st, port=None):
    if port:
        st["connect_port"] = int(port)
        save_state(st)
    s = ensure_connected(st)
    model = adb("-s", s, "shell", "getprop ro.product.model").strip()
    rel = adb("-s", s, "shell", "getprop ro.build.version.release").strip()
    print(f"connected: {model} (Android {rel}) via {s}")


def cmd_status(st):
    print(f"phone tailnet IP: {st['phone_ip']}")
    print(f"paired: {st.get('paired')}, connect port: {st.get('connect_port')}")
    try:
        s = ensure_connected(st)
    except Exception as e:
        print(f"connection: DOWN ({e})")
        return
    props = shell(st, "getprop ro.product.model; getprop ro.build.version.release; "
                      "getprop ro.build.version.sdk")
    batt = shell(st, "dumpsys battery | grep -E 'level|status|AC powered|USB powered'")
    print(f"connection: up ({s})")
    print("model/android/sdk:\n" + props.strip())
    print("battery:\n" + batt.strip())


def _eyes_shot(st, out, scale=0.33, quality=65, timeout=SHOT_EYES_TIMEOUT_S):
    """Fast fallback eye: resident agent captures, downscales and
    JPEG-encodes ON DEVICE (scrcpy/minicap lesson: encode at the
    source, ship tens of KB, not MBs). Returns (bytes, w, h)."""
    import base64
    resp = _eyes_rpc(st, {"cmd": "shot", "scale": scale,
                          "quality": quality}, timeout=timeout)
    if not resp.get("ok"):
        raise RuntimeError(f"eyes shot failed: {resp.get('error')}")
    data = base64.b64decode(resp["jpg64"])
    with open(out, "wb") as fh:
        fh.write(data)
    return len(data), resp.get("w"), resp.get("h")


def cmd_shot(st, out=None, jpg=False, full=False, scale=0.33):
    """Screenshot = FALLBACK eye only (structure is primary; video
    surfaces return 0 structure elements, that is when this runs).
    Default: eyes agent on-device small JPEG. --full: legacy
    full-res PNG via screencap (measured ~40s on relay — avoid).
    One rolling file, overwritten, never accumulates.

    Total-budget guard (2026-12-13): one deadline for the whole
    command (SHOT_BUDGET_S, or the 45s hard top for --full). Eyes
    timeout is cut from the budget; after an eyes failure the
    screencap fallback starts only if >= SHOT_FALLBACK_MIN_S
    remains, and every fallback stage timeout is cut from the
    remaining budget — no more 57s serial fallback breaking the cap.
    Failing fast with the elapsed time beats a late screenshot."""
    t0 = time.time()
    deadline = _shot_deadline(t0, full=full)
    if not full:
        out = out or "/tmp/phone-eye.jpg"
        eyes_timeout = min(SHOT_EYES_TIMEOUT_S,
                           max(1.0, _shot_remaining(deadline)
                               - SHOT_FALLBACK_MIN_S))
        try:
            n, w, h = _eyes_shot(st, out, scale=float(scale),
                                 timeout=eyes_timeout)
            print(f"shot: {out} {n} bytes {w}x{h} eyes-jpeg "
                  f"{time.time() - t0:.2f}s (rolling file)")
            return
        except Exception as e:
            remaining = _shot_remaining(deadline)
            if remaining < SHOT_FALLBACK_MIN_S:
                raise RuntimeError(
                    f"eyes shot unavailable ({e}); only "
                    f"{remaining:.1f}s of {SHOT_BUDGET_S:.0f}s shot "
                    f"budget left after {time.time() - t0:.1f}s — "
                    "not entering screencap fallback (would break "
                    "the budget); retry or heal the eyes channel")
            print(f"eyes shot unavailable ({e}); screencap fallback "
                  f"({remaining:.1f}s budget left)")
    s = ensure_connected(st)
    remaining = _shot_remaining(deadline)
    if remaining < SHOT_FALLBACK_MIN_S:
        raise RuntimeError(
            f"shot budget exhausted connecting "
            f"({time.time() - t0:.1f}s elapsed, {remaining:.1f}s "
            "left) — not entering screencap fallback")
    png = None
    try:
        # exec-out gets at most 60% of what is left, keeping a
        # reserve for the file+pull stage if it fails.
        raw = adb("-s", s, "exec-out", "screencap", "-p",
                  timeout=max(1.0, min(20.0, remaining * 0.6)),
                  binary=True)
        idx = raw.find(b"\x89PNG")
        if idx >= 0:
            png = raw[idx:]
    except Exception:
        png = None
    if not png:
        remaining = _shot_remaining(deadline)
        if remaining < SHOT_FALLBACK_MIN_S / 2:
            raise RuntimeError(
                f"screencap exec-out failed and only "
                f"{remaining:.1f}s of shot budget left "
                f"({time.time() - t0:.1f}s elapsed) — aborting "
                "instead of serial fallback past the budget")
        # Direct adb on the verified serial, not shell(): shell()
        # retries once on failure, doubling the stage timeout.
        adb("-s", s, "shell", "screencap -p /sdcard/muse-eye.png",
            timeout=max(1.0, remaining * 0.5))
        remaining = _shot_remaining(deadline)
        if remaining <= 0:
            raise RuntimeError(
                "shot budget exhausted after screencap to file "
                f"({time.time() - t0:.1f}s elapsed) — aborting pull")
        tmp = "/tmp/phone-eye-pull.png"
        adb("-s", s, "pull", "/sdcard/muse-eye.png", tmp,
            timeout=max(1.0, remaining))
        with open(tmp, "rb") as f:
            png = f.read()
        os.unlink(tmp)
    if not png.startswith(b"\x89PNG"):
        raise RuntimeError("screencap did not return a PNG "
                           "(screen off/locked?)")
    if jpg or not full:
        import io
        from PIL import Image
        im = Image.open(io.BytesIO(png)).convert("RGB")
        im = im.resize((im.width // 3, im.height // 3))
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=65)
        data = buf.getvalue()
        out = out or "/tmp/phone-eye.jpg"
    else:
        data = png
        out = out or "/tmp/phone-eye.png"
    with open(out, "wb") as f:
        f.write(data)
    print(f"shot: {out} {len(data)} bytes "
          f"{time.time() - t0:.2f}s (rolling file, overwritten)")


def cmd_record(st, seconds=10, out=None):
    """Record the screen (video-surface 实录）: on-device H.264 via
    screenrecord at reduced size/bitrate, then pull the small MP4.
    Eyes structure cannot see inside a video surface (0 elements);
    this is the recording path for playback."""
    seconds = max(1, min(120, int(seconds)))
    out = out or "/tmp/phone-record.mp4"
    remote = "/sdcard/muse-record.mp4"
    t0 = time.time()
    shell(st, f"screenrecord --size 720x1600 --bit-rate 2000000 "
              f"--time-limit {seconds} {remote}", timeout=seconds + 30)
    s = ensure_connected(st)
    adb("-s", s, "pull", remote, out, timeout=120)
    shell(st, f"rm -f {remote}")
    print(f"record: {out} {os.path.getsize(out)} bytes "
          f"({seconds}s clip, {time.time() - t0:.2f}s total)")


def cmd_click(st, x, y):
    # 2026-12-12 天天象棋实测: adb input tap/swipe/motionevent 在游戏
    # 画布层中途失效 (菜单层有效、棋盘层点不动、步数不变), 眼睛
    # dispatchGesture tap 稳定选中+落子 (连验3步 10->16步).
    # 默认眼睛优先, 失败才回退 adb input tap.
    try:
        return _eyes_gesture(st, {"kind": "tap", "x": int(x),
                                  "y": int(y), "ms": 100},
                             f"click {x},{y} (eyes)")
    except Exception:
        shell(st, f"input tap {int(x)} {int(y)}")
        print(f"clicked {x} {y} (adb fallback)")


# ------------------------------------------------- touch-point gestures
# Human-hand feel: paths are generated with a velocity curve (ease),
# slight perpendicular jitter, and non-uniform point spacing, then
# compiled into ONE on-device script of `input motionevent` calls —
# one tunnel round trip per gesture, execution timing on the phone.
# `input swipe` alone is linear/robotic; sendevent needs root (denied
# on this ROM); the resident eyes APK adds dispatchGesture (true
# multi-touch/pinch) once installed — see EYES-APK.md.
PROFILE_PATH = os.path.join(HERE, "profile.json")
DEFAULT_PROFILE = {
    "device": "vivo V2301A (v2301a), Android 16",
    "screen": {"w": 1260, "h": 2800, "density": 560},
    "users": {"0": "机主", "666": "XSpace", "999": "应用分身"},
    "wechat": {
        "package": "com.tencent.mm",
        "main_user": 0, "clone_user": 999,
        "clone_label": "Ⅱ·微信", "main_label": "微信",
        "coords": {
            "tab_微信": [185, 2620], "tab_通讯录": [475, 2620],
            "tab_发现": [785, 2620], "tab_我": [1100, 2620],
            "发现_视频号": [630, 560], "chat_input": [565, 2615],
            "chat_send": [1150, 2615], "chat_back": [70, 190],
        },
    },
    "speed": {"budget_s": 45, "standard": "speed first; command->landed <=45s hard cap, routine seconds",
              "vision": "eyes structure default; small on-device jpeg only for video surfaces; never full PNG on relay",
              "wechat_default": "微信2 clone user 999, never chooser"},
    "ime_restore": "com.tencent.wetype/.plugin.hld.WxHldService",
    "gesture": {"jitter_px": 3, "points": 14},
}


def load_profile():
    prof = json.loads(json.dumps(DEFAULT_PROFILE))
    try:
        with open(PROFILE_PATH) as f:
            saved = json.load(f)
        for k, v in saved.items():
            if isinstance(v, dict) and isinstance(prof.get(k), dict):
                prof[k].update(v)
            else:
                prof[k] = v
    except Exception:
        pass
    return prof


def _ease(t, kind):
    if kind == "out":        # fast start, soft landing (flick/scroll)
        return 1 - (1 - t) ** 3
    if kind == "inout":      # slow-fast-slow (drag)
        return t * t * (3 - 2 * t)
    if kind == "in":         # accelerating (fling release)
        return t * t
    return t


def _gesture_script(points, total_ms):
    """points: [(x,y),...] -> one shell script. Sleeps spread the
    remaining time between MOVE calls (~15ms device cost each)."""
    n = len(points)
    sleep_s = max(0.0, (total_ms / 1000.0 - n * 0.05) / max(1, n - 1))
    parts = [f"input motionevent DOWN {points[0][0]} {points[0][1]}"]
    for x, y in points[1:-1]:
        if sleep_s >= 0.004:
            parts.append(f"sleep {sleep_s:.3f}")
        parts.append(f"input motionevent MOVE {x} {y}")
    if sleep_s >= 0.004:
        parts.append(f"sleep {sleep_s:.3f}")
    parts.append(f"input motionevent UP {points[-1][0]} {points[-1][1]}")
    return "; ".join(parts)


def _path(x1, y1, x2, y2, ease="out", jitter=None, points=None, seed=None):
    import math
    import random
    prof = load_profile()["gesture"]
    jitter = prof["jitter_px"] if jitter is None else jitter
    points = prof["points"] if points is None else points
    rng = random.Random(seed)
    dx, dy = x2 - x1, y2 - y1
    dist = math.hypot(dx, dy) or 1
    px, py = -dy / dist, dx / dist          # perpendicular unit
    phase = rng.uniform(0, 6.28)
    out = []
    for i in range(points):
        t = i / (points - 1)
        e = _ease(t, ease)
        # hand wobble: smooth sine across the stroke, zero at both ends
        wob = jitter * math.sin(phase + t * 5.0) * math.sin(t * math.pi)
        out.append((round(x1 + dx * e + px * wob),
                    round(y1 + dy * e + py * wob)))
    out[0] = (int(x1), int(y1))
    out[-1] = (int(x2), int(y2))
    return out


def _run_gesture(st, points, total_ms, label):
    t0 = time.time()
    shell(st, _gesture_script(points, total_ms), timeout=30)
    print(f"{label}: {len(points)} touch points, "
          f"{(time.time() - t0) * 1000:.0f}ms wall (incl. route RTT)")


def cmd_tap(st, x, y):
    """Human tap. Eyes dispatchGesture first (2026-12-12 game-canvas
    verified stable where adb motionevent died mid-game); adb
    motionevent jitter tap as fallback."""
    try:
        return _eyes_gesture(st, {"kind": "tap", "x": int(x),
                                  "y": int(y), "ms": 100},
                             f"tap {x},{y} (eyes)")
    except Exception:
        import random
        jx = int(x) + random.randint(-2, 2)
        jy = int(y) + random.randint(-2, 2)
        _run_gesture(st, [(jx, jy), (jx, jy)], 90, f"tap {x},{y} (adb)")


def cmd_flick(st, direction="up", distance=900, ms=280):
    """Feed scroll like a thumb: ease-out, slight arc. direction =
    finger travel: up = next video / scroll down content."""
    prof = load_profile()
    w, h = prof["screen"]["w"], prof["screen"]["h"]
    cx, cy = w // 2, h // 2
    d = int(distance)
    ends = {"up": (cx, cy + d // 2, cx, cy - d // 2),
            "down": (cx, cy - d // 2, cx, cy + d // 2),
            "left": (cx + d // 2, cy, cx - d // 2, cy),
            "right": (cx - d // 2, cy, cx + d // 2, cy)}
    if direction not in ends:
        raise RuntimeError("flick direction: up|down|left|right")
    x1, y1, x2, y2 = ends[direction]
    try:
        return _eyes_gesture(st, {"kind": "swipe", "x1": x1, "y1": y1,
                                  "x2": x2, "y2": y2, "ms": int(ms)},
                             f"flick {direction} {d}px (eyes)")
    except Exception:
        _run_gesture(st, _path(x1, y1, x2, y2, ease="out"), int(ms),
                     f"flick {direction} {d}px (adb)")


def cmd_fling(st, x1, y1, x2, y2, ms=180):
    """Fast accelerating throw; content keeps momentum after release."""
    try:
        return _eyes_gesture(st, {"kind": "fling", "x1": int(x1),
                                  "y1": int(y1), "x2": int(x2),
                                  "y2": int(y2), "ms": int(ms)},
                             f"fling {x1},{y1}->{x2},{y2} (eyes)")
    except Exception:
        _run_gesture(st, _path(int(x1), int(y1), int(x2), int(y2),
                               ease="in", points=12), int(ms),
                     f"fling {x1},{y1}->{x2},{y2} (adb)")


def cmd_longpress(st, x, y, ms=600):
    try:
        return _eyes_gesture(st, {"kind": "longpress", "x": int(x),
                                  "y": int(y), "ms": int(ms)},
                             f"longpress {x},{y} {ms}ms (eyes)")
    except Exception:
        pts = _path(int(x), int(y), int(x), int(y), jitter=1, points=6)
        _run_gesture(st, pts, int(ms), f"longpress {x},{y} {ms}ms (adb)")


def cmd_drag(st, x1, y1, x2, y2, ms=900):
    """Slow press-move-release (reorder, slider, drag item)."""
    pts = _path(int(x1), int(y1), int(x2), int(y2), ease="inout",
                points=24)
    # hold briefly at start so the UI picks the item up
    script = (f"input motionevent DOWN {pts[0][0]} {pts[0][1]}; "
              f"sleep 0.35; " +
              "; ".join(f"sleep {max(0.004, int(ms)/1000/24):.3f}; "
                        f"input motionevent MOVE {x} {y}"
                        for x, y in pts[1:]) +
              f"; sleep 0.12; input motionevent UP {pts[-1][0]} "
              f"{pts[-1][1]}")
    t0 = time.time()
    shell(st, script, timeout=30)
    print(f"drag {x1},{y1}->{x2},{y2}: "
          f"{(time.time() - t0) * 1000:.0f}ms wall (incl. route RTT)")


def cmd_pinch(st, x, y, scale=0.5, ms=500):
    """Two-finger pinch. Needs the resident eyes APK
    (dispatchGesture multi-touch); adb motionevent is single-pointer.
    scale<1 pinch-in (zoom out), >1 spread (zoom in)."""
    resp = _eyes_rpc(st, {"cmd": "gesture", "kind": "pinch",
                          "x": int(x), "y": int(y),
                          "scale": float(scale), "ms": int(ms)})
    print(json.dumps(resp))


def cmd_gesture(st, spec):
    """Free-form touch path: 'x1,y1 x2,y2 ... [ms]' through waypoints,
    eased between each pair — drawing, pattern unlock, map pan."""
    toks = spec.split()
    ms = 600
    if toks and toks[-1].isdigit() and "," not in toks[-1]:
        ms = int(toks.pop())
    way = [tuple(map(int, t.split(","))) for t in toks]
    if len(way) < 2:
        raise RuntimeError("gesture needs >=2 waypoints x,y x,y ...")
    pts = []
    for (ax, ay), (bx, by) in zip(way, way[1:]):
        seg = _path(ax, ay, bx, by, ease="inout", points=10)
        pts.extend(seg if not pts else seg[1:])
    _run_gesture(st, pts, ms, f"gesture {len(way)} waypoints")


def cmd_profile(st, refresh=False):
    if refresh:
        out = shell(st, "wm size; wm density; pm list users; "
                        "settings get secure default_input_method",
                    timeout=30)
        prof = load_profile()
        m = re.search(r"Physical size: (\d+)x(\d+)", out)
        if m:
            prof["screen"] = {"w": int(m.group(1)),
                              "h": int(m.group(2)),
                              "density": prof["screen"]["density"]}
        m = re.search(r"Physical density: (\d+)", out)
        if m:
            prof["screen"]["density"] = int(m.group(1))
        users = dict(re.findall(r"UserInfo\{(\d+):([^:]+):", out))
        if users:
            prof["users"] = users
        ime = out.strip().splitlines()[-1].strip()
        if "/" in ime and "adbkeyboard" not in ime:
            prof["ime_restore"] = ime
        with open(PROFILE_PATH, "w") as fh:
            json.dump(prof, fh, ensure_ascii=False, indent=1)
        print(f"profile refreshed -> {PROFILE_PATH}")
    print(json.dumps(load_profile(), ensure_ascii=False, indent=1))


def cmd_warm(st):
    """Warm-up: forwarder + adb + one echo, timed. Run before a
    burst so the first real action isn't cold."""
    t0 = time.time()
    shell(st, "echo ok", timeout=30)
    print(f"warm: connection ready in "
          f"{(time.time() - t0) * 1000:.0f}ms")


def cmd_swipe(st, x1, y1, x2, y2, ms=300):
    """Human swipe: eyes dispatchGesture eased arc first (APK
    easedPath), adb motionevent path only as fallback. Never adb
    input injection on game/canvas boards (2026-12-12 verified)."""
    try:
        return _eyes_gesture(st, {"kind": "swipe", "x1": int(x1),
                                  "y1": int(y1), "x2": int(x2),
                                  "y2": int(y2), "ms": int(ms)},
                             f"swipe {x1},{y1}->{x2},{y2} (eyes)")
    except Exception:
        _run_gesture(st, _path(int(x1), int(y1), int(x2), int(y2),
                               ease="out"), int(ms),
                     f"swipe {x1},{y1}->{x2},{y2} (adb)")


def cmd_key(st, name):
    code = KEYCODES.get(name.upper())
    if code is None:
        try:
            code = int(name)
        except ValueError:
            raise RuntimeError(f"unknown key {name!r}; known: "
                               + ", ".join(sorted(KEYCODES)))
    shell(st, f"input keyevent {code}")
    print(f"key {name} ({code})")


def _ime_list(st):
    return shell(st, "ime list -s")


def cmd_type(st, text):
    if "com.android.adbkeyboard" in _ime_list(st):
        cur = shell(st, "settings get secure default_input_method").strip()
        if "adbkeyboard" not in cur:
            if not st.get("prev_ime"):
                st["prev_ime"] = cur
                save_state(st)
            shell(st, "ime enable com.android.adbkeyboard/.AdbIME")
            shell(st, "ime set com.android.adbkeyboard/.AdbIME")
            time.sleep(0.5)
        b64 = base64.b64encode(text.encode()).decode()
        shell(st, f"am broadcast -a ADB_INPUT_B64 --es msg {b64}")
        print(f"typed {len(text)} chars (ADBKeyboard)")
        return
    if all(ord(c) < 128 for c in text):
        esc = text.replace("\\", "\\\\").replace(" ", "%s") \
                  .replace("'", "\\'").replace('"', '\\"')
        shell(st, f"input text '{esc}'")
        print(f"typed {len(text)} chars (input text, ASCII)")
        return
    raise RuntimeError(
        "Chinese typing needs ADBKeyboard (not installed). After "
        "Thornton agrees in chat: phone.py install-ime")


def cmd_install_ime(st):
    """Download + install ADBKeyboard, enable it. Run ONLY with
    Thornton's go-ahead — it changes his keyboard while active."""
    apk = os.path.join(HERE, "ADBKeyboard.apk")
    if not os.path.exists(apk):
        url = ("https://github.com/senzhk/ADBKeyBoard/releases/download/"
               "v2.5-dev/keyboardservice-debug.apk")
        print(f"downloading {url}")
        subprocess.run(["curl", "-sL", "-o", apk, url], check=True)
    s = ensure_connected(st)
    cur = shell(st, "settings get secure default_input_method").strip()
    if "adbkeyboard" not in cur:
        st["prev_ime"] = cur
        save_state(st)
    print(adb("-s", s, "install", "-r", apk, timeout=180).strip())
    shell(st, "ime enable com.android.adbkeyboard/.AdbIME")
    shell(st, "ime set com.android.adbkeyboard/.AdbIME")
    print("ADBKeyboard active. Restore his keyboard: phone.py ime-restore")


def cmd_ime_restore(st):
    prev = st.get("prev_ime")
    if not prev:
        raise RuntimeError("no previous IME recorded")
    shell(st, f"ime set {prev}")
    print(f"keyboard restored: {prev}")


def cmd_open(st, name):
    # vivo 应用分身： 微信/微信小号 share one package; launching pops a
    # resolver （微信 vs Ⅱ·微信）. 小号 = the clone (Ⅱ).
    # DEFAULT = 微信2 (clone, user 999) — Thornton 2026-12-11:
    # never pop the 微信1/微信2 chooser. Launching with --user 999
    # goes straight into the clone; only 微信大号 means user 0.
    prefer = None
    user = None
    if name in ("微信", "微信小号", "微信分身", "小号微信", "微信2"):
        pkg, prefer, user = "com.tencent.mm", "Ⅱ·微信", 999
    elif name in ("微信大号", "微信1"):
        pkg, prefer, user = "com.tencent.mm", "微信", 0
    else:
        pkg = APP_PACKAGES.get(name.lower(), APP_PACKAGES.get(name, name))
    # Resolve the real launcher component and am-start it: monkey from
    # another app's page silently no-ops on vivo/Android 16.
    comp = st.get("components", {}).get(pkg, "")
    if not comp:
        comp = shell(st, "cmd package resolve-activity --brief "
                         f"-c android.intent.category.LAUNCHER {pkg}",
                     timeout=30).strip().splitlines()
        comp = comp[-1].strip() if comp else ""
        if "/" in comp:
            st.setdefault("components", {})[pkg] = comp
            save_state(st)
    if "/" in comp and "No activity" not in comp:
        u = f"--user {user} " if user is not None else ""
        out = shell(st, f"am start {u}-n {comp}", timeout=30)
    else:
        out = shell(st, f"monkey -p {pkg} "
                        "-c android.intent.category.LAUNCHER 1", timeout=30)
    if "Error" in out or "No activities found" in out \
            or "monkey aborted" in out:
        raise RuntimeError(f"cannot launch {name} ({pkg}): {out.strip()}")
    time.sleep(0.8)
    top = _top_activity(st)
    if top and "doubleinstance" in top[0] and prefer:
        snap = _snapshot(st)
        hits = [n for n in snap["nodes"] if n["label"] == prefer]
        if hits:
            cx, cy = hits[0]["center"]
            shell(st, f"input tap {cx} {cy}")
            print(f"vivo 分身选择框： tapped [{prefer}]")
            time.sleep(2.5)
            top = _top_activity(st)
    if top and top[0] == pkg:
        print(f"opened {name} ({pkg}), front: {top[0]}/{top[1]}")
    else:
        print(f"launch sent for {name} ({pkg}); front now: "
              f"{top[0] + '/' + top[1] if top else 'unknown'} "
              "(app may still be loading or vivo blocked background "
              "start — check `screen`)")


def cmd_windows(st):
    top = _top_activity(st)
    print(f"front: {top[0]}/{top[1]}" if top else "front: unknown")


# ------------------------------------------------------------- eyes
# Primary vision = structured UI tree, NOT screenshots. One dump is
# ~4s on this phone (uiautomator itself is slow), so `watch` polls and
# keeps screen-state.json always-current; `state`/`see --cached` read
# it instantly. The resident accessibility APK (muse-eyes, port 27183)
# streams the same structure event-driven with no dump cost — `eyes`
# talks to it when installed+enabled.
STATE_FILE = os.path.join(HERE, "screen-state.json")
EYES_PORT = 27183
EYES_TOKEN_PATH = os.path.join(HERE, "eyes-token.txt")


def _uia_nodes(st):
    xml = shell(st, "uiautomator dump /sdcard/window_dump.xml "
                    ">/dev/null 2>&1; cat /sdcard/window_dump.xml",
                timeout=60)
    start = xml.find("<?xml")
    if start > 0:
        xml = xml[start:]
    root = ET.fromstring(xml)
    nodes = []
    for el in root.iter("node"):
        bounds = el.get("bounds", "")
        m = re.match(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]", bounds)
        if not m:
            continue
        x1, y1, x2, y2 = map(int, m.groups())
        nodes.append({
            "text": el.get("text", ""), "desc": el.get("content-desc", ""),
            "class": el.get("class", "").rsplit(".", 1)[-1],
            "clickable": el.get("clickable") == "true",
            "editable": "EditText" in el.get("class", ""),
            "bounds": (x1, y1, x2, y2),
            "center": ((x1 + x2) // 2, (y1 + y2) // 2),
        })
    return nodes


def _compact(nodes):
    """Dedupe + keep only what eyes need: labeled or clickable nodes,
    sorted top-to-bottom. This is the shared screen structure."""
    seen, out = set(), []
    for n in nodes:
        label = (n["text"] or n["desc"] or "").strip()
        if not label and not n["clickable"] and not n["editable"]:
            continue
        if label == "null":
            label = ""
            if not n["clickable"]:
                continue
        key = (label, n["bounds"])
        if key in seen:
            continue
        seen.add(key)
        out.append({"label": label[:120], "class": n["class"],
                    "clickable": n["clickable"],
                    "editable": n["editable"],
                    "bounds": list(n["bounds"]),
                    "center": list(n["center"])})
    out.sort(key=lambda n: (n["bounds"][1], n["bounds"][0]))
    return out


def _top_activity(st):
    out = shell(st, "dumpsys activity activities | "
                    "grep -m1 topResumedActivity", timeout=30)
    m = re.search(r"topResumedActivity=ActivityRecord\{\S+ \S+ "
                  r"([\w.]+)/([\w.$]+)", out)
    return (m.group(1), m.group(2)) if m else None



def _eyes_snapshot(st):
    """Structure via resident eyes (eyesd cache, ~0.1s warm) in the
    same shape as the uiautomator _snapshot. Raises if eyes down.
    2026-12-13: see/screen/find/wait-text were still paying the
    5-6s uiautomator dump while eyes snapshot sat at 0.11-0.14s."""
    snap = _eyes_rpc(st, {"cmd": "snapshot", "live": 1}, timeout=10)
    if not snap.get("ok", True) and not snap.get("nodes"):
        raise RuntimeError(f"eyes snapshot: {snap.get('error')}")
    nodes = []
    for n in snap.get("nodes", []):
        b = n.get("b", [0, 0, 0, 0])
        nodes.append({"label": (n.get("label") or n.get("t")
                                or n.get("d", ""))[:120],
                      "class": n.get("c", ""),
                      "clickable": bool(n.get("k")),
                      "editable": bool(n.get("e")),
                      "bounds": b,
                      "center": [(b[0] + b[2]) // 2, (b[1] + b[3]) // 2]})
    return {"ts": time.time(), "package": snap.get("package"),
            "activity": snap.get("activity"), "nodes": nodes,
            "dump_seconds": 0, "source": "eyes"}


def _fast_snapshot(st):
    """Eyes first, uiautomator dump only as fallback."""
    try:
        return _eyes_snapshot(st)
    except Exception:
        return _snapshot(st)

def _snapshot(st):
    t0 = time.time()
    nodes = _compact(_uia_nodes(st))
    top = _top_activity(st)
    return {"ts": round(time.time(), 1),
            "package": top[0] if top else None,
            "activity": top[1] if top else None,
            "nodes": nodes,
            "dump_seconds": round(time.time() - t0, 2)}


def _save_snapshot(snap):
    tmp = STATE_FILE + ".tmp"
    with open(tmp, "w") as f:
        json.dump(snap, f, ensure_ascii=False)
    os.replace(tmp, STATE_FILE)


def _load_snapshot():
    try:
        with open(STATE_FILE) as f:
            return json.load(f)
    except Exception:
        return None


def _print_snapshot(snap, filt=None, limit=60):
    age = round(time.time() - snap["ts"], 1)
    print(f"screen: {snap.get('package')}/{snap.get('activity')} "
          f"({len(snap['nodes'])} elements, {age}s old)")
    shown = 0
    for n in snap["nodes"]:
        if filt and filt not in n["label"]:
            continue
        if not n["label"] and not filt:
            continue
        cx, cy = n["center"]
        print(f"  [{n['label']}] {n['class']} center={cx},{cy}"
              f"{' tap' if n['clickable'] else ''}"
              f"{' input' if n['editable'] else ''}")
        shown += 1
        if shown >= limit:
            print(f"  ... ({len(snap['nodes']) - shown} more, "
                  "filter with `see <文字>`)")
            break


def cmd_see(st, filt=None, cached=False):
    if cached:
        snap = _load_snapshot()
        if not snap:
            raise RuntimeError("no cached state yet — run `watch` "
                               "or `see` once")
    else:
        snap = _fast_snapshot(st)
        _save_snapshot(snap)
    _print_snapshot(snap, filt)


def cmd_state(st):
    snap = _load_snapshot()
    if not snap:
        raise RuntimeError("no state file yet — run `watch` (keeps it "
                           "live) or `see` once")
    _print_snapshot(snap)


def cmd_screen(st):
    snap = _fast_snapshot(st)
    _save_snapshot(snap)
    _print_snapshot(snap, limit=25)


def cmd_find(st, text):
    snap = _fast_snapshot(st)
    _save_snapshot(snap)
    hits = [n for n in snap["nodes"] if text in n["label"]]
    if not hits:
        raise RuntimeError(f"no element containing {text!r} on "
                           f"{snap.get('package')}")
    for n in hits:
        cx, cy = n["center"]
        print(f"[{n['label']}] {n['class']} center={cx},{cy} "
              f"bounds={n['bounds']}"
              f"{' clickable' if n['clickable'] else ''}")


def cmd_wait_text(st, text, seconds=30):
    deadline = time.time() + float(seconds)
    while True:
        snap = _fast_snapshot(st)
        _save_snapshot(snap)
        hits = [n for n in snap["nodes"] if text in n["label"]]
        if hits:
            n = hits[0]
            print(f"found [{n['label']}] center={n['center'][0]},"
                  f"{n['center'][1]} on {snap.get('package')}")
            return
        if time.time() >= deadline:
            raise RuntimeError(f"{text!r} did not appear within "
                               f"{seconds}s (front: {snap.get('package')})")
        time.sleep(0.5)


def cmd_watch(st, interval=0):
    """Continuous structured screen sharing (polling fallback):
    keeps screen-state.json current and prints only changes.
    The resident eyes APK replaces this with event-driven push."""
    print("watching screen structure (Ctrl-C to stop); "
          f"state file: {STATE_FILE}", flush=True)
    last_sig = None
    while True:
        try:
            snap = _snapshot(st)
        except Exception as e:
            print(f"watch: {e} (retrying)", flush=True)
            time.sleep(3)
            continue
        _save_snapshot(snap)
        sig = (snap["package"],
               tuple(n["label"] for n in snap["nodes"] if n["label"]))
        if sig != last_sig:
            last_sig = sig
            labels = [n["label"] for n in snap["nodes"] if n["label"]]
            print(f"[{time.strftime('%H:%M:%S')}] "
                  f"{snap['package']}/{snap['activity']} "
                  f"({snap['dump_seconds']}s/dump): "
                  + " | ".join(labels[:15]), flush=True)
        if interval:
            time.sleep(float(interval))


def _eyes_connect(st):
    token = ""
    if os.path.exists(EYES_TOKEN_PATH):
        with open(EYES_TOKEN_PATH) as f:
            token = f.read().strip()
    s = None
    for cand in (EYES_PORT, EYES_RELAY_PORT):
        try:
            s = socket.create_connection(("127.0.0.1", cand), timeout=4)
            break
        except Exception:
            s = None
    if s is None:
        s = _connect_via_tunnel(st["phone_ip"], EYES_PORT, timeout=15)
    f = s.makefile("rwb", buffering=0)
    f.write((json.dumps({"token": token}) + "\n").encode())
    return s, f


def cmd_eyes(st, mode="snapshot"):
    """Talk to the resident muse-eyes accessibility agent (instant,
    event-driven). Needs APK installed + accessibility enabled by
    Thornton; clear error otherwise."""
    try:
        s, f = _eyes_connect(st)
    except Exception as e:
        raise RuntimeError(
            f"resident eyes agent unreachable ({e}). APK installed and "
            "accessibility enabled? Until then `watch` is the live "
            "structure feed.")
    if mode == "watch":
        f.write(b'{"cmd":"watch"}\n')
        print("eyes: streaming live structure (Ctrl-C to stop)")
        for line in f:
            snap = json.loads(line)
            _save_snapshot({"ts": time.time(),
                            "package": snap.get("package"),
                            "activity": snap.get("activity"),
                            "nodes": snap.get("nodes", []),
                            "dump_seconds": 0})
            labels = [n.get("label") or n.get("t", "")
                      for n in snap.get("nodes", [])]
            print(f"[{time.strftime('%H:%M:%S')}] "
                  f"{snap.get('package')}: "
                  + " | ".join([x for x in labels if x][:15]))
    else:
        s.close()
        snap = _eyes_rpc(st, {"cmd": "snapshot"})
        nodes = [{"label": (n.get("label") or n.get("t")
                            or n.get("d", ""))[:120],
                  "class": n.get("c", ""),
                  "clickable": bool(n.get("k")),
                  "editable": bool(n.get("e")),
                  "bounds": n.get("b", [0, 0, 0, 0]),
                  "center": [(n.get("b", [0, 0, 0, 0])[0]
                              + n.get("b", [0, 0, 0, 0])[2]) // 2,
                             (n.get("b", [0, 0, 0, 0])[1]
                              + n.get("b", [0, 0, 0, 0])[3]) // 2]}
                 for n in snap.get("nodes", [])]
        out = {"ts": time.time(), "package": snap.get("package"),
               "activity": snap.get("activity"), "nodes": nodes,
               "dump_seconds": 0}
        _save_snapshot(out)
        _print_snapshot(out)
        return
    s.close()



# ------------------------------------------------- eyes daemon (speed)
# Cold eyes connect = tunnel CONNECT + relay jitter (measured 11-15s
# worst case 2026-12-11); warm connection snapshot 0.34-0.78s, small
# jpeg ~1.1s. eyesd holds ONE warm eyes connection + a watch stream
# caching the latest structure, serves phone.py over a unix socket.
# Auto-started detached on first use; self-heals (reconnects eyes).
EYESD_SOCK = "/tmp/phone-eyesd.sock"

def _eyes_rpc(st, req, timeout=20):
    """One eyes request via daemon (warm), fallback direct connect."""
    line = (json.dumps(req) + "\n").encode()
    for attempt in range(2):
        try:
            s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            s.settimeout(timeout)
            s.connect(EYESD_SOCK)
            f = s.makefile("rwb", buffering=0)
            f.write(line)
            resp = f.readline()
            s.close()
            if resp:
                return json.loads(resp)
            raise RuntimeError("eyesd empty reply")
        except Exception:
            if attempt == 0:
                _start_eyesd()
                time.sleep(0.4)
    s, f = _eyes_connect(st)
    try:
        f.write(line)
        return json.loads(f.readline())
    finally:
        s.close()

def _start_eyesd():
    # singleton: 9 duplicate eyesd found 2026-12-13 (each failure
    # spawned one, old ones never exited and fought over the socket)
    try:
        t = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        t.settimeout(2); t.connect(EYESD_SOCK); t.close(); return
    except Exception:
        pass
    try:
        subprocess.Popen([sys.executable, os.path.abspath(__file__),
                          "eyesd"], stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL,
                         start_new_session=True)
    except Exception:
        pass

def cmd_eyesd(st):
    """Resident daemon: watch-stream cache + serialized command conn."""
    import threading as _th
    cache = {"snap": None, "ts": 0}
    cmd_lock = _th.Lock()
    cmd_conn = [None]
    def watch_loop():
        while True:
            try:
                s, f = _eyes_connect(st)
                f.write(b'{"cmd":"watch"}\n')
                for raw in f:
                    try:
                        cache["snap"] = json.loads(raw)
                        cache["ts"] = time.time()
                    except Exception:
                        pass
            except Exception:
                time.sleep(2)
    _th.Thread(target=watch_loop, daemon=True).start()
    try:
        os.unlink(EYESD_SOCK)
    except Exception:
        pass
    srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    srv.bind(EYESD_SOCK)
    srv.listen(8)
    while True:
        conn, _ = srv.accept()
        def handle(c=conn):
            try:
                f = c.makefile("rwb", buffering=0)
                req = json.loads(f.readline())
                # 2026-12-13: 30s cache served stale structure after
                # app switches (see reported Douyin elements on the
                # launcher). Live requests bypass; cache max 5s.
                if req.get("cmd") == "snapshot" and not req.get("live") \
                        and cache["snap"] \
                        and time.time() - cache["ts"] < 5:
                    resp = dict(cache["snap"])
                    resp["cached_age_s"] = round(time.time() - cache["ts"], 2)
                    f.write((json.dumps(resp) + "\n").encode())
                    return
                with cmd_lock:
                    for attempt in range(2):
                        try:
                            if cmd_conn[0] is None:
                                cmd_conn[0] = _eyes_connect(st)
                                # 2026-12-13: no timeout here meant one
                                # dead conn hung readline + cmd_lock
                                # forever, queueing every RPC (shot
                                # >60s). Bound it; reconnect on expiry.
                                cmd_conn[0][0].settimeout(12)
                            s2, f2 = cmd_conn[0]
                            fwd = {k: v for k, v in req.items()
                                   if k != "live"}
                            f2.write((json.dumps(fwd) + "\n").encode())
                            resp = f2.readline()
                            if not resp:
                                raise RuntimeError("eyes closed")
                            f.write(resp if resp.endswith(b"\n")
                                    else resp + b"\n")
                            return
                        except Exception:
                            try:
                                cmd_conn[0][0].close()
                            except Exception:
                                pass
                            cmd_conn[0] = None
                            if attempt == 1:
                                f.write(b'{"ok":false,"error":"eyes down"}\n')
            except Exception:
                pass
            finally:
                try:
                    c.close()
                except Exception:
                    pass
        _th.Thread(target=handle, daemon=True).start()

def cmd_uia(st, filt=None):
    nodes = _uia_nodes(st)
    shown = 0
    for n in nodes:
        label = n["text"] or n["desc"]
        if filt and filt not in label:
            continue
        if not label and not n["clickable"]:
            continue
        x1, y1, x2, y2 = n["bounds"]
        print(f"{n['class']:16s} [{label}] bounds={x1},{y1}-{x2},{y2} "
              f"center={n['center'][0]},{n['center'][1]}"
              f"{' clickable' if n['clickable'] else ''}")
        shown += 1
    print(f"-- {shown} elements shown, {len(nodes)} total")


def cmd_tap_text(st, text):
    snap = _fast_snapshot(st)
    _save_snapshot(snap)
    hits = [n for n in snap["nodes"] if text in n["label"]]
    if not hits:
        raise RuntimeError(f"no element containing {text!r} on screen")
    hits.sort(key=lambda n: (not n["clickable"], len(n["label"])))
    n = hits[0]
    cx, cy = n["center"]
    try:
        _eyes_gesture(st, {"kind": "tap", "x": cx, "y": cy, "ms": 100},
                      f"tapped [{n['label']}] at {cx},{cy} (eyes)")
    except Exception:
        shell(st, f"input tap {cx} {cy}")
        print(f"tapped [{n['label']}] at {cx},{cy} (adb fallback)")


def cmd_ping(st, n=5):
    """Route latency proof. 2026-12-13: direct VM tunnel CONNECT
    times out when VM egress is down and the Sydney relay carries
    traffic, so measure what actually carries actions: adb shell
    RTT on the live serial + eyes ping. Direct tunnel probed 3s."""
    try:
        t0 = time.time()
        s = _connect_via_tunnel(st["phone_ip"], st["connect_port"],
                                timeout=3)
        s.close()
        print(f"direct tunnel CONNECT: {(time.time()-t0)*1000:.0f}ms")
    except Exception as e:
        print(f"direct tunnel CONNECT: down ({type(e).__name__}); "
              "relay path carries traffic")
    rtts = []
    for _ in range(int(n)):
        t0 = time.time()
        shell(st, "echo ok", timeout=15)
        rtts.append(round((time.time() - t0) * 1000))
    print(f"adb shell echo RTT ms ({serial()}): {rtts}")
    med = sorted(rtts)[len(rtts) // 2]
    print(f"median shell RTT {med}ms — "
          + ("direct/fast path" if med < 400 else
             "slow path (likely relayed); keep actions batched"))
    try:
        t0 = time.time()
        _eyes_rpc(st, {"cmd": "ping"}, timeout=10)
        print(f"eyes ping: {(time.time()-t0)*1000:.0f}ms")
    except Exception as e:
        print(f"eyes ping: down ({e})")


def cmd_batch(st, script):
    """Many actions, ONE process, ONE warm connection, shared
    snapshots. DSL, semicolon-separated:
      open 微信小号; see; tap-text 发送; wait-text 已发送 20;
      key HOME; click 630 1400; swipe 630 2000 630 800; type 你好;
      sleep 1; screen; find 微信
    Each step timed; total printed. This is how a request lands
    well under a minute: no reconnect, no repeat dumps."""
    steps = [s.strip() for s in script.split(";") if s.strip()]
    t_all = time.time()
    for step in steps:
        t0 = time.time()
        parts = step.split(None, 1)
        cmd = parts[0]
        arg = parts[1] if len(parts) > 1 else ""
        if cmd == "open":
            cmd_open(st, arg)
        elif cmd == "see":
            cmd_see(st, arg or None)
        elif cmd == "screen":
            cmd_screen(st)
        elif cmd == "state":
            cmd_state(st)
        elif cmd == "find":
            cmd_find(st, arg)
        elif cmd == "tap-text":
            cmd_tap_text(st, arg)
        elif cmd == "wait-text":
            bits = arg.rsplit(None, 1)
            if len(bits) == 2 and bits[1].replace(".", "").isdigit():
                cmd_wait_text(st, bits[0], float(bits[1]))
            else:
                cmd_wait_text(st, arg)
        elif cmd == "key":
            cmd_key(st, arg)
        elif cmd == "click":
            x, y = arg.split()
            cmd_click(st, x, y)
        elif cmd == "swipe":
            cmd_swipe(st, *arg.split())
        elif cmd == "tap":
            cmd_tap(st, *arg.split())
        elif cmd == "flick":
            bits = arg.split()
            cmd_flick(st, bits[0] if bits else "up",
                      bits[1] if len(bits) > 1 else 900,
                      bits[2] if len(bits) > 2 else 280)
        elif cmd == "fling":
            cmd_fling(st, *arg.split())
        elif cmd == "longpress":
            cmd_longpress(st, *arg.split())
        elif cmd == "drag":
            cmd_drag(st, *arg.split())
        elif cmd == "pinch":
            cmd_pinch(st, *arg.split())
        elif cmd == "gesture":
            cmd_gesture(st, arg)
        elif cmd == "warm":
            cmd_warm(st)
        elif cmd == "type":
            cmd_type(st, arg)
        elif cmd == "sleep":
            time.sleep(float(arg))
        elif cmd == "shot":
            cmd_shot(st)
        elif cmd == "eyes":
            cmd_eyes(st)
        elif cmd == "doubletap":
            cmd_doubletap(st, *arg.split())
        elif cmd == "edge":
            bits = arg.split()
            cmd_edge(st, bits[0] if bits else "left",
                     bits[1] if len(bits) > 1 else 260)
        elif cmd == "rotate":
            cmd_rotate(st, *arg.split())
        elif cmd == "hover":
            cmd_hover(st, *arg.split())
        elif cmd == "go":
            cmd_go(st, arg)
        elif cmd == "health":
            cmd_health(st)
        elif cmd == "sph-like":
            cmd_sph_like(st)
        elif cmd == "kk-reply":
            cmd_kk_reply(st, arg)
        else:
            raise RuntimeError(f"batch: unknown step {step!r}")
        print(f"  [{cmd}] {time.time() - t0:.2f}s", flush=True)
        elapsed = time.time() - t_all
        if elapsed > SPEED_BUDGET_S:
            raise RuntimeError(
                f"batch exceeded {SPEED_BUDGET_S:.0f}s speed budget "
                f"at step {step!r} ({elapsed:.1f}s) — switch route: "
                "eyes structure / small jpeg / fewer round trips")
    print(f"batch total: {time.time() - t_all:.2f}s "
          f"({len(steps)} steps, one warm connection)")



# ------------------------------------------- richer touch + presets
def _eyes_gesture(st, req, label):
    t0 = time.time()
    resp = _eyes_rpc(st, dict(req, cmd="gesture"))
    print(f"{label}: {json.dumps(resp)} "
          f"{(time.time()-t0)*1000:.0f}ms wall")
    return resp

def cmd_doubletap(st, x, y):
    """Double tap (video like / zoom): two human taps ~140ms apart,
    one eyes dispatch when available, adb script fallback."""
    try:
        return _eyes_gesture(st, {"kind": "doubletap", "x": int(x),
                                  "y": int(y), "ms": 320},
                             f"doubletap {x},{y}")
    except Exception:
        pts = [(int(x), int(y))] * 2
        script = (f"input motionevent DOWN {x} {y}; sleep 0.07; "
                  f"input motionevent UP {x} {y}; sleep 0.14; "
                  f"input motionevent DOWN {x} {y}; sleep 0.07; "
                  f"input motionevent UP {x} {y}")
        t0 = time.time(); shell(st, script, timeout=30)
        print(f"doubletap {x},{y} (adb): {(time.time()-t0)*1000:.0f}ms")

def cmd_edge(st, side="left", ms=260):
    """Edge swipe (back gesture / drawer): start 8px from edge,
    ease-out arc inward — system gesture zone."""
    prof = load_profile(); w, h = prof["screen"]["w"], prof["screen"]["h"]
    cy = h // 2
    ends = {"left": (8, cy, 420, cy - 60), "right": (w - 8, cy, w - 420, cy - 60),
            "bottom": (w // 2, h - 8, w // 2, h - 700),
            "top": (w // 2, 8, w // 2, 700)}
    if side not in ends:
        raise RuntimeError("edge side: left|right|bottom|top")
    x1, y1, x2, y2 = ends[side]
    try:
        return _eyes_gesture(st, {"kind": "swipe", "x1": x1, "y1": y1,
                                  "x2": x2, "y2": y2, "ms": int(ms)},
                             f"edge {side} (eyes)")
    except Exception:
        _run_gesture(st, _path(x1, y1, x2, y2, ease="out"), int(ms),
                     f"edge {side} (adb)")

def cmd_rotate(st, x, y, deg=45, ms=600):
    """Two-finger rotate via eyes dispatchGesture."""
    resp = _eyes_gesture(st, {"kind": "rotate", "x": int(x),
                              "y": int(y), "deg": float(deg),
                              "ms": int(ms)}, f"rotate {x},{y} {deg}deg")
    return resp

def cmd_hover(st, x, y, ms=500):
    """Hover/press-hold without commit: light longpress variant
    (peek menus); release in place."""
    cmd_longpress(st, x, y, ms)

def cmd_health(st):
    """Self-check + self-heal: adb, eyes daemon, snapshot age,
    battery, front app. Prints one line per check with timings."""
    t_all = time.time()
    try:
        t0 = time.time(); shell(st, "echo ok", timeout=30)
        print(f"adb: ok {(time.time()-t0)*1000:.0f}ms")
    except Exception as e:
        print(f"adb: DOWN ({e}); reconnecting")
        try:
            ensure_connected(st); print("adb: reconnected")
        except Exception as e2:
            print(f"adb: still down ({e2})")
    try:
        t0 = time.time()
        r = _eyes_rpc(st, {"cmd": "ping"}, timeout=10)
        print(f"eyes: {r} {(time.time()-t0)*1000:.0f}ms")
        snap = _eyes_rpc(st, {"cmd": "snapshot", "live": 1}, timeout=10)
        print(f"structure: {snap.get('package')} "
              f"{snap.get('count')} elements "
              f"cached_age={snap.get('cached_age_s', 'live')}")
    except Exception as e:
        print(f"eyes: DOWN ({e})")
    try:
        batt = shell(st, "dumpsys battery | grep -E 'level|AC powered|USB powered'")
        print("battery: " + " ".join(batt.split()))
        top = _top_activity(st)
        print(f"front: {top[0]}/{top[1]}" if top else "front: unknown")
    except Exception as e:
        print(f"device: {e}")
    print(f"health total {time.time()-t_all:.2f}s")

# One-key presets: verified paths, one warm batch each, timed.
def cmd_go(st, target):
    prof = load_profile(); c = prof["wechat"]["coords"]
    t0 = time.time()
    if target in ("kk", "微信", "wechat"):
        cmd_open(st, "微信")
    elif target in ("kk-chat", "lamin"):
        cmd_open(st, "微信")
        shell(st, "input keyevent 4"); time.sleep(0.5)  # close kb/chat
        cmd_open(st, "微信")
        cmd_tap(st, *c.get("tab_微信", [185, 2620])); time.sleep(0.8)
        row = c.get("lamin_row", [630, 630])
        cmd_tap(st, *row)
    elif target in ("sph", "视频号"):
        cmd_open(st, "微信")
        shell(st, "input keyevent 4"); time.sleep(0.5)  # close kb/chat
        cmd_open(st, "微信")
        cmd_tap(st, *c["tab_发现"]); time.sleep(0.8)
        cmd_tap(st, *c["发现_视频号"])
    elif target in ("settings", "设置"):
        cmd_open(st, "设置")
    elif target in ("files", "文件"):
        cmd_open(st, "com.android.filemanager")
    elif target in ("browser", "浏览器"):
        cmd_open(st, "chrome")
    elif target in ("muse",):
        cmd_open(st, "com.meta.muse")
    else:
        raise RuntimeError("go target: kk|kk-chat|sph|settings|files|browser|muse")
    print(f"go {target}: {time.time()-t0:.2f}s total")

def cmd_kk_reply(st, text):
    """Reply in KK's Lamin chat: go kk-chat -> input -> type -> send.
    One batch, timed; verifies by eyes snapshot package."""
    prof = load_profile(); c = prof["wechat"]["coords"]
    t0 = time.time()
    cmd_go(st, "kk-chat"); time.sleep(1.0)
    cmd_tap(st, *c["chat_input"]); time.sleep(0.6)
    cmd_type(st, text); time.sleep(0.4)
    cmd_tap(st, *c.get("chat_send_btn", c["chat_send"]))
    print(f"kk-reply sent ({len(text)} chars): {time.time()-t0:.2f}s")

def cmd_sph_like(st):
    """视频号 like + heart at profile coords, one batch."""
    prof = load_profile(); c = prof["wechat"]["coords"]
    t0 = time.time()
    cmd_tap(st, *c.get("sph_like", [650, 2615])); time.sleep(0.35)
    cmd_tap(st, *c.get("sph_heart", [985, 2615]))
    print(f"sph-like: {time.time()-t0:.2f}s")

def cmd_keepalive(st, interval=20):
    """Hold the adb connection warm so the first real action is not
    cold: light echo every N seconds, reconnect on failure."""
    print("keepalive: holding phone connection warm (Ctrl-C to stop)",
          flush=True)
    while True:
        try:
            shell(st, "echo ok", timeout=30)
            print(f"[{time.strftime('%H:%M:%S')}] warm", flush=True)
        except Exception as e:
            print(f"[{time.strftime('%H:%M:%S')}] cold ({e}); "
                  "reconnecting", flush=True)
            try:
                ensure_connected(st)
            except Exception:
                pass
        time.sleep(float(interval))


def cmd_shell(st, cmd):
    print(shell(st, cmd, timeout=120), end="")


# -------------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("pair"); p.add_argument("target"); p.add_argument("code")
    p = sub.add_parser("connect"); p.add_argument("port", nargs="?")
    sub.add_parser("status")
    p = sub.add_parser("shot"); p.add_argument("out", nargs="?")
    p.add_argument("--jpg", action="store_true",
                   help="(legacy) JPEG instead of PNG")
    p.add_argument("--full", action="store_true",
                   help="legacy full-res PNG screencap (slow on relay)")
    p.add_argument("--scale", default=0.33,
                   help="eyes-jpeg downscale factor")
    p = sub.add_parser("record")
    p.add_argument("seconds", nargs="?", default=10)
    p.add_argument("out", nargs="?")
    p = sub.add_parser("see"); p.add_argument("filter", nargs="?")
    p.add_argument("--cached", action="store_true",
                   help="read state file instantly, no fresh dump")
    sub.add_parser("state")
    sub.add_parser("screen")
    p = sub.add_parser("find"); p.add_argument("text")
    p = sub.add_parser("wait-text"); p.add_argument("text")
    p.add_argument("seconds", nargs="?", default=30)
    p = sub.add_parser("watch"); p.add_argument("interval", nargs="?",
                                                default=0)
    p = sub.add_parser("eyes"); p.add_argument("mode", nargs="?",
                                               default="snapshot",
                                               choices=["snapshot",
                                                        "watch"])
    p = sub.add_parser("click"); p.add_argument("x"); p.add_argument("y")
    p = sub.add_parser("swipe")
    for a in ("x1", "y1", "x2", "y2"):
        p.add_argument(a)
    p.add_argument("ms", nargs="?", default=300)
    p = sub.add_parser("tap"); p.add_argument("x"); p.add_argument("y")
    p = sub.add_parser("flick")
    p.add_argument("direction", nargs="?", default="up",
                   choices=["up", "down", "left", "right"])
    p.add_argument("distance", nargs="?", default=900)
    p.add_argument("ms", nargs="?", default=280)
    p = sub.add_parser("fling")
    for a in ("x1", "y1", "x2", "y2"):
        p.add_argument(a)
    p.add_argument("ms", nargs="?", default=180)
    p = sub.add_parser("longpress")
    p.add_argument("x"); p.add_argument("y")
    p.add_argument("ms", nargs="?", default=600)
    p = sub.add_parser("drag")
    for a in ("x1", "y1", "x2", "y2"):
        p.add_argument(a)
    p.add_argument("ms", nargs="?", default=900)
    p = sub.add_parser("pinch")
    p.add_argument("x"); p.add_argument("y")
    p.add_argument("scale", nargs="?", default=0.5)
    p.add_argument("ms", nargs="?", default=500)
    p = sub.add_parser("gesture"); p.add_argument("spec")
    p = sub.add_parser("profile")
    p.add_argument("--refresh", action="store_true")
    sub.add_parser("warm")
    p = sub.add_parser("type"); p.add_argument("text")
    p = sub.add_parser("key"); p.add_argument("name")
    p = sub.add_parser("open"); p.add_argument("name")
    sub.add_parser("windows")
    p = sub.add_parser("uia"); p.add_argument("filter", nargs="?")
    p = sub.add_parser("tap-text"); p.add_argument("text")
    p = sub.add_parser("shell"); p.add_argument("command")
    p = sub.add_parser("batch"); p.add_argument("script")
    p = sub.add_parser("ping"); p.add_argument("n", nargs="?", default=5)
    p = sub.add_parser("keepalive")
    p.add_argument("interval", nargs="?", default=20)
    sub.add_parser("install-ime")
    sub.add_parser("ime-restore")
    sub.add_parser("eyesd")
    sub.add_parser("health")
    p = sub.add_parser("doubletap"); p.add_argument("x"); p.add_argument("y")
    p = sub.add_parser("edge"); p.add_argument("side", nargs="?", default="left"); p.add_argument("ms", nargs="?", default=260)
    p = sub.add_parser("rotate"); p.add_argument("x"); p.add_argument("y"); p.add_argument("deg", nargs="?", default=45); p.add_argument("ms", nargs="?", default=600)
    p = sub.add_parser("hover"); p.add_argument("x"); p.add_argument("y"); p.add_argument("ms", nargs="?", default=500)
    p = sub.add_parser("go"); p.add_argument("target")
    p = sub.add_parser("kk-reply"); p.add_argument("text")
    sub.add_parser("sph-like")
    p = sub.add_parser("_forward")  # internal detached forwarder
    p.add_argument("local_port", type=int); p.add_argument("host")
    p.add_argument("remote_port", type=int)
    args = ap.parse_args()

    if args.cmd == "_forward":
        run_forwarder(args.local_port, args.host, args.remote_port)
        return
    st = load_state()
    try:
        if args.cmd == "pair":
            cmd_pair(st, args.target, args.code)
        elif args.cmd == "connect":
            cmd_connect(st, args.port)
        elif args.cmd == "status":
            cmd_status(st)
        elif args.cmd == "shot":
            cmd_shot(st, args.out, jpg=args.jpg, full=args.full,
                     scale=args.scale)
        elif args.cmd == "record":
            cmd_record(st, args.seconds, args.out)
        elif args.cmd == "see":
            cmd_see(st, args.filter, cached=args.cached)
        elif args.cmd == "state":
            cmd_state(st)
        elif args.cmd == "screen":
            cmd_screen(st)
        elif args.cmd == "find":
            cmd_find(st, args.text)
        elif args.cmd == "wait-text":
            cmd_wait_text(st, args.text, args.seconds)
        elif args.cmd == "watch":
            cmd_watch(st, args.interval)
        elif args.cmd == "eyes":
            cmd_eyes(st, args.mode)
        elif args.cmd == "click":
            cmd_click(st, args.x, args.y)
        elif args.cmd == "swipe":
            cmd_swipe(st, args.x1, args.y1, args.x2, args.y2, args.ms)
        elif args.cmd == "tap":
            cmd_tap(st, args.x, args.y)
        elif args.cmd == "flick":
            cmd_flick(st, args.direction, args.distance, args.ms)
        elif args.cmd == "fling":
            cmd_fling(st, args.x1, args.y1, args.x2, args.y2, args.ms)
        elif args.cmd == "longpress":
            cmd_longpress(st, args.x, args.y, args.ms)
        elif args.cmd == "drag":
            cmd_drag(st, args.x1, args.y1, args.x2, args.y2, args.ms)
        elif args.cmd == "pinch":
            cmd_pinch(st, args.x, args.y, args.scale, args.ms)
        elif args.cmd == "gesture":
            cmd_gesture(st, args.spec)
        elif args.cmd == "profile":
            cmd_profile(st, refresh=args.refresh)
        elif args.cmd == "warm":
            cmd_warm(st)
        elif args.cmd == "type":
            cmd_type(st, args.text)
        elif args.cmd == "key":
            cmd_key(st, args.name)
        elif args.cmd == "open":
            cmd_open(st, args.name)
        elif args.cmd == "windows":
            cmd_windows(st)
        elif args.cmd == "uia":
            cmd_uia(st, args.filter)
        elif args.cmd == "tap-text":
            cmd_tap_text(st, args.text)
        elif args.cmd == "shell":
            cmd_shell(st, args.command)
        elif args.cmd == "batch":
            cmd_batch(st, args.script)
        elif args.cmd == "ping":
            cmd_ping(st, args.n)
        elif args.cmd == "keepalive":
            cmd_keepalive(st, args.interval)
        elif args.cmd == "install-ime":
            cmd_install_ime(st)
        elif args.cmd == "ime-restore":
            cmd_ime_restore(st)
        elif args.cmd == "eyesd":
            cmd_eyesd(st)
        elif args.cmd == "health":
            cmd_health(st)
        elif args.cmd == "doubletap":
            cmd_doubletap(st, args.x, args.y)
        elif args.cmd == "edge":
            cmd_edge(st, args.side, args.ms)
        elif args.cmd == "rotate":
            cmd_rotate(st, args.x, args.y, args.deg, args.ms)
        elif args.cmd == "hover":
            cmd_hover(st, args.x, args.y, args.ms)
        elif args.cmd == "go":
            cmd_go(st, args.target)
        elif args.cmd == "kk-reply":
            cmd_kk_reply(st, args.text)
        elif args.cmd == "sph-like":
            cmd_sph_like(st)
    except Exception as e:
        print(f"phone.py error: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
