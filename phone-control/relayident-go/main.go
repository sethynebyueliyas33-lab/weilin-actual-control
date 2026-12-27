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

// parseListenerPID parses `ss -ltnp` output and extracts the PID from the
// first line listening on exactly "127.0.0.1:<port>".
//
// Deliberate hardening over the Python reference's substring `in` check:
// this PID gates a kill, so the port must be the whole port number (a
// search for 1555 must not claim the listener on 15557, whose PID would
// then be killed) and the PID must be positive (pid=0 is not a process;
// signalling 0 targets the caller's whole process group).
func parseListenerPID(ssOutput string, port int) (int, bool) {
	targetAddr := fmt.Sprintf("127.0.0.1:%d", port)

	for _, line := range strings.Split(ssOutput, "\n") {
		if !hasExactAddr(line, targetAddr) {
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
		if err != nil || pid <= 0 {
			return 0, false
		}
		return pid, true
	}

	return 0, false
}

// hasExactAddr reports whether line contains addr not followed by another
// digit, so the port in addr is the complete port number.
func hasExactAddr(line, addr string) bool {
	for from := 0; ; {
		i := strings.Index(line[from:], addr)
		if i < 0 {
			return false
		}
		end := from + i + len(addr)
		if end == len(line) || line[end] < '0' || line[end] > '9' {
			return true
		}
		from = end
	}
}

// isOurRelay reports whether cmdline (with NUL bytes normalized to spaces)
// belongs to an ssh relay forwarding the given port. Hardened over the
// Python substring check the same way: argv[0]'s program name must be
// exactly "ssh" (sshd, or ssh as a mere path component, is not our relay)
// and "<port>:" must not be the tail of a longer port number
// (215557: is not a forward of 15557). Only argv[0] counts: this gates a
// kill, and "ssh" as a later argument (python3 relay.py ssh -L
// 15557:...) does not make that process our ssh relay.
func isOurRelay(cmdline string, port int) bool {
	normalized := strings.ReplaceAll(cmdline, "\x00", " ")
	if !hasForwardPort(normalized, port) {
		return false
	}
	fields := strings.Fields(normalized)
	if len(fields) == 0 {
		return false
	}
	argv0 := fields[0]
	return argv0 == "ssh" || strings.HasSuffix(argv0, "/ssh")
}

func hasForwardPort(cmdline string, port int) bool {
	needle := fmt.Sprintf("%d:", port)
	for from := 0; ; {
		i := strings.Index(cmdline[from:], needle)
		if i < 0 {
			return false
		}
		start := from + i
		if start == 0 || cmdline[start-1] < '0' || cmdline[start-1] > '9' {
			return true
		}
		from = start + len(needle)
	}
}
