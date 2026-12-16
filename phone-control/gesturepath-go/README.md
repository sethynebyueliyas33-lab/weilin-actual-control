# gesturepath-go

Human-gesture path generation from `phone.py` (`_ease` / `_path` /
`_gesture_script`) as a pure Go CLI. No device contact, no I/O beyond
stdin/stdout. `phone.py` stays authoritative until a side-by-side
integration check; this is the equivalent-replacement candidate.

Why Go: the path math is a self-contained pure function with a seeded
PRNG; a single static binary drops the Python runtime dependency for
callers that only need points or the motionevent script.

## Usage

```sh
go build -o gesturepath .

./gesturepath ease 0.5 out
# 0.875000

./gesturepath path 100 2000 100 800 --seed 42
# 14 points, one "x y" per line; defaults --ease out --jitter 3 --points 14

./gesturepath path 0 0 300 400 --ease inout --points 5 --seed 7 \
  | ./gesturepath script 900
# input motionevent DOWN 0 0; sleep 0.163; ... ; input motionevent UP 300 400
```

Exit codes: `0` ok, `2` usage error.

## Equivalence notes

- Easing kinds match Python: `out` = 1-(1-t)^3, `inout` = t*t*(3-2t),
  `in` = t*t, anything else = linear.
- Hand wobble is a sine across the stroke, zero at both ends, applied
  along the perpendicular unit vector; endpoints are forced to the
  truncated start/end coordinates, exactly as Python.
- Rounding is round-half-to-even (`math.RoundToEven`), matching
  Python's `round()`.
- The wobble phase replicates CPython `random.Random(seed).uniform(0, 6.28)`
  bit-for-bit: MT19937 with `init_by_array` seeding (little-endian
  32-bit chunks of `abs(seed)`) and the 53-bit `random()` construction.
  Same seed, same path, across both implementations. Omitting
  `--seed` draws entropy per call, matching `phone.py`'s
  `seed=None`; an explicit `--seed 0` stays deterministic.
- Script sleep spreading matches Python: per-MOVE device cost 50ms is
  subtracted, remaining time is split between moves, sleeps below 4ms
  are dropped.
- Deliberate difference: `--points 1` is a usage error (exit 2);
  Python raises `ZeroDivisionError`. NaN/Inf inputs are also rejected.

## Tests

```sh
go vet ./...
go test ./...
```

Verified against the Python semantics with a differential harness
(6 path cases incl. zero-distance, negative and >32-bit seeds,
fractional coordinates; 4 script cases incl. single point and
no-sleep fast path) — output identical.
