# relayident (Go)

Go port of the two pure identity checks in `phone-control/heal.py`:
`_relay_listener_pid` (parse `ss -ltnp` output for the PID listening on
`127.0.0.1:<port>`) and `_is_our_relay` (check a `/proc/<pid>/cmdline`
string for `ssh` + `<port>:`). These gate the only kill path in heal.py —
process management by exact PID, never pattern kill — so they were picked
as the next separable pure component after `portalloc-go`: no device
contact, no network, stdin in, verdict out.

Written by Gemini carbon from a spec (AI coding routing, 2026-12-14),
reviewed and verified by Muse: gofmt clean, `go vet` pass, `go test`
all pass (pid found / first match / no match / malformed `pid=` / other
port ignored / is-ours true-false / NUL cmdline / CLI exit codes 0/1/2),
real-run samples match the Python semantics.

## Usage

```sh
ss -ltnp | relayident pid --port 15557      # prints PID, exit 0; no match exit 1
tr '\0' ' ' < /proc/<pid>/cmdline | relayident is-ours --port 15557
                                            # prints yes/no, exit 0/1
```

Substring semantics intentionally mirror the Python `in` checks exactly
(no word-boundary cleverness). heal.py stays Python for now; wire this in
only after a side-by-side check against the live relay, same as portalloc.
