package main

import (
	"fmt"
	"io"
	"math"
	"os"
	"strconv"
	"strings"
)

const (
	scanCooldownSec  int64 = 1800
	alertIntervalSec int64 = 6 * 3600
)

func pathClass(tunnelOK bool, eyesOK *bool) (pathOK bool, eyesReachable *bool) {
	if tunnelOK {
		return true, nil
	}
	if eyesOK == nil {
		return false, nil
	}
	return *eyesOK, eyesOK
}

func sydneyClass(out string) string {
	if strings.Contains(out, "open") {
		return "service-up"
	}
	if strings.Contains(out, "refused") {
		return "ports-closed"
	}
	return "offline"
}

// elapsed returns now-last saturated to int64 range. Timestamps come
// from state files; a corrupt or unit-confused value near the int64
// extremes would wrap the plain subtraction and flip both verdicts
// (scan allowed / alert due for a last timestamp far in the future,
// scan throttled / alert suppressed for one far in the past).
// Saturation keeps the sign, so future last still throttles and
// suppresses, and ancient last still allows and is due.
func elapsed(now, last int64) int64 {
	d := now - last
	if now >= last && d < 0 {
		return math.MaxInt64
	}
	if now < last && d > 0 {
		return math.MinInt64
	}
	return d
}

func scanThrottled(eyesReachable bool, lastScanTS, now int64) bool {
	return !eyesReachable && elapsed(now, lastScanTS) < scanCooldownSec
}

func alertDue(lastAlertTS, now int64) bool {
	return elapsed(now, lastAlertTS) >= alertIntervalSec
}

func adbOK(rc int, out string) bool {
	return rc == 0 && !strings.Contains(out, "DOWN")
}

func parseBit(s string) (bool, bool) {
	switch s {
	case "0":
		return false, true
	case "1":
		return true, true
	default:
		return false, false
	}
}

func formatBit(b bool) string {
	if b {
		return "1"
	}
	return "0"
}

func formatTriBit(b *bool) string {
	if b == nil {
		return "-"
	}
	return formatBit(*b)
}

func printUsage(w io.Writer) {
	fmt.Fprintln(w, `Usage:
  healdecide path <tunnel:0|1> <eyes:0|1|->
  healdecide sydney
  healdecide scan-throttled <eyes:0|1> <last_scan_ts> <now>
  healdecide alert-due <last_alert_ts> <now>
  healdecide adb-ok <rc>`)
}

func run(args []string, stdin io.Reader, stdout, stderr io.Writer) int {
	if len(args) < 1 {
		printUsage(stderr)
		return 2
	}

	switch args[0] {
	case "path":
		if len(args) != 3 {
			printUsage(stderr)
			return 2
		}
		tunnelOK, ok := parseBit(args[1])
		if !ok {
			printUsage(stderr)
			return 2
		}
		var eyesOK *bool
		if args[2] == "-" {
			if !tunnelOK {
				printUsage(stderr)
				return 2
			}
		} else {
			v, ok := parseBit(args[2])
			if !ok {
				printUsage(stderr)
				return 2
			}
			eyesOK = &v
		}

		pOK, eyesReach := pathClass(tunnelOK, eyesOK)
		fmt.Fprintf(stdout, "path_ok=%s eyes=%s\n", formatBit(pOK), formatTriBit(eyesReach))
		if pOK {
			return 0
		}
		return 1

	case "sydney":
		if len(args) != 1 {
			printUsage(stderr)
			return 2
		}
		b, err := readStdin(stdin)
		if err != nil {
			fmt.Fprintf(stderr, "read stdin: %v\n", err)
			return 2
		}
		fmt.Fprintln(stdout, sydneyClass(string(b)))
		return 0

	case "scan-throttled":
		if len(args) != 4 {
			printUsage(stderr)
			return 2
		}
		eyesReach, ok := parseBit(args[1])
		if !ok {
			printUsage(stderr)
			return 2
		}
		lastScanTS, err1 := strconv.ParseInt(args[2], 10, 64)
		now, err2 := strconv.ParseInt(args[3], 10, 64)
		if err1 != nil || err2 != nil {
			printUsage(stderr)
			return 2
		}
		if scanThrottled(eyesReach, lastScanTS, now) {
			fmt.Fprintln(stdout, "throttled")
			return 0
		}
		fmt.Fprintln(stdout, "allowed")
		return 1

	case "alert-due":
		if len(args) != 3 {
			printUsage(stderr)
			return 2
		}
		lastAlertTS, err1 := strconv.ParseInt(args[1], 10, 64)
		now, err2 := strconv.ParseInt(args[2], 10, 64)
		if err1 != nil || err2 != nil {
			printUsage(stderr)
			return 2
		}
		if alertDue(lastAlertTS, now) {
			fmt.Fprintln(stdout, "due")
			return 0
		}
		fmt.Fprintln(stdout, "suppressed")
		return 1

	case "adb-ok":
		if len(args) != 2 {
			printUsage(stderr)
			return 2
		}
		rc, err := strconv.Atoi(args[1])
		if err != nil {
			printUsage(stderr)
			return 2
		}
		b, err := readStdin(stdin)
		if err != nil {
			fmt.Fprintf(stderr, "read stdin: %v\n", err)
			return 2
		}
		if adbOK(rc, string(b)) {
			fmt.Fprintln(stdout, "ok")
			return 0
		}
		fmt.Fprintln(stdout, "down")
		return 1

	default:
		printUsage(stderr)
		return 2
	}
}

// maxInputBytes caps stdin, same 16 MiB limit as nodecompact-go/uianodes-go:
// these inputs are short command outputs, anything bigger is a runaway
// producer and must not be buffered whole.
const maxInputBytes = 16 << 20

func readStdin(stdin io.Reader) ([]byte, error) {
	b, err := io.ReadAll(io.LimitReader(stdin, maxInputBytes+1))
	if err != nil {
		return nil, err
	}
	if len(b) > maxInputBytes {
		return nil, fmt.Errorf("input too large (limit %d bytes)", maxInputBytes)
	}
	return b, nil
}

func main() {
	os.Exit(run(os.Args[1:], os.Stdin, os.Stdout, os.Stderr))
}
