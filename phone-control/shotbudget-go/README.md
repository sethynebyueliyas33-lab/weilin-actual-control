# shotbudget-go

The pure shot-budget decisions from `phone.py` (`_shot_deadline` /
`_shot_remaining` and the stage gates inside `cmd_shot`) as a
standalone Go CLI. No device contact, no network, no clock reads:
elapsed time goes in, the plan comes out. `phone.py` stays
authoritative until a side-by-side integration check; this is the
equivalent-replacement candidate, same as the earlier components
(`portalloc-go`, `relayident-go`, `snapcheck-go`, `healdecide-go`,
`gesturepath-go`).

Why this component: the budget logic is the guard that keeps a
screenshot inside the 45s speed hard cap. It exists because of a
real miss (2026-12-13): an eyes shot timeout fell through to serial
screencap stages with no total guard and took 57s. The decisions are
pure arithmetic on one remaining-time value, so they port exactly
and test exhaustively at the boundaries.

## Usage

```sh
go build -o shotbudget .

./shotbudget plan 0 0        # elapsed_s, full:0|1
# budget_s=20
# remaining_s=20
# eyes_timeout_s=12
# fallback_allowed=yes
# execout_timeout_s=12
# file_stage_allowed=yes
# file_timeout_s=10
# pull_allowed=yes
# pull_timeout_s=20

./shotbudget plan 12.5 0     # eyes failed late: fallback refused
# ...
# fallback_allowed=no

./shotbudget deadline 1000 1
# deadline=1045
```

Exit codes: `0` ok, `2` usage error.

## Equivalence notes

Constants mirror `phone.py`: `SPEED_BUDGET_S=45`,
`SHOT_BUDGET_S=20`, `SHOT_EYES_TIMEOUT_S=12`,
`SHOT_FALLBACK_MIN_S=8`. Formulas, verbatim:

- deadline: `t0 + (45 if full else 20)`
- eyes timeout (normal only; `--full` never tries eyes, printed
  as `-`): `min(12, max(1, remaining - 8))`
- fallback gate (checked after an eyes failure and again after
  connecting): `remaining >= 8`
- screencap exec-out timeout: `max(1, min(20, remaining * 0.6))`
- screencap-to-file gate: `remaining >= 4`; its timeout
  `max(1, remaining * 0.5)`
- pull gate: `remaining > 0`; its timeout `max(1, remaining)`

In `phone.py` each stage re-reads the clock before applying its
formula, so `plan` is a snapshot at one elapsed value: a caller
wiring this in must recompute with the fresh elapsed time at each
stage. The formulas are the equivalence claim, not the snapshot.

Deliberate differences: NaN/Inf inputs are usage errors (exit 2);
Python would propagate them through the comparisons. Negative
elapsed (clock skew) is accepted, but remaining is clamped to the
budget: unclamped, Python's formulas give pull/file timeouts above
the hard cap (elapsed=-10 → pull 30s on a 20s budget), which is
what the budget exists to prevent. Elapsed >= 0 is unaffected.

## Tests

```sh
go vet ./...
go test ./...
```

Boundary cases cover remaining exactly at the fallback minimum
(8s, allowed), just under it (refused), exactly at the file-stage
minimum (4s, allowed), budget spent, overrun, clock skew, and the
full-shot 45s budget. Verified against the Python formulas with a
differential harness over an elapsed-time grid for both modes —
every field identical within 1e-9.
