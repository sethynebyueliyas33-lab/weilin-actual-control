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

func TestValidateRange(t *testing.T) {
	cases := []struct {
		start, pairs int
		ok           bool
	}{
		{15560, 64, true},
		{1, 1, true},
		{65534, 1, true},  // last pair 65534/65535
		{65535, 1, false}, // would print 65535 65536
		{0, 1, false},
		{-1, 1, false}, // would print -1 0
		{15560, 0, false},
		{15560, -3, false},
		{65530, 4, false}, // ends 65537
		{65528, 4, true},  // ends 65535
		{2, 32768, false}, // ends past 65535
		{1, 32768, false}, // 1+2*32767+1 = 65536
		{1, 32767, true},
		{15560, 1 << 40, false}, // overflow guard
	}
	for _, c := range cases {
		err := validateRange(c.start, c.pairs)
		if (err == nil) != c.ok {
			t.Errorf("validateRange(%d,%d) err=%v, want ok=%v", c.start, c.pairs, err, c.ok)
		}
	}
}

func TestAllocInvalidRangeProbesNothing(t *testing.T) {
	probed := false
	probe := func(int) bool { probed = true; return false }
	if _, _, ok := allocFallbackRelayPair(65535, 1, probe); ok {
		t.Fatal("want ok=false for invalid range")
	}
	if probed {
		t.Fatal("invalid range must not probe any port")
	}
}

func TestParseArgs(t *testing.T) {
	ok := []struct {
		args        []string
		start, pair int
	}{
		{nil, 15560, 64},
		{[]string{"15660"}, 15660, 64},
		{[]string{"15660", "4"}, 15660, 4},
	}
	for _, c := range ok {
		start, pairs, err := parseArgs(c.args)
		if err != nil || start != c.start || pairs != c.pair {
			t.Errorf("parseArgs(%v) = %d %d %v, want %d %d nil", c.args, start, pairs, err, c.start, c.pair)
		}
	}
	bad := [][]string{
		{"15560", "64", "extra"}, // was silently ignored
		{"15560", "64", "1", "2"},
		{"abc"},
		{"15560", "x"},
		{"65535", "1"},
		{"-1"},
	}
	for _, args := range bad {
		if _, _, err := parseArgs(args); err == nil {
			t.Errorf("parseArgs(%v) err=nil, want usage error", args)
		}
	}
}
