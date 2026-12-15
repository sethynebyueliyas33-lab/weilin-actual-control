
## Subcommands & Exit Codes

Exit code conventions across all subcommands:
- `0`: affirmative / healthy / condition holds (or classification succeeded for `sydney`)
- `1`: negative / unhealthy / condition does not hold
- `2`: usage, argument parsing, or I/O error (usage written to `stderr`)

| Subcommand | Arguments | Stdin | Stdout | Exit `0` | Exit `1` |
|---|---|---|---|---|---|
| `path` | `<tunnel:0\|1> <eyes:0\|1\|->` | unused | `path_ok=<0\|1> eyes=<0\|1\|->` | `path_ok == 1` | `path_ok == 0` |
| `sydney` | *(none)* | probe output | `service-up` \| `ports-closed` \| `offline` | always (on read ok) | never |
| `scan-throttled` | `<eyes:0\|1> <last_scan_ts> <now>` | unused | `throttled` \| `allowed` | `throttled` | `allowed` |
| `alert-due` | `<last_alert_ts> <now>` | unused | `due` \| `suppressed` | `due` | `suppressed` |
| `adb-ok` | `<rc>` | command output | `ok` \| `down` | `ok` | `down` |

*Note on `path`:* `eyes=-` indicates the fallback probe was skipped because the tunnel was up (`tunnel=1`). Passing `tunnel=0` with `eyes=-` is rejected as a usage error (exit `2`).

## Python (`heal.py`) to Go Equivalence

| Decision | `heal.py` Semantics | `healdecide` Go Equivalent |
|---|---|---|
| Path classification | `if tunnel_ok: return True, None`<br>`eyes = tcp_probe(...); return eyes, eyes` | `pathClass(tunnelOK, eyesOK)` -> `(true, nil)` if `tunnelOK`, else `(*eyesOK, eyesOK)` |
| Sydney probe class | `"open" in out` -> `"service-up"`<br>`elif "refused" in out` -> `"ports-closed"`<br>`else` -> `"offline"` | `sydneyClass(out)` using `strings.Contains` with `"open"` evaluated before `"refused"` |
| Scan throttle | `(not eyes_reachable) and (now - last_scan < 1800)` (negative skew `< 1800` throttles) | `scanThrottled(eyesReachable, lastScanTS, now)` -> `!eyesReachable && now-lastScanTS < 1800` |
| Alert cooldown | `(now - last_alert) >= 6 * 3600` (`last_alert == 0` is due; negative skew not due) | `alertDue(lastAlertTS, now)` -> `now-lastAlertTS >= 21600` |
| ADB health check | `rc == 0 and "DOWN" not in out` (case-sensitive substring) | `adbOK(rc, out)` -> `rc == 0 && !strings.Contains(out, "DOWN")` |
