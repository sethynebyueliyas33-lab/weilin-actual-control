package main

import (
	"fmt"
	"io"
	"os"
	"regexp"
	"strconv"
	"strings"
)

var elemRe = regexp.MustCompile(`\((\d+) elements`)

func snapshotOK(rc int, first string) bool {
	if rc != 0 {
		return false
	}
	if !strings.HasPrefix(first, "screen:") {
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
