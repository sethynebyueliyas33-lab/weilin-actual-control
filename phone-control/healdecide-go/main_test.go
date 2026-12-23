package main

import (
	"bytes"
	"errors"
	"io"
	"math"
	"strings"
	"testing"
)

func boolPtr(v bool) *bool { return &v }

func triEqual(a, b *bool) bool {
	if a == nil || b == nil {
		return a == nil && b == nil
	}
	return *a == *b
}

func TestPathClass(t *testing.T) {
	tests := []struct {
		name     string
		tunnelOK bool
		eyesOK   *bool
		wantPath bool
		wantEyes *bool
	}{
		{"tunnel_up_eyes_nil", true, nil, true, nil},
		{"tunnel_up_eyes_true_ignored", true, boolPtr(true), true, nil},
		{"tunnel_up_eyes_false_ignored", true, boolPtr(false), true, nil},
		{"tunnel_down_eyes_true", false, boolPtr(true), true, boolPtr(true)},
		{"tunnel_down_eyes_false", false, boolPtr(false), false, boolPtr(false)},
		{"tunnel_down_eyes_nil_safe", false, nil, false, nil},
	}

	for _, tc := range tests {
		t.Run(tc.name, func(t *testing.T) {
			gotPath, gotEyes := pathClass(tc.tunnelOK, tc.eyesOK)
			if gotPath != tc.wantPath || !triEqual(gotEyes, tc.wantEyes) {
				t.Fatalf("pathClass(%v, %v) = (%v, %v), want (%v, %v)",
					tc.tunnelOK, formatTriBit(tc.eyesOK),
					gotPath, formatTriBit(gotEyes),
					tc.wantPath, formatTriBit(tc.wantEyes))
			}
		})
	}
}

func TestSydneyClass(t *testing.T) {
	tests := []struct {
		name string
		out  string
		want string
	}{
		{"open_only", "22/tcp open ssh\n", "service-up"},
		{"open_wins_over_refused", "port 80 refused\nport 22 open\n", "service-up"},
		{"open_substring_in_word", "connection reopened by peer", "service-up"},
		{"refused_only", "connect: connection refused", "ports-closed"},
		{"timeout_offline", "i/o timeout after 5000ms", "offline"},
		{"empty_offline", "", "offline"},
	}

	for _, tc := range tests {
		t.Run(tc.name, func(t *testing.T) {
			if got := sydneyClass(tc.out); got != tc.want {
				t.Fatalf("sydneyClass(%q) = %q, want %q", tc.out, got, tc.want)
			}
		})
	}
}

func TestScanThrottled(t *testing.T) {
	tests := []struct {
		name          string
		eyesReachable bool
		lastScanTS    int64
		now           int64
		want          bool
	}{
		{"boundary_1799_throttled", false, 1000, 2799, true},
		{"boundary_1800_allowed", false, 1000, 2800, false},
		{"never_scanned_zero", false, 0, 1700000000, false},
		{"future_clock_skew_throttled", false, 5000, 4900, true},
		{"eyes_reachable_recent_never_throttled", true, 1000, 1005, false},
		{"eyes_reachable_future_never_throttled", true, 5000, 4000, false},
		{"last_far_future_no_wrap_throttled", false, math.MaxInt64, math.MinInt64, true},
		{"last_far_past_no_wrap_allowed", false, math.MinInt64, math.MaxInt64, false},
	}

	for _, tc := range tests {
		t.Run(tc.name, func(t *testing.T) {
			if got := scanThrottled(tc.eyesReachable, tc.lastScanTS, tc.now); got != tc.want {
				t.Fatalf("scanThrottled(%v, %d, %d) = %v, want %v",
					tc.eyesReachable, tc.lastScanTS, tc.now, got, tc.want)
			}
		})
	}
}

func TestAlertDue(t *testing.T) {
	tests := []struct {
		name        string
		lastAlertTS int64
		now         int64
		want        bool
	}{
		{"boundary_21599_suppressed", 10000, 31599, false},
		{"boundary_21600_due", 10000, 31600, true},
		{"never_alerted_zero_due", 0, 1700000000, true},
		{"future_last_alert_not_due", 50000, 40000, false},
		{"last_far_future_no_wrap_not_due", math.MaxInt64, math.MinInt64, false},
		{"last_far_past_no_wrap_due", math.MinInt64, math.MaxInt64, true},
	}

	for _, tc := range tests {
		t.Run(tc.name, func(t *testing.T) {
			if got := alertDue(tc.lastAlertTS, tc.now); got != tc.want {
				t.Fatalf("alertDue(%d, %d) = %v, want %v",
					tc.lastAlertTS, tc.now, got, tc.want)
			}
		})
	}
}

func TestAdbOK(t *testing.T) {
	tests := []struct {
		name string
		rc   int
		out  string
		want bool
	}{
		{"rc0_clean", 0, "device connected\nUP\n", true},
		{"rc0_lowercase_down_ok", 0, "link down transient, recovered\n", true},
		{"rc0_uppercase_DOWN_fails", 0, "tunnel status: DOWN\n", false},
		{"rc0_DOWN_substring_fails", 0, "SHUTDOWN_PENDING", false},
		{"rc_nonzero_clean_fails", 1, "UP\n", false},
		{"rc_negative_fails", -1, "", false},
	}

	for _, tc := range tests {
		t.Run(tc.name, func(t *testing.T) {
			if got := adbOK(tc.rc, tc.out); got != tc.want {
				t.Fatalf("adbOK(%d, %q) = %v, want %v", tc.rc, tc.out, got, tc.want)
			}
		})
	}
}

type errReader struct{}

func (errReader) Read([]byte) (int, error) { return 0, errors.New("boom") }

func runCLI(args []string, stdin string, stdout *bytes.Buffer) int {
	var stderr bytes.Buffer
	return run(args, strings.NewReader(stdin), stdout, &stderr)
}

func TestCLI(t *testing.T) {
	tests := []struct {
		name     string
		args     []string
		stdin    string
		wantCode int
		wantOut  string
	}{
		{"path_tunnel_1_eyes_dash", []string{"path", "1", "-"}, "", 0, "path_ok=1 eyes=-\n"},
		{"path_tunnel_1_eyes_0", []string{"path", "1", "0"}, "", 0, "path_ok=1 eyes=-\n"},
		{"path_tunnel_0_eyes_1", []string{"path", "0", "1"}, "", 0, "path_ok=1 eyes=1\n"},
		{"path_tunnel_0_eyes_0", []string{"path", "0", "0"}, "", 1, "path_ok=0 eyes=0\n"},
		{"path_tunnel_0_eyes_dash_invalid", []string{"path", "0", "-"}, "", 2, ""},
		{"path_bad_bit", []string{"path", "2", "1"}, "", 2, ""},
		{"path_bad_eyes", []string{"path", "1", "x"}, "", 2, ""},
		{"path_bad_arity", []string{"path", "1"}, "", 2, ""},

		{"sydney_service_up", []string{"sydney"}, "refused then open", 0, "service-up\n"},
		{"sydney_ports_closed", []string{"sydney"}, "connection refused", 0, "ports-closed\n"},
		{"sydney_offline", []string{"sydney"}, "timed out", 0, "offline\n"},
		{"sydney_extra_arg", []string{"sydney", "extra"}, "", 2, ""},

		{"scan_throttled_yes", []string{"scan-throttled", "0", "1000", "2799"}, "", 0, "throttled\n"},
		{"scan_throttled_no_time", []string{"scan-throttled", "0", "1000", "2800"}, "", 1, "allowed\n"},
		{"scan_throttled_no_eyes", []string{"scan-throttled", "1", "1000", "1001"}, "", 1, "allowed\n"},
		{"scan_throttled_bad_int", []string{"scan-throttled", "0", "abc", "1000"}, "", 2, ""},
		{"scan_throttled_bad_eyes", []string{"scan-throttled", "-", "1000", "2000"}, "", 2, ""},

		{"alert_due_yes", []string{"alert-due", "1000", "22600"}, "", 0, "due\n"},
		{"alert_due_no", []string{"alert-due", "1000", "22599"}, "", 1, "suppressed\n"},
		{"alert_due_bad_arg", []string{"alert-due", "1000"}, "", 2, ""},
		{"alert_due_bad_int", []string{"alert-due", "1000", "nope"}, "", 2, ""},

		{"adb_ok_yes", []string{"adb-ok", "0"}, "all systems nominal\n", 0, "ok\n"},
		{"adb_ok_down_text", []string{"adb-ok", "0"}, "interface DOWN\n", 1, "down\n"},
		{"adb_ok_nonzero_rc", []string{"adb-ok", "255"}, "ok\n", 1, "down\n"},
		{"adb_ok_bad_rc", []string{"adb-ok", "nan"}, "", 2, ""},

		{"no_args", []string{}, "", 2, ""},
		{"unknown_cmd", []string{"bogus"}, "", 2, ""},
	}

	for _, tc := range tests {
		t.Run(tc.name, func(t *testing.T) {
			var out bytes.Buffer
			code := runCLI(tc.args, tc.stdin, &out)
			if code != tc.wantCode {
				t.Fatalf("exit code = %d, want %d (out=%q)", code, tc.wantCode, out.String())
			}
			if out.String() != tc.wantOut {
				t.Fatalf("stdout = %q, want %q", out.String(), tc.wantOut)
			}
		})
	}
}

func TestCLIReadErrors(t *testing.T) {
	for _, args := range [][]string{{"sydney"}, {"adb-ok", "0"}} {
		var out, errBuf bytes.Buffer
		code := run(args, io.Reader(errReader{}), &out, &errBuf)
		if code == 0 {
			t.Fatalf("expected non-zero exit code on stdin read error for %v", args)
		}
	}
}

func TestRunRejectsOversizeStdin(t *testing.T) {
	var stdout, stderr bytes.Buffer
	big := strings.NewReader(strings.Repeat("x", maxInputBytes+1))
	if code := run([]string{"sydney"}, big, &stdout, &stderr); code != 2 {
		t.Fatalf("sydney oversize: code=%d want 2 (stderr=%q)", code, stderr.String())
	}
	if !strings.Contains(stderr.String(), "input too large") {
		t.Fatalf("sydney oversize: stderr=%q want input-too-large", stderr.String())
	}
}
