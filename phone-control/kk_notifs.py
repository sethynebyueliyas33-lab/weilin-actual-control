#!/usr/bin/env python3
"""Drain WeChat notification events captured by the resident eyes APK.

Prints one JSON object: {"notifs":[...]} with only com.tencent.mm
entries (title/body/text/ts). Used by the wechat-xiaohao-watch hook
poll script: KK (clone, user 999) friend-DM new messages surface as
Android notifications; the eyes accessibility service captures them
(TYPE_NOTIFICATION_STATE_CHANGED) and queues them for draining here.
Exit 0 always; empty list when the phone/eyes is unreachable.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import phone  # noqa: E402


def main():
    out = {"notifs": []}
    try:
        st = phone.load_state()
        s, f = phone._eyes_connect(st)
        f.write((json.dumps({"cmd": "notifs"}) + "\n").encode())
        line = f.readline().decode("utf-8", "replace").strip()
        s.close()
        data = json.loads(line)
        out["notifs"] = [n for n in data.get("notifs", [])
                         if n.get("pkg") == "com.tencent.mm"]
    except Exception as e:  # phone offline etc: stay silent upstream
        out["error"] = str(e)[:200]
    print(json.dumps(out, ensure_ascii=False))


if __name__ == "__main__":
    main()
