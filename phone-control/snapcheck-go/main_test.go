package main

import (
	"bytes"
	"strings"
	"testing"
)

func TestSnapshotOK(t *testing.T) {
	tests := []struct {
		name  string
		rc    int
		first string
		want  bool
	}{
		{
			name:  "ok normal",
			rc:    0,
			first: "screen: main (42 elements)",
			want:  true,
		},
		{
			name:  "rc!=0 down",
			rc:    1,
			first: "screen: main (42 elements)",
			want:  false,
		},
		{
			name:  "missing screen: prefix",
			rc:    0,
			first: "window: main (42 elements)",
			want:  false,
		},
		{
			name:  "0 elements down",
			rc:    0,
			first: "screen: main (0 elements)",
			want:  false,
		},
		{
			name:  "00 elements down",
			rc:    0,
			first: "screen: main (00 elements)",
			want:  false,
		},
		{
			name:  "no elements pattern",
			rc:    0,
			first: "screen: main without pattern",
			want:  false,
		},
		{
			name:  "huge count ok",
			rc:    0,
			first: "screen: main (999999999999999999999999999999999999999 elements)",
			want:  true,
		},
		{
			name:  "huge count all zeros down",
			rc:    0,
			first: "screen: main (000000000000000000000000000000000000000 elements)",
			want:  false,
		},
		{
			name:  "leading zeros with nonzero ok (007)",
			rc:    0,
			first: "screen: main (007 elements)",
			want:  true,
		},
		{
			name:  "empty first line down",
			rc:    0,
			first: "",
			want:  false,
		},
		{
			name:  "first match is 0 even if second match >0",
			rc:    0,
			first: "screen: (0 elements) (5 elements)",
			want:  false,
		},
	}

	for _, tc := range tests {
		t.Run(tc.name, func(t *testing.T) {
			got := snapshotOK(tc.rc, tc.first)
			if got != tc.want {
				t.Fatalf("snapshotOK(%d, %q) = %v, want %v", tc.rc, tc.first, got, tc.want)
			}
		})
	}
}

func TestRun(t *testing.T) {
	tests := []struct {
		name       string
		args       []string
		stdin      string
		wantCode   int
		wantStdout string
		wantStderr bool
	}{
		{
			name:       "CLI exit 0 ok normal",
			args:       []string{"0"},
			stdin:      "screen: dashboard (12 elements)\nextra line\n",
			wantCode:   0,
			wantStdout: "ok\n",
			wantStderr: false,
		},
		{
			name:       "CLI exit 0 CRLF line ending",
			args:       []string{"0"},
			stdin:      "screen: dashboard (3 elements)\r\nsecond\r\n",
			wantCode:   0,
			wantStdout: "ok\n",
			wantStderr: false,
		},
		{
			name:       "CLI exit 1 rc!=0",
			args:       []string{"5"},
			stdin:      "screen: dashboard (12 elements)\n",
			wantCode:   1,
			wantStdout: "down\n",
			wantStderr: false,
		},
		{
			name:       "CLI exit 1 second line ignored (pattern only on line 2)",
			args:       []string{"0"},
			stdin:      "screen: header only\nscreen: body (10 elements)\n",
			wantCode:   1,
			wantStdout: "down\n",
			wantStderr: false,
		},
		{
			name:       "CLI exit 1 empty stdin",
			args:       []string{"0"},
			stdin:      "",
			wantCode:   1,
			wantStdout: "down\n",
			wantStderr: false,
		},
		{
			name:       "CLI exit 1 0 elements",
			args:       []string{"0"},
			stdin:      "screen: empty (0 elements)",
			wantCode:   1,
			wantStdout: "down\n",
			wantStderr: false,
		},
		{
			name:       "CLI exit 0 huge count",
			args:       []string{"0"},
			stdin:      "screen: big (1000000000000000000000000000000 elements)",
			wantCode:   0,
			wantStdout: "ok\n",
			wantStderr: false,
		},
		{
			name:       "CLI exit 2 no args",
			args:       []string{},
			stdin:      "screen: main (1 elements)",
			wantCode:   2,
			wantStdout: "",
			wantStderr: true,
		},
		{
			name:       "CLI exit 2 too many args",
			args:       []string{"0", "1"},
			stdin:      "screen: main (1 elements)",
			wantCode:   2,
			wantStdout: "",
			wantStderr: true,
		},
		{
			name:       "CLI exit 2 non-integer rc",
			args:       []string{"abc"},
			stdin:      "screen: main (1 elements)",
			wantCode:   2,
			wantStdout: "",
			wantStderr: true,
		},
	}

	for _, tc := range tests {
		t.Run(tc.name, func(t *testing.T) {
			var stdout, stderr bytes.Buffer
			code := run(tc.args, strings.NewReader(tc.stdin), &stdout, &stderr)
			if code != tc.wantCode {
				t.Fatalf("code = %d, want %d (stderr=%q)", code, tc.wantCode, stderr.String())
			}
			if stdout.String() != tc.wantStdout {
				t.Fatalf("stdout = %q, want %q", stdout.String(), tc.wantStdout)
			}
			if tc.wantStderr && stderr.Len() == 0 {
				t.Fatalf("expected usage on stderr, got empty")
			}
			if !tc.wantStderr && stderr.Len() != 0 {
				t.Fatalf("unexpected stderr: %q", stderr.String())
			}
		})
	}
}

func TestRunRejectsOversizeStdin(t *testing.T) {
	var stdout, stderr bytes.Buffer
	big := strings.NewReader("screen: (3 elements)\n" + strings.Repeat("x", maxInputBytes))
	if code := run([]string{"0"}, big, &stdout, &stderr); code != 1 {
		t.Fatalf("oversize: code=%d want 1", code)
	}
	if got := strings.TrimSpace(stdout.String()); got != "down" {
		t.Fatalf("oversize: stdout=%q want down", got)
	}
}

func TestSnapshotOKRejectsMissingPackage(t *testing.T) {
	for _, first := range []string{
		"screen: None/None (42 elements, 1.0s old)",
		"screen: None/.MainActivity (42 elements, 1.0s old)",
		"screen: /.MainActivity (42 elements, 1.0s old)",
		"screen: com.example/.MainActivity (42 elementsXYZ, 1.0s old)",
		// Whitespace variants must not dodge the missing-package
		// gate: no space, extra spaces and a tab after the colon
		// all read as the same wedged None package.
		"screen:None/.MainActivity (42 elements, 1.0s old)",
		"screen:  None/.MainActivity (42 elements, 1.0s old)",
		"screen:\tNone/.MainActivity (42 elements, 1.0s old)",
		"screen:   /.MainActivity (42 elements, 1.0s old)",
		"screen: None (42 elements, 1.0s old)",
	} {
		if snapshotOK(0, first) {
			t.Errorf("snapshotOK(0, %q) = true, want false", first)
		}
	}
	if !snapshotOK(0, "screen: com.example/.MainActivity (42 elements, 1.0s old)") {
		t.Errorf("real producer line rejected")
	}
}
