# uianodes-go

The pure uiautomator XML parsing from `phone.py` (`_uia_nodes`, minus
the adb shell call) as a standalone Go CLI. No device contact, no
network: dump text goes in on stdin, the node list `nodecompact-go`
consumes comes out as JSON, so the two chain directly
(`uiautomator dump | uianodes | nodecompact`). `phone.py` stays
authoritative until a side-by-side integration check, same as the
earlier components (`portalloc-go`, `relayident-go`, `snapcheck-go`,
`healdecide-go`, `gesturepath-go`, `shotbudget-go`, `nodecompact-go`).

Why Go: this is a stream parser on the snapshot hot path; a single
static binary with bounded input beats spawning Python per dump, and
`encoding/xml` tokenizes without building a DOM.

## Usage

```sh
go build -o uianodes .
adb shell 'uiautomator dump /sdcard/window_dump.xml >/dev/null 2>&1; cat /sdcard/window_dump.xml' | ./uianodes
# [{"text":"微信","desc":"","class":"TextView","clickable":true,
#   "editable":false,"bounds":[0,100,200,300],"center":[100,200]}]
```

Exit codes: `0` ok, `2` usage or input error (message on stderr).

## Equivalence notes

Mirrors `_uia_nodes` exactly, quirks included:

- Shell noise before `<?xml` is skipped (`xml.find` semantics); with
  no declaration the whole text is parsed as-is.
- Nodes are collected in document order, including the root element
  itself when it is a `<node>`; namespaced tags/attributes do not
  match, as with ElementTree's `{ns}node` keys.
- `bounds` must match `\[(\d+),(\d+)\]\[(\d+),(\d+)\]` anchored at
  the start — trailing junk is tolerated, a leading space or a
  negative coordinate drops the node.
- `class` is shortened after the last dot; `editable` is the
  substring test `"EditText" in class` on the full class name, so
  `MyEditTextBox` counts; `clickable` is exactly `"true"`.
- Missing attributes default to empty/false; `center` floors.

Deliberate hardening differences (fail closed, exit 2, where Python
would crash or read unbounded input): stdin capped at 16 MiB;
`DOCTYPE` rejected (uiautomator never emits one, and Go does not
expand internal entities the way ElementTree does, so accepting it
would silently diverge); bounds values beyond int64 rejected instead
of Python's arbitrary precision; non-whitespace text outside the
root rejected, as ElementTree does; duplicate attributes rejected,
as ElementTree does (Go's decoder would silently keep the last).

## Tests

```sh
go vet ./...
go test ./...
```

Boundary cases cover the noise prefix, bounds anchoring/trailing
junk/negatives, attribute defaults, the EditText substring rule,
root-is-node nesting, entities, malformed input, and the size cap.
Verified against the Python semantics with a 300-case randomized
differential harness — every output identical.
