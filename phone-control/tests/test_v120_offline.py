#!/usr/bin/env python3
"""Offline tests for v1.2.0 code-debt fixes — no phone involved.

1. heal.alloc_fallback_relay_pair: sequential pair probing skips
   occupied ports (stale mux forwards), honors start offset,
   returns None when every pair is occupied.
2. heal._spawn_relay: adb-verify failure terminates the ssh it
   spawned (a leaked relay would occupy the pair forever).
3. phone shot budget: deadline math; cmd_shot refuses to enter
   the screencap fallback when the remaining budget is too small
   (the 57s serial-fallback regression), and still returns
   normally when the eyes shot succeeds.
"""
import importlib.util
import os
import sys
import types

HERE = os.path.dirname(os.path.abspath(__file__))


def load(name, filename):
    spec = importlib.util.spec_from_file_location(
        name, os.path.join(HERE, "..", filename))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


heal = load("heal", "heal.py")
phone = load("phone", "phone.py")

passed = []


def check(name, cond):
    assert cond, f"FAIL: {name}"
    passed.append(name)
    print(f"ok: {name}")


# 1. allocator
occupied = {15560, 15561, 15562}  # stale forwards on first pairs
pair = heal.alloc_fallback_relay_pair(probe=lambda p: p in occupied)
check("allocator skips occupied pairs", pair == (15564, 15565))

occupied2 = set(range(15560, 15660))  # everything up to manual-move pair
pair2 = heal.alloc_fallback_relay_pair(probe=lambda p: p in occupied2)
check("allocator reaches 15660/15661 when earlier pairs held",
      pair2 == (15660, 15661))

pair3 = heal.alloc_fallback_relay_pair(start=15564,
                                       probe=lambda p: p == 15565)
check("allocator honors start offset, half-occupied pair skipped",
      pair3 == (15566, 15567))

pair4 = heal.alloc_fallback_relay_pair(pairs=4, probe=lambda p: True)
check("allocator returns None when all pairs occupied", pair4 is None)

pair5 = heal.alloc_fallback_relay_pair(probe=lambda p: False)
check("allocator first pair when free", pair5 == (15560, 15561))

# 2. _spawn_relay failure kills its ssh
killed = {"terminate": False}


class FakeProc:
    pid = 424242
    returncode = None

    def poll(self):
        return None

    def terminate(self):
        killed["terminate"] = True

    def wait(self, timeout=None):
        return 0

    def kill(self):
        killed["terminate"] = True


real_popen = heal.subprocess.Popen
real_run = heal.subprocess.run
real_sleep = heal.time.sleep
heal.subprocess.Popen = lambda *a, **k: FakeProc()
heal.subprocess.run = lambda *a, **k: types.SimpleNamespace(
    stdout="", stderr="", returncode=0)
heal.time.sleep = lambda s: None
try:
    ok, detail, pid = heal._spawn_relay(15560, 15561, "127.0.0.1", 39689)
finally:
    heal.subprocess.Popen = real_popen
    heal.subprocess.run = real_run
    heal.time.sleep = real_sleep
check("spawn_relay adb-verify failure reported", ok is False and pid is None)
check("spawn_relay failure terminates its ssh", killed["terminate"])

# 3. shot budget
check("shot deadline default budget",
      phone._shot_deadline(1000.0) == 1000.0 + phone.SHOT_BUDGET_S)
check("shot deadline full = 45s hard cap",
      phone._shot_deadline(1000.0, full=True) == 1045.0)
check("shot remaining math",
      phone._shot_remaining(1020.0, now=1012.5) == 7.5)

# eyes fails + tiny budget -> refuse fallback, never connect
real_budget = phone.SHOT_BUDGET_S
real_eyes_shot = phone._eyes_shot
real_ensure = phone.ensure_connected
phone.SHOT_BUDGET_S = 0.01
phone._eyes_shot = lambda *a, **k: (_ for _ in ()).throw(
    RuntimeError("eyes timeout"))


def _explode(st, **k):
    raise AssertionError("ensure_connected must not be reached")


phone.ensure_connected = _explode
try:
    try:
        phone.cmd_shot({})
        refused = False
    except RuntimeError as e:
        refused = "not entering screencap fallback" in str(e)
finally:
    phone.SHOT_BUDGET_S = real_budget
    phone._eyes_shot = real_eyes_shot
    phone.ensure_connected = real_ensure
check("cmd_shot refuses fallback when budget nearly spent", refused)

# eyes succeeds -> normal return, timeout passed within budget
seen = {}


def fake_eyes_shot(st, out, scale=0.33, quality=65, timeout=None):
    seen["timeout"] = timeout
    return 12345, 415, 924


phone._eyes_shot = fake_eyes_shot
try:
    phone.cmd_shot({}, out="/tmp/phone-eye-test.jpg")
finally:
    phone._eyes_shot = real_eyes_shot
check("cmd_shot eyes success path", seen["timeout"] is not None
      and 0 < seen["timeout"] <= phone.SHOT_EYES_TIMEOUT_S)

print(f"\n{len(passed)} offline tests passed (no phone touched)")
