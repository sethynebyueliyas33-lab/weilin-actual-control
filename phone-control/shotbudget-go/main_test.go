package main

import (
	"math"
	"testing"
)

func closeEnough(a, b float64) bool { return math.Abs(a-b) < 1e-9 }

func TestDeadline(t *testing.T) {
	if got := deadline(1000, false); got != 1020 {
		t.Errorf("normal deadline = %v, want 1020", got)
	}
	if got := deadline(1000, true); got != 1045 {
		t.Errorf("full deadline = %v, want 1045", got)
	}
	if got := remaining(1020, 1012.5); got != 7.5 {
		t.Errorf("remaining = %v, want 7.5", got)
	}
}

func TestPlanBoundaries(t *testing.T) {
	cases := []struct {
		name    string
		elapsed float64
		full    bool
		want    plan
	}{
		{
			name: "normal fresh", elapsed: 0, full: false,
			want: plan{budgetS: 20, remainingS: 20, eyesTimeoutS: 12,
				fallbackAllowed: true, execOutTimeoutS: 12,
				fileStageAllowed: true, fileTimeoutS: 10,
				pullAllowed: true, pullTimeoutS: 20},
		},
		{
			// remaining exactly SHOT_FALLBACK_MIN_S: fallback still
			// allowed (>=), eyes slice floors at 1s.
			name: "normal fallback boundary", elapsed: 12, full: false,
			want: plan{budgetS: 20, remainingS: 8, eyesTimeoutS: 1,
				fallbackAllowed: true, execOutTimeoutS: 4.8,
				fileStageAllowed: true, fileTimeoutS: 4,
				pullAllowed: true, pullTimeoutS: 8},
		},
		{
			name: "normal just under fallback min", elapsed: 12.001, full: false,
			want: plan{budgetS: 20, remainingS: 7.999, eyesTimeoutS: 1,
				fallbackAllowed: false, execOutTimeoutS: 4.7994,
				fileStageAllowed: true, fileTimeoutS: 3.9995,
				pullAllowed: true, pullTimeoutS: 7.999},
		},
		{
			// remaining exactly half the fallback min: file stage
			// still allowed.
			name: "normal file-stage boundary", elapsed: 16, full: false,
			want: plan{budgetS: 20, remainingS: 4, eyesTimeoutS: 1,
				fallbackAllowed: false, execOutTimeoutS: 2.4,
				fileStageAllowed: true, fileTimeoutS: 2,
				pullAllowed: true, pullTimeoutS: 4},
		},
		{
			name: "normal budget spent", elapsed: 20, full: false,
			want: plan{budgetS: 20, remainingS: 0, eyesTimeoutS: 1,
				fallbackAllowed: false, execOutTimeoutS: 1,
				fileStageAllowed: false, fileTimeoutS: 1,
				pullAllowed: false, pullTimeoutS: 1},
		},
		{
			name: "normal overrun", elapsed: 25, full: false,
			want: plan{budgetS: 20, remainingS: -5, eyesTimeoutS: 1,
				fallbackAllowed: false, execOutTimeoutS: 1,
				fileStageAllowed: false, fileTimeoutS: 1,
				pullAllowed: false, pullTimeoutS: 1},
		},
		{
			// Clock skew (negative elapsed): remaining is clamped
			// to the budget, so no stage timeout can exceed the
			// hard cap (before the clamp, pull got 30s here).
			name: "normal clock skew", elapsed: -10, full: false,
			want: plan{budgetS: 20, remainingS: 20, eyesTimeoutS: 12,
				fallbackAllowed: true, execOutTimeoutS: 12,
				fileStageAllowed: true, fileTimeoutS: 10,
				pullAllowed: true, pullTimeoutS: 20},
		},
		{
			// Extreme skew must not produce astronomical timeouts.
			name: "full extreme clock skew", elapsed: -1e308, full: true,
			want: plan{budgetS: 45, remainingS: 45, eyesTimeoutS: 12,
				fallbackAllowed: true, execOutTimeoutS: 20,
				fileStageAllowed: true, fileTimeoutS: 22.5,
				pullAllowed: true, pullTimeoutS: 45},
		},
		{
			name: "full fresh", elapsed: 0, full: true,
			want: plan{budgetS: 45, remainingS: 45, eyesTimeoutS: 12,
				fallbackAllowed: true, execOutTimeoutS: 20,
				fileStageAllowed: true, fileTimeoutS: 22.5,
				pullAllowed: true, pullTimeoutS: 45},
		},
		{
			name: "full fallback boundary", elapsed: 37, full: true,
			want: plan{budgetS: 45, remainingS: 8, eyesTimeoutS: 1,
				fallbackAllowed: true, execOutTimeoutS: 4.8,
				fileStageAllowed: true, fileTimeoutS: 4,
				pullAllowed: true, pullTimeoutS: 8},
		},
		{
			name: "full spent", elapsed: 45, full: true,
			want: plan{budgetS: 45, remainingS: 0, eyesTimeoutS: 1,
				fallbackAllowed: false, execOutTimeoutS: 1,
				fileStageAllowed: false, fileTimeoutS: 1,
				pullAllowed: false, pullTimeoutS: 1},
		},
	}
	for _, c := range cases {
		got := makePlan(c.elapsed, c.full)
		if !closeEnough(got.budgetS, c.want.budgetS) ||
			!closeEnough(got.remainingS, c.want.remainingS) ||
			!closeEnough(got.eyesTimeoutS, c.want.eyesTimeoutS) ||
			got.fallbackAllowed != c.want.fallbackAllowed ||
			!closeEnough(got.execOutTimeoutS, c.want.execOutTimeoutS) ||
			got.fileStageAllowed != c.want.fileStageAllowed ||
			!closeEnough(got.fileTimeoutS, c.want.fileTimeoutS) ||
			got.pullAllowed != c.want.pullAllowed ||
			!closeEnough(got.pullTimeoutS, c.want.pullTimeoutS) {
			t.Errorf("%s: got %+v, want %+v", c.name, got, c.want)
		}
	}
}

func TestRunUsageErrors(t *testing.T) {
	for _, args := range [][]string{
		{},
		{"plan"},
		{"plan", "1"},
		{"plan", "1", "0", "extra"},
		{"plan", "abc", "0"},
		{"plan", "NaN", "0"},
		{"plan", "+Inf", "0"},
		{"plan", "1", "2"},
		{"plan", "1", "full"},
		{"deadline", "x", "0"},
		{"bogus", "1", "0"},
	} {
		if code := run(args); code != 2 {
			t.Errorf("run(%v) = %d, want 2", args, code)
		}
	}
	if code := run([]string{"plan", "0", "0"}); code != 0 {
		t.Errorf("valid plan = %d, want 0", code)
	}
	if code := run([]string{"deadline", "1000", "1"}); code != 0 {
		t.Errorf("valid deadline = %d, want 0", code)
	}
}
