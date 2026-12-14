package main

import (
	"net"
	"strconv"
	"testing"
)

func occupiedSet(ports ...int) func(int) bool {
	set := map[int]bool{}
	for _, p := range ports {
		set[p] = true
	}
	return func(p int) bool { return set[p] }
}

func TestFirstPairFree(t *testing.T) {
	adb, eyes, ok := allocFallbackRelayPair(15560, 64, occupiedSet())
	if !ok || adb != 15560 || eyes != 15561 {
		t.Fatalf("got %d %d %v, want 15560 15561 true", adb, eyes, ok)
	}
}

func TestSkipOccupiedAdbPort(t *testing.T) {
	adb, eyes, ok := allocFallbackRelayPair(15560, 64, occupiedSet(15560))
	if !ok || adb != 15562 || eyes != 15563 {
		t.Fatalf("got %d %d %v, want 15562 15563 true", adb, eyes, ok)
	}
}

func TestSkipOccupiedEyesPort(t *testing.T) {
	// Stale mux forwards held 15557/15559/15560/15561 in the 2026-12-13
	// incident; an occupied eyes port must skip the whole pair too.
	adb, eyes, ok := allocFallbackRelayPair(15560, 64, occupiedSet(15561, 15562))
	if !ok || adb != 15564 || eyes != 15565 {
		t.Fatalf("got %d %d %v, want 15564 15565 true", adb, eyes, ok)
	}
}

func TestExhausted(t *testing.T) {
	_, _, ok := allocFallbackRelayPair(15560, 2, occupiedSet(15560, 15563))
	if ok {
		t.Fatal("want ok=false when every pair has an occupied port")
	}
}

func TestCustomStart(t *testing.T) {
	// ensure_relay retries from local_port+2 after a bind race.
	adb, eyes, ok := allocFallbackRelayPair(15660, 64, occupiedSet(15660, 15661))
	if !ok || adb != 15662 || eyes != 15663 {
		t.Fatalf("got %d %d %v, want 15662 15663 true", adb, eyes, ok)
	}
}

func TestRealProbeAgainstListener(t *testing.T) {
	ln, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	defer ln.Close()
	port := ln.Addr().(*net.TCPAddr).Port
	if !localPortListening(port) {
		t.Fatalf("port %d has a listener, probe said free", port)
	}
	// A just-closed port should read free (refused).
	ln2, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	free := ln2.Addr().(*net.TCPAddr).Port
	ln2.Close()
	if localPortListening(free) {
		t.Fatalf("port %s closed, probe said occupied", strconv.Itoa(free))
	}
}
