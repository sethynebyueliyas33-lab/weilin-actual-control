// shotbudget-go: the pure shot-budget decisions from phone.py
// (cmd_shot and friends) as a standalone Go CLI. No device contact,
// no network, no clock reads: elapsed time is an input, the plan is
// the output. phone.py stays authoritative until a side-by-side
// integration check; this is the equivalent-replacement candidate.
//
// The budget exists because of a real miss (2026-12-13): an eyes
// shot timeout fell through to serial screencap stages with no
// total guard and took 57s, breaking the 45s speed hard cap. One
// deadline now governs the whole command: eyes gets a capped slice,
// the screencap fallback only starts with enough budget left, and
// every fallback stage timeout is cut from what remains.
package main

import (
	"fmt"
	"math"
	"os"
	"strconv"
)

// Mirrors phone.py module constants.
const (
	speedBudgetS     = 45.0 // SPEED_BUDGET_S: hard cap, --full budget
	shotBudgetS      = 20.0 // SHOT_BUDGET_S: normal shot budget
	shotEyesTimeoutS = 12.0 // SHOT_EYES_TIMEOUT_S
	shotFallbackMinS = 8.0  // SHOT_FALLBACK_MIN_S
)

// budget is _shot_deadline's span: full shots get the 45s hard top,
// normal shots the 20s budget.
func budget(full bool) float64 {
	if full {
		return speedBudgetS
	}
	return shotBudgetS
}

// deadline mirrors _shot_deadline(t0, full).
func deadline(t0 float64, full bool) float64 {
	return t0 + budget(full)
}

// remaining mirrors _shot_remaining(deadline, now).
func remaining(deadline, now float64) float64 {
	return deadline - now
}

// eyesTimeout is cmd_shot's eyes slice: at most SHOT_EYES_TIMEOUT_S,
// always leaving SHOT_FALLBACK_MIN_S for the fallback, floored at
// 1s so the attempt still happens on a nearly-spent budget.
//
//	min(SHOT_EYES_TIMEOUT_S, max(1.0, remaining - SHOT_FALLBACK_MIN_S))
func eyesTimeout(rem float64) float64 {
	return math.Min(shotEyesTimeoutS, math.Max(1.0, rem-shotFallbackMinS))
}

// fallbackAllowed is the gate used twice in cmd_shot (after an eyes
// failure, and again after connecting): below SHOT_FALLBACK_MIN_S
// remaining, fail fast instead of entering screencap fallback.
func fallbackAllowed(rem float64) bool {
	return rem >= shotFallbackMinS
}

// execOutTimeout is the screencap exec-out stage slice: at most 60%
// of what remains (keeping a reserve for the file+pull stage),
// capped at 20s, floored at 1s.
//
//	max(1.0, min(20.0, remaining * 0.6))
func execOutTimeout(rem float64) float64 {
	return math.Max(1.0, math.Min(20.0, rem*0.6))
}

// fileStageAllowed gates the screencap-to-file stage: it only starts
// with at least half the fallback minimum left.
//
//	remaining >= SHOT_FALLBACK_MIN_S / 2
func fileStageAllowed(rem float64) bool {
	return rem >= shotFallbackMinS/2
}

// fileStageTimeout is the screencap-to-file slice: half of what
// remains, floored at 1s. max(1.0, remaining * 0.5)
func fileStageTimeout(rem float64) float64 {
	return math.Max(1.0, rem*0.5)
}

// pullAllowed gates the adb pull stage: any positive budget left.
func pullAllowed(rem float64) bool {
	return rem > 0
}

// pullTimeout gives pull everything left, floored at 1s.
// max(1.0, remaining)
func pullTimeout(rem float64) float64 {
	return math.Max(1.0, rem)
}

// plan is every cmd_shot decision evaluated at one remaining value.
// In phone.py each stage re-reads the clock, so a caller wiring this
// in must recompute with the fresh elapsed time at each stage; the
// formulas, not the snapshot, are the equivalence claim.
type plan struct {
	budgetS          float64
	remainingS       float64
	eyesTimeoutS     float64 // normal shots only; full skips eyes
	fallbackAllowed  bool
	execOutTimeoutS  float64
	fileStageAllowed bool
	fileTimeoutS     float64
	pullAllowed      bool
	pullTimeoutS     float64
}

func makePlan(elapsed float64, full bool) plan {
	// Clamp remaining to the budget: negative elapsed (clock skew or
	// bad input) would otherwise inflate it past the hard cap, and
	// pull/file timeouts derived from it would exceed the budget the
	// whole plan exists to enforce (elapsed=-10 gave pull=30s on a
	// 20s budget). Normal elapsed >= 0 is unaffected.
	rem := math.Min(remaining(deadline(0, full), elapsed), budget(full))
	return plan{
		budgetS:          budget(full),
		remainingS:       rem,
		eyesTimeoutS:     eyesTimeout(rem),
		fallbackAllowed:  fallbackAllowed(rem),
		execOutTimeoutS:  execOutTimeout(rem),
		fileStageAllowed: fileStageAllowed(rem),
		fileTimeoutS:     fileStageTimeout(rem),
		pullAllowed:      pullAllowed(rem),
		pullTimeoutS:     pullTimeout(rem),
	}
}

func usage() {
	fmt.Fprintln(os.Stderr, "usage:")
	fmt.Fprintln(os.Stderr, "  shotbudget plan <elapsed_s> <full:0|1>")
	fmt.Fprintln(os.Stderr, "  shotbudget deadline <t0> <full:0|1>")
}

func parseFinite(s string) (float64, error) {
	v, err := strconv.ParseFloat(s, 64)
	if err != nil || math.IsNaN(v) || math.IsInf(v, 0) {
		return 0, fmt.Errorf("not a finite number: %q", s)
	}
	return v, nil
}

func parseFull(s string) (bool, error) {
	switch s {
	case "0":
		return false, nil
	case "1":
		return true, nil
	}
	return false, fmt.Errorf("full must be 0 or 1: %q", s)
}

func num(v float64) string {
	return strconv.FormatFloat(v, 'f', -1, 64)
}

func yesNo(b bool) string {
	if b {
		return "yes"
	}
	return "no"
}

func run(args []string) int {
	if len(args) != 3 {
		usage()
		return 2
	}
	switch args[0] {
	case "plan":
		elapsed, err := parseFinite(args[1])
		if err != nil {
			fmt.Fprintln(os.Stderr, err)
			return 2
		}
		full, err := parseFull(args[2])
		if err != nil {
			fmt.Fprintln(os.Stderr, err)
			return 2
		}
		p := makePlan(elapsed, full)
		eyes := num(p.eyesTimeoutS)
		if full {
			eyes = "-" // --full never tries the eyes shot
		}
		fmt.Printf("budget_s=%s\n", num(p.budgetS))
		fmt.Printf("remaining_s=%s\n", num(p.remainingS))
		fmt.Printf("eyes_timeout_s=%s\n", eyes)
		fmt.Printf("fallback_allowed=%s\n", yesNo(p.fallbackAllowed))
		fmt.Printf("execout_timeout_s=%s\n", num(p.execOutTimeoutS))
		fmt.Printf("file_stage_allowed=%s\n", yesNo(p.fileStageAllowed))
		fmt.Printf("file_timeout_s=%s\n", num(p.fileTimeoutS))
		fmt.Printf("pull_allowed=%s\n", yesNo(p.pullAllowed))
		fmt.Printf("pull_timeout_s=%s\n", num(p.pullTimeoutS))
		return 0
	case "deadline":
		t0, err := parseFinite(args[1])
		if err != nil {
			fmt.Fprintln(os.Stderr, err)
			return 2
		}
		full, err := parseFull(args[2])
		if err != nil {
			fmt.Fprintln(os.Stderr, err)
			return 2
		}
		fmt.Printf("deadline=%s\n", num(deadline(t0, full)))
		return 0
	}
	usage()
	return 2
}

func main() {
	os.Exit(run(os.Args[1:]))
}
