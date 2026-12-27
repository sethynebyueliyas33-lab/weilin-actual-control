# snapcheck (Go)

Go port of the pure verdict inside `snapshot_ok()` in
`phone-control/heal.py`: given the eyes command's exit code and the first
line of its output, decide whether the eyes snapshot really proves the
channel is alive.

```python
first = out.splitlines()[0] if out else ""
m = re.search(r"\((\d+) elements", first)
ok = rc == 0 and first.startswith("screen:") and m and int(m.group(1)) > 0
```

This gate exists because of a real miss (2026-12-13): a wedged eyes
server returned `0 elements` / package None and was counted OK, masking
dead client slots. Only a `screen:` line with >0 elements counts, and
(not yet in heal.py) a missing package -- printed as the literal
`None/...` or `/...` by `phone.py` -- reads as down even with a stale
>0 count; the count must also be followed by `,` or `)` as the producer
prints it, so `(42 elementsXYZ` cannot pass. Whitespace after the
colon is normalized before the missing-package check, so
`screen:None/...`, extra spaces or a tab cannot dodge that gate by
spacing alone. It is
the next separable pure component after `portalloc-go` and
`relayident-go`: no device contact, no network, stdin in, verdict out.

Written by Gemini carbon from a spec (AI coding routing, 2026-12-14),
reviewed and verified by Muse: gofmt clean, `go vet` pass, `go test`
all pass, real-run samples match the Python semantics (including huge
element counts, which are checked by non-zero digit instead of integer
parsing so they cannot overflow).

## Usage

```sh
phone.py eyes > /tmp/eyes.out; rc=$?
head -c 4096 /tmp/eyes.out | snapcheck "$rc"   # prints ok/down, exit 0/1
```

Only the first stdin line is judged, mirroring `splitlines()[0]`.
Wrong arguments exit 2. heal.py stays Python for now; wire this in only
after a side-by-side check against live snapshots, same as the earlier
components.
