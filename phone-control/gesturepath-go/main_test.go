package main

import (
	"bytes"
	"math"
	"strings"
	"testing"
)

func TestEase(t *testing.T) {
	cases := []struct {
		t    float64
		kind string
		want float64
	}{
		{0.0, "out", 0.0},
		{0.5, "out", 0.875},
		{1.0, "out", 1.0},
		{0.0, "inout", 0.0},
		{0.5, "inout", 0.5},
		{1.0, "inout", 1.0},
		{0.0, "in", 0.0},
		{0.5, "in", 0.25},
		{1.0, "in", 1.0},
		{0.0, "unknown", 0.0},
		{0.5, "unknown", 0.5},
		{1.0, "unknown", 1.0},
	}
	for _, tc := range cases {
		got := ease(tc.t, tc.kind)
		if math.Abs(got-tc.want) > 1e-12 {
			t.Errorf("ease(%v, %q) = %v, want %v", tc.t, tc.kind, got, tc.want)
		}
	}
}

func TestPyRandom(t *testing.T) {
	want0 := 0.8444218515250481
	got0 := pyRandom(0)
	if math.Abs(got0-want0) > 1e-12 || got0 != want0 {
		t.Errorf("pyRandom(0) = %.17f, want %.17f", got0, want0)
	}

	want42 := 0.6394267984578837
	got42 := pyRandom(42)
	if math.Abs(got42-want42) > 1e-12 || got42 != want42 {
		t.Errorf("pyRandom(42) = %.17f, want %.17f", got42, want42)
	}

	if pyRandom(-42) != got42 {
		t.Errorf("pyRandom(-42) != pyRandom(42)")
	}
}

func TestGesturePath(t *testing.T) {
	pts, err := gesturePath(10.9, 20.7, 100.4, 200.8, "out", 3.0, 14, 42)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if len(pts) != 14 {
		t.Fatalf("got %d points, want 14", len(pts))
	}
	if pts[0] != (Point{10, 20}) {
		t.Errorf("first point = %v, want {10 20}", pts[0])
	}
	if pts[13] != (Point{100, 200}) {
		t.Errorf("last point = %v, want {100 200}", pts[13])
	}

	pts2, err := gesturePath(10.9, 20.7, 100.4, 200.8, "out", 3.0, 14, 42)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	for i := range pts {
		if pts[i] != pts2[i] {
			t.Errorf("determinism mismatch at %d: %v vs %v", i, pts[i], pts2[i])
		}
	}

	zeroPts, err := gesturePath(50, 60, 50, 60, "out", 0, 5, 0)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	for i, p := range zeroPts {
		if p != (Point{50, 60}) {
			t.Errorf("zero-distance point %d = %v, want {50 60}", i, p)
		}
	}

	if _, err := gesturePath(0, 0, 10, 10, "out", 3, 1, 0); err == nil {
		t.Errorf("expected error for points < 2")
	}
}

func TestGestureScript(t *testing.T) {
	pts := []Point{{10, 20}, {50, 60}, {100, 120}}
	s, err := gestureScript(pts, 1000)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if !strings.Contains(s, "input motionevent DOWN 10 20") ||
		!strings.Contains(s, "input motionevent MOVE 50 60") ||
		!strings.Contains(s, "input motionevent UP 100 120") ||
		!strings.Contains(s, "sleep 0.425") {
		t.Errorf("unexpected script output: %q", s)
	}

	fast, err := gestureScript(pts, 10)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if strings.Contains(fast, "sleep") {
		t.Errorf("expected no sleep for fast total, got: %q", fast)
	}

	single, err := gestureScript([]Point{{42, 84}}, 500)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	wantSingle := "input motionevent DOWN 42 84; sleep 0.450; input motionevent UP 42 84"
	if single != wantSingle {
		t.Errorf("single point script = %q, want %q", single, wantSingle)
	}
	if strings.Contains(single, "MOVE") {
		t.Errorf("single point script should not contain MOVE")
	}
}

func TestCLI(t *testing.T) {
	var out, errBuf bytes.Buffer
	code := runWithStderr([]string{"ease", "0.5", "out"}, strings.NewReader(""), &out, &errBuf)
	if code != 0 || strings.TrimSpace(out.String()) != "0.875000" {
		t.Errorf("ease CLI got code=%d out=%q", code, out.String())
	}

	out.Reset()
	code = runWithStderr([]string{"path", "0", "0", "10", "10", "--points", "3", "--jitter", "0"}, strings.NewReader(""), &out, &errBuf)
	if code != 0 {
		t.Fatalf("path CLI failed: %s", errBuf.String())
	}
	lines := strings.Split(strings.TrimSpace(out.String()), "\n")
	if len(lines) != 3 {
		t.Errorf("path CLI returned %d lines, want 3", len(lines))
	}

	scriptIn := out.String()
	out.Reset()
	code = runWithStderr([]string{"script", "1000"}, strings.NewReader(scriptIn), &out, &errBuf)
	if code != 0 || !strings.Contains(out.String(), "MOVE") {
		t.Errorf("script CLI failed: code=%d out=%q", code, out.String())
	}

	badCalls := [][]string{
		{},
		{"unknown"},
		{"ease", "0.5"},
		{"ease", "notanumber", "out"},
		{"path", "0", "0", "10"},
		{"path", "a", "0", "10", "10"},
		{"path", "0", "0", "10", "10", "--points", "1"},
		{"path", "0", "0", "10", "10", "--unknownflag"},
		{"script"},
		{"script", "abc"},
	}
	for _, args := range badCalls {
		out.Reset()
		errBuf.Reset()
		if c := runWithStderr(args, strings.NewReader(""), &out, &errBuf); c != 2 {
			t.Errorf("args %v returned %d, want 2", args, c)
		}
	}

	out.Reset()
	errBuf.Reset()
	if c := runWithStderr([]string{"script", "500"}, strings.NewReader(""), &out, &errBuf); c != 2 {
		t.Errorf("empty stdin script returned %d, want 2", c)
	}
}

func TestResolveSeed(t *testing.T) {
	if got := resolveSeed(true, 0); got != 0 {
		t.Errorf("explicit seed 0 = %d, want 0 (deterministic)", got)
	}
	if got := resolveSeed(true, 42); got != 42 {
		t.Errorf("explicit seed 42 = %d, want 42", got)
	}
	a, b := resolveSeed(false, 0), resolveSeed(false, 0)
	if a == b {
		t.Errorf("omitted seed drew identical entropy twice: %d", a)
	}
}

func TestRunScriptRejectsTooManyPoints(t *testing.T) {
	var stdout, stderr bytes.Buffer
	big := strings.NewReader(strings.Repeat("1 2\n", maxPoints+1))
	if code := runWithStderr([]string{"script", "1000"}, big, &stdout, &stderr); code != 2 {
		t.Fatalf("script oversize: code=%d want 2 (stderr=%q)", code, stderr.String())
	}
	if !strings.Contains(stderr.String(), "too many points") {
		t.Fatalf("script oversize: stderr=%q want too-many-points", stderr.String())
	}
}

func TestGesturePathRejectsTooManyPoints(t *testing.T) {
	if _, err := gesturePath(0, 0, 10, 10, "out", 3, maxPoints+1, 0); err == nil {
		t.Errorf("expected error for points > maxPoints")
	}
	var stdout, stderr bytes.Buffer
	code := runWithStderr([]string{"path", "0", "0", "10", "10", "--points", "100001"}, strings.NewReader(""), &stdout, &stderr)
	if code != 2 {
		t.Fatalf("path oversize: code=%d want 2 (stderr=%q)", code, stderr.String())
	}
	if stdout.Len() != 0 {
		t.Errorf("path oversize wrote %d bytes, want none", stdout.Len())
	}
}

func TestGestureScriptRejectsBadTotalMs(t *testing.T) {
	pts := []Point{{10, 20}, {100, 120}}
	for _, bad := range []float64{-1, maxTotalMs + 1, math.NaN(), math.Inf(1)} {
		if _, err := gestureScript(pts, bad); err == nil {
			t.Errorf("expected error for total_ms=%v", bad)
		}
	}
	if _, err := gestureScript(pts, maxTotalMs); err != nil {
		t.Errorf("total_ms=maxTotalMs should pass: %v", err)
	}
	var stdout, stderr bytes.Buffer
	code := runWithStderr([]string{"script", "-5"}, strings.NewReader("1 2\n3 4\n"), &stdout, &stderr)
	if code != 2 {
		t.Fatalf("script negative total_ms: code=%d want 2 (stderr=%q)", code, stderr.String())
	}
}

func TestGesturePathRejectsOutOfRangeCoordJitter(t *testing.T) {
	for _, c := range [][4]float64{
		{maxCoord + 1, 0, 10, 10},
		{0, -maxCoord - 1, 10, 10},
		{0, 0, 1e308, 10},
		{0, 0, 10, math.NaN()},
	} {
		if _, err := gesturePath(c[0], c[1], c[2], c[3], "out", 3, 14, 0); err == nil {
			t.Errorf("expected error for coords %v", c)
		}
	}
	for _, j := range []float64{-1, maxCoord + 1, 1e308, math.NaN(), math.Inf(1)} {
		if _, err := gesturePath(0, 0, 10, 10, "out", j, 14, 0); err == nil {
			t.Errorf("expected error for jitter %v", j)
		}
	}
	if _, err := gesturePath(-maxCoord, 0, maxCoord, 10, "out", maxCoord, 14, 0); err != nil {
		t.Errorf("boundary coords/jitter should pass: %v", err)
	}
	var stdout, stderr bytes.Buffer
	code := runWithStderr([]string{"path", "0", "0", "10", "10", "--jitter", "-1"}, strings.NewReader(""), &stdout, &stderr)
	if code != 2 {
		t.Fatalf("path negative jitter: code=%d want 2 (stderr=%q)", code, stderr.String())
	}
	if stdout.Len() != 0 {
		t.Errorf("path negative jitter wrote %d bytes, want none", stdout.Len())
	}
}

func TestScriptRejectsOutOfRangeCoords(t *testing.T) {
	// path caps coordinates at maxCoord; script must too, or a caller
	// bypasses the bound by feeding points on stdin instead.
	for _, in := range []string{"100001 0\n0 0\n", "0 -100001\n0 0\n"} {
		var stdout, stderr bytes.Buffer
		if code := runWithStderr([]string{"script", "1000"}, strings.NewReader(in), &stdout, &stderr); code != 2 {
			t.Errorf("script coords %q: code=%d want 2 (stdout=%q)", in, code, stdout.String())
		}
	}
	if _, err := gestureScript([]Point{{maxCoord + 1, 0}}, 1000); err == nil {
		t.Errorf("expected error for point past maxCoord")
	}
	if _, err := gestureScript([]Point{{-maxCoord, maxCoord}}, 1000); err != nil {
		t.Errorf("boundary point should pass: %v", err)
	}
}

func TestEaseCLIRejectsTOutOfRange(t *testing.T) {
	// Easing is only defined on [0,1]; outside it the polynomials
	// extrapolate to nonsense (inout at t=2 gives -4).
	for _, arg := range []string{"-0.5", "1.5", "2"} {
		var stdout, stderr bytes.Buffer
		if code := runWithStderr([]string{"ease", arg, "inout"}, strings.NewReader(""), &stdout, &stderr); code != 2 {
			t.Errorf("ease t=%s: code=%d want 2 (stdout=%q)", arg, code, stdout.String())
		}
	}
}
