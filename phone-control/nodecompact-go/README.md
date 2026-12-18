# nodecompact-go

The pure node-compaction verdict from `phone.py` (`_compact`, fed by
`_uia_nodes`) as a standalone Go CLI. No device contact, no network:
uiautomator-shaped nodes go in as JSON, the compacted snapshot nodes
come out. `phone.py` stays authoritative until a side-by-side
integration check; this is the equivalent-replacement candidate, same
as the earlier components (`portalloc-go`, `relayident-go`,
`snapcheck-go`, `healdecide-go`, `gesturepath-go`, `shotbudget-go`).

Why this component: every uiautomator snapshot passes through
`_compact` — it decides which elements the agent sees at all. Its
rules are small but quirky, and the quirks are load-bearing (see
below), so they are pinned by tests and a differential harness
against the Python semantics before any wiring-in.

## Usage

```sh
go build -o nodecompact .

echo '[{"text":"微信","desc":"","class":"TextView","clickable":true,
        "editable":false,"bounds":[0,0,10,10],"center":[5,5]}]' \
  | ./nodecompact
# [{"label":"微信","class":"TextView","clickable":true,"editable":false,"bounds":[0,0,10,10],"center":[5,5]}]
```

Exit codes: `0` ok, `2` usage or input error (message on stderr).

## Equivalence notes

Mirrors `_compact` exactly, quirks included:

- `label = (text or desc or "").strip()` — text wins; desc is used
  only when text is empty. Whitespace-only text does **not** fall
  through to desc; it strips to empty.
- Unlabeled nodes survive only when clickable or editable.
- Label `"null"` (uiautomator's missing-text marker) becomes empty
  and then survives only when clickable — an editable-only `"null"`
  node is dropped, unlike a plain empty editable node.
- Dedupe key is `(label, bounds)` with the label **before** the
  120-rune truncation, so labels differing only past rune 120 are
  not duplicates. Truncation is by rune, like Python's `label[:120]`.
- Stable sort by `(bounds[1], bounds[0])`: top-to-bottom, then
  left-to-right; equal keys keep input order.
- Stripping matches Python `str.strip()`, including the C0
  separators `\x1c`–`\x1f` Go's `unicode.IsSpace` misses.

Deliberate hardening differences (fail closed, exit 2, where Python
would crash with `KeyError`/`TypeError` or read unbounded input):
stdin capped at 16 MiB; every node must carry all seven fields with
the right types; `bounds` exactly 4 integers, `center` exactly 2;
non-array top level and trailing data rejected.

## Tests

```sh
go vet ./...
go test ./...
```

Boundary cases cover text/desc precedence, whitespace-only text,
the `"null"` keep/drop matrix, dedupe before truncation, rune-wise
truncation, stable sort ties, malformed input, and the size cap.
Verified against the Python semantics with a randomized
differential harness — every output identical.
