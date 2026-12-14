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

// allocFallbackRelayPair mirrors heal.py alloc_fallback_relay_pair.
// probe is injectable for offline tests; nil means the real local probe.
func allocFallbackRelayPair(start, pairs int, probe func(int) bool) (adbPort, eyesPort int, ok bool) {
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

func main() {
	start, pairs := defaultStart, defaultPairs
	if len(os.Args) > 1 {
		v, err := strconv.Atoi(os.Args[1])
		if err != nil {
			fmt.Fprintln(os.Stderr, "usage: portalloc [start] [pairs]")
			os.Exit(2)
		}
		start = v
	}
	if len(os.Args) > 2 {
		v, err := strconv.Atoi(os.Args[2])
		if err != nil {
			fmt.Fprintln(os.Stderr, "usage: portalloc [start] [pairs]")
			os.Exit(2)
		}
		pairs = v
	}
	adb, eyes, ok := allocFallbackRelayPair(start, pairs, nil)
	if !ok {
		fmt.Fprintf(os.Stderr, "no free fallback relay port pair from %d (%d pairs tried)\n", start, pairs)
		os.Exit(1)
	}
	fmt.Printf("%d %d\n", adb, eyes)
}
