# portalloc (Go)

Go port of `alloc_fallback_relay_pair` + `_local_port_listening` from
`phone-control/heal.py` — the first heal component moved to Go, chosen
because it is a pure function with an injectable probe: no device contact,
no relay spawning, no state files, no tailscale status polling.

## Behavior (equivalent to the Python original)

- Probe fallback relay local port pairs from 15560, stepping by 2
  (15560/15561, 15562/15563, …), at most 64 pairs (15560–15687).
- If either port of a pair has a listener (local TCP connect succeeds,
  0.5s timeout), skip the whole pair. First fully free pair wins.
- Selection is not reservation: binding can still race a new listener;
  the caller retries the next pair (as `ensure_relay` already does).
- The process holding a port is never touched.

## Usage

```
portalloc [start] [pairs]   # prints "<adb_port> <eyes_port>", exit 1 if none free
```

## Build & test

```
go vet ./... && go test ./... && go build -o portalloc .
```

Single static binary, no dependencies. `heal.py` keeps the Python
implementation for now; this binary is the drop-in replacement candidate
once wired into `ensure_relay` behind the same pair-selection contract.
