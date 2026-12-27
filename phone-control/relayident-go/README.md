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

Semantics mirror the Python checks, with one deliberate hardening: this
PID gates a kill, so the port must match exactly (searching 1555 must
not claim the listener on 15557), the PID must be positive (pid=0
would signal the caller's process group), argv[0]'s program name must be
exactly `ssh` (not sshd, an `ssh` path component, or `ssh` as a
later argument of another program), and `<port>:`
must not be the tail of a longer port number. heal.py stays Python for now; wire this in
only after a side-by-side check against the live relay, same as portalloc.
