// portalloc: Go port of heal.py's alloc_fallback_relay_pair +
// _local_port_listening (phone-control/heal.py, weilin-actual-control).
//
// Sequentially probe fallback relay local port pairs (adb port, eyes port)
// starting at 15560: 15560/15561, 15562/15563, ... If either port of a
// pair has a listener, skip the whole pair; return the first fully free
// pair. After 64 pairs with none free, fail.
//
// This is port *selection*, not reservation: the caller may still race a
// new listener when binding the relay, and must retry the next pair on
// bind failure (ensure_relay already does). It never touches the process
// holding a port, never contacts a device, and never polls tailscale
// status (pure local TCP connect probe, same as the Python original).
//
// Usage: portalloc [start] [pairs]
// Prints "<adb_port> <eyes_port>" and exits 0, or exits 1 if none free.
package main

import (
	"fmt"
	"net"
	"os"
	"strconv"
	"time"
)

const (
	defaultStart = 15560 // FALLBACK_RELAY_BASE
	defaultPairs = 64    // FALLBACK_RELAY_PAIRS (15560-15687)
	probeTimeout = 500 * time.Millisecond
)

// localPortListening reports whether something listens on 127.0.0.1:port.
// Connectable = occupied; connection refused / any error = free.
// Mirrors heal.py _local_port_listening (0.5s timeout).
func localPortListening(port int) bool {
	conn, err := net.DialTimeout("tcp", net.JoinHostPort("127.0.0.1", strconv.Itoa(port)), probeTimeout)
	if err != nil {
		return false
	}
	conn.Close()
	return true
}

// validateRange rejects ranges that would probe or print ports outside
// 1..65535. Without it, "portalloc 65535 1" printed "65535 65536" and
// "portalloc -1 1" printed "-1 0" (dial errors read as free). Overflow
// safe: pairs is bounded before any multiplication.
func validateRange(start, pairs int) error {
	if start < 1 || start > 65534 {
		return fmt.Errorf("start %d out of range 1..65534", start)
	}
	if pairs < 1 || pairs > 32768 {
		return fmt.Errorf("pairs %d out of range 1..32768", pairs)
	}
	if lastEyes := start + 2*(pairs-1) + 1; lastEyes > 65535 {
		return fmt.Errorf("range %d +%d pairs ends at %d > 65535", start, pairs, lastEyes)
	}
	return nil
}

// allocFallbackRelayPair mirrors heal.py alloc_fallback_relay_pair.
// probe is injectable for offline tests; nil means the real local probe.
// Invalid ranges return ok=false without probing anything.
func allocFallbackRelayPair(start, pairs int, probe func(int) bool) (adbPort, eyesPort int, ok bool) {
	if validateRange(start, pairs) != nil {
		return 0, 0, false
	}
	if probe == nil {
		probe = localPortListening
	}
	for i := 0; i < pairs; i++ {
		adb := start + 2*i
		eyes := adb + 1
		if !probe(adb) && !probe(eyes) {
			return adb, eyes, true
		}
	}
	return 0, 0, false
}

// parseArgs parses "[start] [pairs]". Extra arguments are a usage
// error instead of being silently ignored: "portalloc 15560 64 x"
// previously probed as if the trailing argument were not there,
// hiding caller typos (e.g. a swapped flag) behind a plausible pair.
func parseArgs(args []string) (start, pairs int, err error) {
	start, pairs = defaultStart, defaultPairs
	if len(args) > 2 {
		return 0, 0, fmt.Errorf("too many arguments")
	}
	if len(args) > 0 {
		v, convErr := strconv.Atoi(args[0])
		if convErr != nil {
			return 0, 0, convErr
		}
		start = v
	}
	if len(args) > 1 {
		v, convErr := strconv.Atoi(args[1])
		if convErr != nil {
			return 0, 0, convErr
		}
		pairs = v
	}
	if err := validateRange(start, pairs); err != nil {
		return 0, 0, err
	}
	return start, pairs, nil
}

func main() {
	start, pairs, err := parseArgs(os.Args[1:])
	if err != nil {
		fmt.Fprintf(os.Stderr, "usage: portalloc [start] [pairs]: %v\n", err)
		os.Exit(2)
	}
	adb, eyes, ok := allocFallbackRelayPair(start, pairs, nil)
	if !ok {
		fmt.Fprintf(os.Stderr, "no free fallback relay port pair from %d (%d pairs tried)\n", start, pairs)
		os.Exit(1)
	}
	fmt.Printf("%d %d\n", adb, eyes)
}
