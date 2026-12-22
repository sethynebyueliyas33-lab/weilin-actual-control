package main

import (
	"flag"
	"fmt"
	"io"
	"os"
	"strconv"
	"strings"
)

const usageText = `Usage:
  relayident pid --port N
  relayident is-ours --port N
`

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

func run(args []string, stdin io.Reader, stdout, stderr io.Writer) int {
	if len(args) < 1 {
		fmt.Fprint(stderr, usageText)
		return 2
	}

	subcmd := args[0]
	if subcmd != "pid" && subcmd != "is-ours" {
		fmt.Fprint(stderr, usageText)
		return 2
	}

	fs := flag.NewFlagSet(subcmd, flag.ContinueOnError)
	fs.SetOutput(io.Discard)
	port := fs.Int("port", 0, "TCP port (1-65535)")

	if err := fs.Parse(args[1:]); err != nil || fs.NArg() != 0 || *port < 1 || *port > 65535 {
		fmt.Fprint(stderr, usageText)
		return 2
	}

	input, err := readStdin(stdin)
	if err != nil {
		return 1
	}

	switch subcmd {
	case "pid":
		pid, ok := parseListenerPID(string(input), *port)
		if !ok {
			return 1
		}
		fmt.Fprintln(stdout, pid)
		return 0

	case "is-ours":
		if isOurRelay(string(input), *port) {
			fmt.Fprintln(stdout, "yes")
			return 0
		}
		fmt.Fprintln(stdout, "no")
		return 1

	default:
		fmt.Fprint(stderr, usageText)
		return 2
	}
}

// parseListenerPID parses `ss -ltnp` output and extracts the PID from the first
// line containing both "127.0.0.1:<port>" and "pid=".
//
// Note: Substring matching intentionally mirrors the Python reference `in`
// operator without word-boundary checks; for example, searching for port 15557
// ("127.0.0.1:15557") will also match a line containing "127.0.0.1:155570".
func parseListenerPID(ssOutput string, port int) (int, bool) {
	targetAddr := fmt.Sprintf("127.0.0.1:%d", port)

	for _, line := range strings.Split(ssOutput, "\n") {
		if !strings.Contains(line, targetAddr) {
			continue
		}
		idx := strings.Index(line, "pid=")
		if idx == -1 {
			continue
		}

		rest := line[idx+len("pid="):]
		end := 0
		for end < len(rest) && rest[end] >= '0' && rest[end] <= '9' {
			end++
		}
		if end == 0 {
			return 0, false
		}

		pid, err := strconv.Atoi(rest[:end])
		if err != nil {
			return 0, false
		}
		return pid, true
	}

	return 0, false
}

// isOurRelay reports whether cmdline (with NUL bytes normalized to spaces)
// belongs to an ssh relay forwarding the given port.
func isOurRelay(cmdline string, port int) bool {
	normalized := strings.ReplaceAll(cmdline, "\x00", " ")
	portPrefix := fmt.Sprintf("%d:", port)
	return strings.Contains(normalized, "ssh") && strings.Contains(normalized, portPrefix)
}
