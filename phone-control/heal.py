#!/usr/bin/env python3
"""安卓通道自愈：掉线/端口变化/暖连接无响应时自动重连并以眼睛结构快照验活。

Thornton 2026-12-12 立（Idea: 安卓掉线时我可以自己重连验活）。
由 weilin-guard 的 phone 检查调用（check/heal），也可手动跑：
  heal.py check   只探活：adb + 眼睛结构快照，通=exit 0
  heal.py heal    自愈：重连已知端口 → 眼睛服务恢复 → 端口扫描发现 → 快照验活
  heal.py test-disconnect  受控断开恢复测试（断 adb+转发器，再 heal 验活）

铁律：纯 TCP 探活，不调 tailscale status（弹确认卡）；验活以结构快照为准；
已在目标状态不重复动作；恢复不了/需手机点验证才写一条告警（一句话）到
weilin-guard alerts.jsonl，由 30 分钟巡检报主聊天侧。状态持久化 heal-state.json。
停用：Thornton 说停 → guard.py CHECKS 里去掉 phone 项或停 weilin-guard，
本脚本不再被调用即结束（见 README-heal.md）。
"""
import base64, json, os, socket, subprocess, sys, threading, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlparse

BASE = Path(__file__).resolve().parent
PHONE = BASE / "phone.py"
STATE = BASE / "heal-state.json"
PHONE_STATE = BASE / "state.json"
ALERTS = Path("/home/hatch/workspace/tools/weilin-guard/alerts.jsonl")
EYES_PORT = 27183
SCAN_LO, SCAN_HI = 32768, 60999  # Android 临时端口段，无线调试端口在此
# 自动中转（2026-12-12）：VM 直连手机路径老断（眼睛/ADB 交替 DOWN），
# 但手机本身活着——悉尼机探手机端口 open 可证。直连失败且悉尼探活
# open 时，自动挂 SSH 本地转发中转，adb 连固定本地端口 15557。
RELAY_LOCAL_PORT = 15557
EYES_RELAY_PORT = 15559
# 备用中转本地口顺序试口分配（2026-12-13 第二轮实测）：写死一对
# 15560/15561 不够——陈旧 ssh mux 转发连备用口一起占（15557/15559/
# 15560/15561 全占，人工挪到 15660/15661 才接上）。改从 15560 起
# 成对递增试口（adb 口/eyes 口），跳过有监听的，首对可用即用并
# 写 state.json，phone.py 读 state 里的口。不碰占用者本体。
FALLBACK_RELAY_BASE = 15560
FALLBACK_RELAY_PAIRS = 64  # 最多试 64 对（15560–15687）
SYDNEY_SSH = "ubuntu@<relay-host-ip>"
RELAY_LOG = BASE / "relay.log"
_lock = threading.Lock()


def load_json(p, default):
    try:
        return json.loads(Path(p).read_text())
    except Exception:
        return default


def save_state(**kw):
    with _lock:
        st = load_json(STATE, {})
        st.update(kw)
        st["updated"] = int(time.time())
        STATE.write_text(json.dumps(st, ensure_ascii=False, indent=1))
        return st


def run_phone(*args, timeout=90):
    try:
        p = subprocess.run(["python3", str(PHONE), *args],
                           capture_output=True, text=True, timeout=timeout)
        return p.returncode, (p.stdout + p.stderr).strip()
    except subprocess.TimeoutExpired:
        return 124, "timeout"
    except Exception as e:
        return 1, type(e).__name__


def tunnel_ok(timeout=8):
    """tailnet 路径通不通：经隧道 CONNECT urfilter:22（常在线节点）验证。
    代理口能连但 CONNECT 失败=出口/tailnet 路径故障，不是手机离线：
    跳过快照/扫描、不告警、不计失败。"""
    return tcp_probe("<peer-tailnet-ip>", 22, timeout=timeout)


def path_class():
    """故障分型（2026-12-12 实测补）：单靠 urfilter 一个对照节点会误判——
    urfilter 自己挂了而手机还通时，旧逻辑直接报 egress_down 并跳过快照，
    通道明明能用却被判死。改双探：urfilter 通=路径通；urfilter 不通但
    眼睛口通=路径其实通（对照节点挂了），照常走快照；两个都不通才判
    路径断（egress_down，不扫描不告警不计手机失败）。
    返回 (path_ok, eyes_reachable)。"""
    if tunnel_ok():
        return True, None
    host = load_json(PHONE_STATE, {}).get("phone_ip", "<phone-tailnet-ip>")
    eyes = tcp_probe(host, EYES_PORT, timeout=8)
    return eyes, eyes


def snapshot_ok():
    """眼睛结构快照验活：返回 (ok, detail)。只报包名+元素数，不带通知内容。"""
    rc, out = run_phone("eyes", timeout=25)
    first = out.splitlines()[0] if out else ""
    # 2026-12-13: 0 elements / package None was counted OK and masked
    # a wedged eyes server (client slots exhausted by dead conns).
    import re as _re
    m = _re.search(r"\((\d+) elements", first)
    ok = rc == 0 and first.startswith("screen:") and m and int(m.group(1)) > 0
    return bool(ok), first[:160]



def eyes_recover():
    """眼睛服务楔死恢复（2026-12-13实测）：APK连接槽位(4)被中转死连接
    占满时 snapshot 缓存还活、gesture/ping 全挂，settings put 同值
    不重启进程救不回来。真恢复=杀本地 eyesd + force-stop 眼睛 +
    无障碍关→开静默重启，再以 >0 元素快照验活。全程无弹窗。"""
    subprocess.run(["pkill", "-f", "phone.py eyesd"],
                   capture_output=True, timeout=10)
    run_phone("shell", "am force-stop com.muse.eyes", timeout=30)
    run_phone("shell",
              "settings put secure enabled_accessibility_services ''; "
              "settings put secure accessibility_enabled 0", timeout=30)
    time.sleep(1.5)
    run_phone("shell",
              "settings put secure enabled_accessibility_services "
              "com.muse.eyes/com.muse.eyes.EyesService; "
              "settings put secure accessibility_enabled 1", timeout=30)
    for _ in range(4):
        time.sleep(3)
        ok, detail = snapshot_ok()
        if ok:
            return True, detail
    return False, detail

def adb_ok():
    rc, out = run_phone("status", timeout=25)
    return rc == 0 and "DOWN" not in out, (out.splitlines()[-1][:160] if out else "")


def sydney_class():
    """VM路径断时借道悉尼(urfilter尾麟节点)分型手机状态（2026-12-12补）：
    refused=手机在尾麟网内但眼睛/adb服务没开（需手机上开无线调试/眼睛）；
    timeout=手机不在网内；open=服务在、只是VM路径断。纯TCP，不调status。"""
    host = load_json(PHONE_STATE, {}).get("phone_ip", "<phone-tailnet-ip>")
    known = load_json(PHONE_STATE, {}).get("connect_port") or 39547
    code = (
        "import socket\n"
        f"for p in ({EYES_PORT},{known}):\n"
        " s=socket.socket(); s.settimeout(5)\n"
        " try:\n"
        f"  s.connect(('{host}',p)); print(p,'open')\n"
        " except ConnectionRefusedError: print(p,'refused')\n"
        " except Exception as e: print(p,type(e).__name__)\n"
        " s.close()\n")
    try:
        p = subprocess.run(
            ["ssh", "-i", str(Path.home() / ".ssh/id_ed25519"),
             "-o", "ControlMaster=no", "-o", "ControlPath=/tmp/kk-cloud-ssh.sock",
             "-o", "BatchMode=yes", "-o", "ConnectTimeout=8",
             "ubuntu@<relay-host-ip>", "python3 -"],
            input=code, capture_output=True, text=True, timeout=25)
        out = " ".join(p.stdout.split())
        if "open" in out:
            return f"sydney借道: 手机服务在({out})，只是VM路径断"
        if "refused" in out:
            return (f"sydney借道: 手机在尾麟网内但眼睛/adb端口关({out})，"
                    "需手机上开无线调试+眼睛无障碍")
        return f"sydney借道: 手机不在尾麟网内/无响应({out or 'ssh fail'})"
    except Exception as e:
        return f"sydney借道分型失败({type(e).__name__})"


def _adb_relay_ok():
    """中转口 adb 验活：shell echo 通才算中转可用。"""
    adb = BASE / "platform-tools" / "adb"
    try:
        p = subprocess.run([str(adb), "-s", f"127.0.0.1:{RELAY_LOCAL_PORT}",
                            "shell", "echo", "relay-ok"],
                           capture_output=True, text=True, timeout=20)
        return "relay-ok" in p.stdout
    except Exception:
        return False


def _relay_listener_pid():
    """查 15557 监听进程 PID（ss 输出解析），无监听返回 None。
    进程管理只认 PID 精确操作，绝不 pkill -f 模式匹配——
    模式会匹配到执行命令自身的 shell 把自己杀了（2026-12-12 已踩）。"""
    try:
        p = subprocess.run(["ss", "-ltnp"], capture_output=True,
                           text=True, timeout=10)
        for line in p.stdout.splitlines():
            if f"127.0.0.1:{RELAY_LOCAL_PORT}" in line and "pid=" in line:
                return int(line.split("pid=")[1].split(",")[0])
    except Exception:
        pass
    return None


def _is_our_relay(pid):
    """监听进程是不是我们的 ssh -L 中转（读 /proc cmdline 核对）。"""
    try:
        cmd = Path(f"/proc/{pid}/cmdline").read_bytes().replace(
            b"\0", b" ").decode(errors="replace")
        return "ssh" in cmd and f"{RELAY_LOCAL_PORT}:" in cmd
    except Exception:
        return False



def _local_port_listening(port):
    """本地口有没有监听（连得上=被占）。连接被拒=空闲。"""
    s = socket.socket()
    s.settimeout(0.5)
    try:
        s.connect(("127.0.0.1", port))
        return True
    except OSError:
        return False
    finally:
        s.close()


def alloc_fallback_relay_pair(start=FALLBACK_RELAY_BASE,
                              pairs=FALLBACK_RELAY_PAIRS, probe=None):
    """顺序试口分配一对备用中转本地口 (adb口, eyes口)。

    从 start 起成对递增（15560/15561、15562/15563、…），任一口
    有监听就整对跳过；首对双空闲即返回。试满 pairs 对仍无可用
    返回 None。probe 可注入便于离线测试（默认真探本地监听）。
    注意这是选口不是占口：挂中转时仍可能撞上竞态占用，调用方
    挂失败应再分配下一对重试（ensure_relay 已如此）。"""
    probe = probe or _local_port_listening
    for i in range(pairs):
        adb_port = start + 2 * i
        eyes_port = adb_port + 1
        if not probe(adb_port) and not probe(eyes_port):
            return adb_port, eyes_port
    return None


def discover_port_sydney(host, known):
    """无线调试端口变化自动发现（2026-12-13）：VM直连断时旧scan走
    隧道代理根本跑不了。改借道悉尼在尾麟网内扫手机临时端口段，
    已知端口先验、再全段并行扫（256线程），候选逐个回传，
    调用方以 adb shell 验活为准（开放≠adb）。"""
    code = (
        "import socket,sys\n"
        "from concurrent.futures import ThreadPoolExecutor\n"
        f"host='{host}'; known={known or 0}\n"
        "def probe(p):\n"
        " s=socket.socket(); s.settimeout(2)\n"
        " try:\n"
        "  s.connect((host,p)); return p\n"
        " except Exception: return None\n"
        " finally: s.close()\n"
        "if known and probe(known): print(known); sys.exit()\n"
        f"ports=[p for p in range({SCAN_LO},{SCAN_HI}+1) if p not in (known,{EYES_PORT})]\n"
        "with ThreadPoolExecutor(max_workers=256) as ex:\n"
        " for p in ex.map(probe,ports):\n"
        "  if p: print(p,flush=True)\n")
    try:
        p = subprocess.run(
            ["ssh", "-i", str(Path.home() / ".ssh/id_ed25519"),
             "-o", "ControlPath=/tmp/kk-cloud-ssh.sock",
             "-o", "BatchMode=yes", "-o", "ConnectTimeout=8",
             SYDNEY_SSH, "python3 -"],
            input=code, capture_output=True, text=True, timeout=180)
        return [int(x) for x in p.stdout.split() if x.isdigit()]
    except Exception:
        return []


def _spawn_relay(local_port, eyes_local_port, host, phone_port):
    """挂一条我们自己的悉尼中转（adb+eyes双转发），adb验活。
    返回 (ok, detail, pid)；失败必杀掉自己刚挂的 ssh——留着它
    会占住这对本地口，下一候选/下一对试口全被自己堵死。"""
    adb = BASE / "platform-tools" / "adb"
    subprocess.run([str(adb), "disconnect", f"127.0.0.1:{local_port}"],
                   capture_output=True, timeout=15)
    cmd = ["ssh", "-i", str(Path.home() / ".ssh/id_ed25519"),
           "-o", "ControlPath=/tmp/kk-cloud-ssh.sock",
           "-o", "BatchMode=yes", "-o", "ExitOnForwardFailure=yes",
           "-o", "ServerAliveInterval=30", "-o", "ServerAliveCountMax=3",
           "-L", f"{local_port}:{host}:{phone_port}",
           "-L", f"{eyes_local_port}:{host}:{EYES_PORT}",
           "-N", SYDNEY_SSH]
    with RELAY_LOG.open("ab") as lf:
        proc = subprocess.Popen(cmd, stdout=lf, stderr=lf,
                                start_new_session=True)
    for _ in range(15):
        time.sleep(1)
        if proc.poll() is not None:
            return False, f"relay ssh exited rc={proc.returncode}", None
        try:
            subprocess.run([str(adb), "connect", f"127.0.0.1:{local_port}"],
                           capture_output=True, text=True, timeout=15)
            p = subprocess.run([str(adb), "-s", f"127.0.0.1:{local_port}",
                                "shell", "echo", "relay-ok"],
                               capture_output=True, text=True, timeout=15)
            if "relay-ok" in p.stdout:
                return True, (f"relay up pid={proc.pid} "
                              f"local={local_port}/{eyes_local_port} "
                              f"phone_port={phone_port}"), proc.pid
        except Exception:
            pass
    try:
        proc.terminate()
        proc.wait(timeout=5)
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass
    return False, "relay listening but adb shell fail", None


def _set_phone_state(**kw):
    st = load_json(PHONE_STATE, {})
    st.update(kw)
    PHONE_STATE.write_text(json.dumps(st, ensure_ascii=False))


def ensure_relay():
    """保证悉尼中转可用，返回 (ok, detail)。
    已有监听先 adb 验活、通就接管不重复挂（棋局/手动挂的中转不杀）；
    监听在但 adb 不通且确是我们旧中转才按 PID 杀掉重挂；
    陌生进程占口不碰、直接报。挂中转后 adb connect + shell 验活。"""
    pid = _relay_listener_pid()
    if pid:
        # adb server 重启后连接表会丢：监听在先 connect 再验活
        adb0 = BASE / "platform-tools" / "adb"
        try:
            subprocess.run([str(adb0), "connect",
                            f"127.0.0.1:{RELAY_LOCAL_PORT}"],
                           capture_output=True, text=True, timeout=30)
        except Exception:
            pass
        if _adb_relay_ok():
            # 接管主口中转时把 state 里的备用口记录切回主口对，
            # 否则 phone.py 还指着已死的备用口（2026-12-13 挪口后患）
            _set_phone_state(relay_local_port=RELAY_LOCAL_PORT,
                             eyes_relay_port=EYES_RELAY_PORT)
            save_state(relay={"pid": pid, "port": RELAY_LOCAL_PORT,
                              "adopted": True, "ts": int(time.time())})
            return True, f"relay adopted pid={pid} adb ok"
        if not _is_our_relay(pid):
            # 2026-12-13: live relay is an ssh mux forward; when the
            # phone wireless-debug port rotates its target goes stale
            # and "not ours, untouched" dead-ended heal forever.
            # Discover the new phone port via Sydney and spawn our
            # own relay on fallback local ports, recorded in
            # state.json for phone.py. Mux untouched. Fallback ports
            # are allocated by sequential pair probing from 15560
            # (alloc_fallback_relay_pair) — a hardcoded pair died
            # when stale mux forwards occupied it too (second round:
            # 15557/15559/15560/15561 all held, manual move to
            # 15660/15661). Spawn failure (port race) retries the
            # next free pair for the same candidate.
            pst0 = load_json(PHONE_STATE, {})
            host0 = pst0.get("phone_ip", "<phone-tailnet-ip>")
            known0 = pst0.get("connect_port")
            for cand in discover_port_sydney(host0, known0):
                tried_from = FALLBACK_RELAY_BASE
                for _attempt in range(8):
                    pair = alloc_fallback_relay_pair(start=tried_from)
                    if pair is None:
                        return False, (
                            f"relay port {RELAY_LOCAL_PORT} held by "
                            f"pid={pid} (not ours) and no free fallback "
                            f"local port pair from {FALLBACK_RELAY_BASE}")
                    local_port, eyes_local_port = pair
                    ok2, detail2, relay_pid = _spawn_relay(
                        local_port, eyes_local_port, host0, cand)
                    if ok2:
                        _set_phone_state(connect_port=cand,
                                         relay_local_port=local_port,
                                         eyes_relay_port=eyes_local_port)
                        save_state(relay={"pid": relay_pid,
                                          "port": local_port,
                                          "eyes_port": eyes_local_port,
                                          "adopted": False,
                                          "ts": int(time.time())})
                        return True, (f"port rediscovered "
                                      f"{known0}->{cand}; {detail2}")
                    if "exited" not in detail2:
                        break  # adb 验活失败=候选不是 adb，换下一候选
                    tried_from = local_port + 2  # 口竞态被占，试下一对
            return False, (f"relay port {RELAY_LOCAL_PORT} held by pid={pid} "
                           "(not ours) and Sydney port discovery found "
                           "no adb-verified port")
        try:
            os.kill(pid, 15)
            time.sleep(2)
        except OSError:
            pass
    pst = load_json(PHONE_STATE, {})
    host = pst.get("phone_ip", "<phone-tailnet-ip>")
    known = pst.get("connect_port") or 43047
    # 主口对优先（15557 adb + 15559 eyes；eyes 必须同挂，只挂 adb
    # 会让 eyesd 只剩已断直连，2026-12-13）。eyes 主口被陈旧转发
    # 占而 adb 主口空闲时，整对改走顺序试口分配，不写死。
    if not _local_port_listening(EYES_RELAY_PORT):
        local_port, eyes_local_port = RELAY_LOCAL_PORT, EYES_RELAY_PORT
    else:
        pair = alloc_fallback_relay_pair()
        if pair is None:
            return False, ("eyes relay port "
                           f"{EYES_RELAY_PORT} held and no free "
                           "fallback local port pair")
        local_port, eyes_local_port = pair
    ok, detail, relay_pid = _spawn_relay(local_port, eyes_local_port,
                                         host, known)
    if ok:
        _set_phone_state(relay_local_port=local_port,
                         eyes_relay_port=eyes_local_port)
        save_state(relay={"pid": relay_pid, "port": local_port,
                          "eyes_port": eyes_local_port,
                          "adopted": False, "ts": int(time.time())})
        return True, detail
    return False, detail


def check():
    """探活：眼睛快照(>0元素)为准。2026-12-13修：中转adb通不再掩盖
    眼睛楔死——眼睛不通就报DOWN让guard调heal自愈。"""
    ok, detail = snapshot_ok()
    if ok:
        port = load_json(PHONE_STATE, {}).get("connect_port")
        save_state(last_ok_port=port, last_check_ok=int(time.time()),
                   last_detail=detail, consecutive_fails=0)
        print(f"OK {detail} port={port}")
        return 0
    if _relay_listener_pid() and _adb_relay_ok():
        save_state(last_detail=f"eyes down, relay adb ok; eyes:{detail}")
        print(f"DOWN eyes down, relay adb ok (heal can recover) eyes:{detail}")
        return 1
    if not path_class()[0]:
        detail2 = "egress_down: VM隧道代理不通；" + sydney_class()
        save_state(last_detail=detail2)
        print(f"DOWN {detail2}")
        return 1
    aok, adetail = adb_ok()
    st = load_json(STATE, {})
    save_state(consecutive_fails=st.get("consecutive_fails", 0) + 1,
               last_detail=f"eyes:{detail} adb_ok={aok} {adetail}")
    print(f"DOWN eyes:{detail} adb_ok={aok}")
    return 1


def tcp_probe(host, port, timeout=6):
    """经运行时隧道纯 TCP CONNECT 探活（不调 tailscale status）。"""
    u = urlparse(os.environ.get("HTTPS_PROXY") or
                 os.environ.get("https_proxy") or "")
    if not u.hostname:
        return False
    try:
        s = socket.create_connection((u.hostname, 3130), timeout=timeout)
        lines = [f"CONNECT {host}:{port} HTTP/1.1", f"Host: {host}:{port}"]
        if u.username:
            lines.append("Proxy-Authorization: Basic " + base64.b64encode(
                f"{u.username}:{u.password or ''}".encode()).decode())
        s.sendall(("\r\n".join(lines) + "\r\n\r\n").encode())
        d = s.recv(4096)
        s.close()
        return b" 200" in d.split(b"\r\n")[0]
    except Exception:
        return False


def discover_port(host, known_port):
    """端口变了：分块并行扫描临时端口段，块内有开放端口立刻 adb 验证，
    找到即停（实测 128 并行/3s 超时（512 并行实测把隧道代理打限流，禁用）；
    期望一半。第一遍没找到再用 4s 超时补扫一遍防漏检）。"""
    candidates = []
    ports = [p for p in range(SCAN_LO, SCAN_HI + 1)
             if p not in (known_port, EYES_PORT)]
    for timeout in (3, 5):
        for i in range(0, len(ports), 2000):
            block = ports[i:i + 2000]
            with ThreadPoolExecutor(max_workers=128) as ex:
                opens = [p for p, o in zip(block, ex.map(
                    lambda p: tcp_probe(host, p, timeout=timeout), block)) if o]
            for port in opens:
                if port in candidates:
                    continue
                candidates.append(port)
                if not tcp_probe(host, port, timeout=8):
                    continue
                run_phone("connect", str(port), timeout=60)
                aok, _ = adb_ok()
                if aok:
                    return port, candidates
        if candidates:
            break
    return None, candidates


def alert_once(kind, detail):
    """一句话告警，同类 6 小时内只报一次。"""
    st = load_json(STATE, {})
    key = f"alert_{kind}_ts"
    if time.time() - st.get(key, 0) < 6 * 3600:
        return
    save_state(**{key: int(time.time())})
    rec = {"ts": int(time.time()), "check": "phone_heal",
           "status": kind, "detail": detail[:300], "reported": False}
    try:
        with ALERTS.open("a") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except OSError:
        pass


VERIFY_MSG = "安卓机弹了验证提示，在手机上点一次允许就行，点完我自己接着验活。"
FAIL_MSG = "安卓通道自动恢复没成功，卡在{step}，等你方便时看一眼无线调试开着没。"


def heal():
    t0 = time.time()
    steps = []
    if not path_class()[0]:
        # VM 直连路径断：先分型——悉尼探活手机端口 open 说明手机活着，
        # 挂自动中转绕道，不扫端口、不告警、不误判手机离线。
        cls = sydney_class()
        steps.append(cls)
        if "手机服务在" in cls:
            rok, rdetail = ensure_relay()
            steps.append(rdetail)
            if rok:
                sok, sdetail = snapshot_ok()
                if not sok:
                    rok2, rdetail2 = eyes_recover()
                    steps.append(f"eyes_recover ok={rok2} {rdetail2}")
                    if not rok2:
                        save_state(last_heal={"ts": int(time.time()),
                                              "ok": False, "steps": steps})
                        print("FAIL eyes recover:", "; ".join(steps))
                        return 1
                    sdetail = rdetail2
                return _recovered(t0, steps, RELAY_LOCAL_PORT, sdetail)
        save_state(last_detail="egress_down: heal 跳过（隧道不通）")
        print("SKIP egress_down tunnel unreachable;", "; ".join(steps))
        return 1
    # 已通就不重复动作
    ok, detail = snapshot_ok()
    if ok:
        print(f"already OK {detail}")
        save_state(last_ok_port=load_json(PHONE_STATE, {}).get("connect_port"),
                   last_check_ok=int(time.time()), consecutive_fails=0)
        return 0
    steps.append("snapshot down")
    # adb 还通(中转或直连)而眼睛楔死：直接 force-stop 重启眼睛，
    # 不进端口扫描。2026-12-13 槽位耗尽实测恢复路。
    if (_relay_listener_pid() and _adb_relay_ok()) or adb_ok()[0]:
        rok, rdetail = eyes_recover()
        steps.append(f"eyes_recover ok={rok} {rdetail}")
        if rok:
            return _recovered(t0, steps, RELAY_LOCAL_PORT, rdetail)
    pst = load_json(PHONE_STATE, {})
    host, known = pst.get("phone_ip", "<phone-tailnet-ip>"), pst.get("connect_port")

    # 1) 已知端口重连 adb
    aok, adetail = adb_ok()
    if not aok:
        rc, out = run_phone("connect", timeout=60)
        steps.append(f"reconnect known port {known}: rc={rc}")
        aok, adetail = adb_ok()
    if aok:
        # 2) adb 通但眼睛不通：恢复无障碍服务（之前已批准开启的状态）
        run_phone("shell",
                  "settings put secure enabled_accessibility_services "
                  "com.muse.eyes/com.muse.eyes.EyesService; "
                  "settings put secure accessibility_enabled 1",
                  timeout=60)
        steps.append("eyes accessibility restored")
        time.sleep(3)
        ok, detail = snapshot_ok()
        if ok:
            return _recovered(t0, steps, known, detail)
    else:
        # 2.5) 直连 adb 不通：悉尼探活 open 就挂自动中转绕道，
        #      中转通即通道可用，不进端口扫描、不告警。
        cls = sydney_class()
        steps.append(cls)
        if "手机服务在" in cls:
            rok, rdetail = ensure_relay()
            steps.append(rdetail)
            if rok:
                return _recovered(t0, steps, RELAY_LOCAL_PORT,
                                  "relay adb ok (direct adb down)")
        # 3) adb 不通：眼睛端口探活只作参考（眼睛服务死了也会不通，
        #    不能据此判手机离线），一律扫描发现新端口再分型
        eyes_reachable = tcp_probe(host, EYES_PORT)
        steps.append(f"eyes port reachable={eyes_reachable}")
        # 扫描节流：全段扫描最快 30 分钟一次（防隧道限流/无谓负载）；
        # 眼睛口通说明手机在网、只是调试端口变了，这种情况不受节流。
        st = load_json(STATE, {})
        if not eyes_reachable and time.time() - st.get("last_scan_ts", 0) < 1800:
            steps.append("scan throttled (phone likely asleep/offline)")
            save_state(last_heal={"ts": int(time.time()), "ok": False,
                                  "steps": steps})
            print("FAIL throttled:", "; ".join(steps))
            return 1
        # 4) 扫描发现无线调试新端口
        steps.append("scanning for new wireless-debug port")
        save_state(last_scan_ts=int(time.time()))
        port, cands = discover_port(host, known)
        steps.append(f"scan candidates={cands} chosen={port}")
        if port:
            run_phone("shell",
                      "settings put secure enabled_accessibility_services "
                      "com.muse.eyes/com.muse.eyes.EyesService; "
                      "settings put secure accessibility_enabled 1",
                      timeout=60)
            time.sleep(2)
            ok, detail = snapshot_ok()
            if ok:
                return _recovered(t0, steps, port, detail)
        else:
            # 分型：有开放端口但 adb 连不上=要验证/重新配对；
            # 一个开放端口都没有且眼睛也不通=手机不在网内/无线调试关了
            save_state(last_heal={"ts": int(time.time()), "ok": False,
                                  "steps": steps})
            if cands:
                alert_once("needs_verify", VERIFY_MSG)
            else:
                alert_once("down", FAIL_MSG.format(
                    step="手机不在尾麟网内或无线调试关了"))
            print("FAIL no adb port found:", "; ".join(steps))
            return 1
    save_state(last_heal={"ts": int(time.time()), "ok": False, "steps": steps})
    alert_once("down", FAIL_MSG.format(step="眼睛快照"))
    print("FAIL:", "; ".join(steps))
    return 1


def _recovered(t0, steps, port, detail):
    took = round(time.time() - t0, 1)
    save_state(last_ok_port=port, last_check_ok=int(time.time()),
               consecutive_fails=0,
               last_heal={"ts": int(time.time()), "ok": True,
                          "took_s": took, "steps": steps, "port": port})
    print(f"RECOVERED in {took}s port={port} {detail} steps={steps}")
    return 0


def test_disconnect():
    """受控断开：断 adb 连接 + 杀本地转发器（不动无线调试/锁屏），再 heal。"""
    print("== before ==")
    rc = check()
    print("== disconnecting adb + forwarder ==")
    adb = BASE / "platform-tools" / "adb"
    subprocess.run([str(adb), "disconnect", "127.0.0.1:15555"],
                   capture_output=True, timeout=30)
    subprocess.run(["pkill", "-f", "phone.py.*forwarder|run_forwarder"],
                   capture_output=True, timeout=30)
    # 转发器是 phone.py 的 detached 子进程，按监听端口找
    subprocess.run("fuser -k 15555/tcp 15556/tcp 2>/dev/null; true",
                   shell=True, capture_output=True, timeout=30)
    time.sleep(2)
    print("== heal ==")
    t0 = time.time()
    rc = heal()
    print(f"== test done rc={rc} total={round(time.time()-t0,1)}s ==")
    return rc


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "check"
    if cmd == "relay":
        ok, detail = ensure_relay()
        print(("OK " if ok else "FAIL ") + detail)
        sys.exit(0 if ok else 1)
    sys.exit({"check": check, "heal": heal,
              "test-disconnect": test_disconnect}.get(cmd, check)())
