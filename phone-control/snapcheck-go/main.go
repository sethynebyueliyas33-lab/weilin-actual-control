package main

import (
	"fmt"
	"io"
	"os"
	"regexp"
	"strconv"
	"strings"
)

// The producer (phone.py _print_snapshot) prints
// "screen: <package>/<activity> (N elements, <age>s old)". Require the
// separator after "elements" so "(42 elementsXYZ" cannot pass, and
// reject a missing package: snap.get('package') prints as the literal
// "None" (or empty) on a wedged snapshot, which must read as down even
// when a stale node count is >0 -- the 2026-12-13 miss this gate exists
// for. heal.py's inline check does not reject None yet; this is a
// deliberate hardening divergence, same shape as earlier components.
var elemRe = regexp.MustCompile(`\((\d+) elements[,)]`)

func snapshotOK(rc int, first string) bool {
	if rc != 0 {
		return false
	}
	if !strings.HasPrefix(first, "screen:") {
		return false
	}
	// Normalize whitespace after the colon before the missing-package
	// check: "screen:None/...", "screen:  None/..." and a tab variant
	// are the same wedged snapshot and must not dodge the gate by
	// spacing alone. A bare "None" with no activity is missing too.
	rest := strings.TrimLeft(first[len("screen:"):], " \t")
	if rest == "None" || strings.HasPrefix(rest, "None/") ||
		strings.HasPrefix(rest, "None ") || strings.HasPrefix(rest, "None(") ||
		strings.HasPrefix(rest, "/") {
		return false
	}
	m := elemRe.FindStringSubmatch(first)
	if m == nil {
		return false
	}
	return strings.TrimLeft(m[1], "0") != ""
}

func run(args []string, stdin io.Reader, stdout, stderr io.Writer) int {
	if len(args) != 1 {
		fmt.Fprintln(stderr, "usage: snapcheck <rc>")
		return 2
	}
	rc, err := strconv.Atoi(args[0])
	if err != nil {
		fmt.Fprintln(stderr, "usage: snapcheck <rc>")
		return 2
	}

	data, err := readStdin(stdin)
	if err != nil {
		fmt.Fprintln(stdout, "down")
		return 1
	}

	first, _, _ := strings.Cut(string(data), "\n")
	first = strings.TrimSuffix(first, "\r")

	if snapshotOK(rc, first) {
		fmt.Fprintln(stdout, "ok")
		return 0
	}
	fmt.Fprintln(stdout, "down")
	return 1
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
