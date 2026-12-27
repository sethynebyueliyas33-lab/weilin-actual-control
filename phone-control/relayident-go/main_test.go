package main

import (
	"bytes"
	"strings"
	"testing"
)

func TestParseListenerPID(t *testing.T) {
	tests := []struct {
		name     string
		ssOutput string
		port     int
		wantPID  int
		wantOK   bool
	}{
		{
			name: "pid found",
			ssOutput: `State  Recv-Q Send-Q Local Address:Port  Peer Address:Port Process
LISTEN 0      128    127.0.0.1:15557     0.0.0.0:*         users:(("ssh",pid=4321,fd=4))`,
			port:    15557,
			wantPID: 4321,
			wantOK:  true,
		},
		{
			name: "first match wins",
			ssOutput: `LISTEN 0 128 127.0.0.1:15557 0.0.0.0:* users:(("ssh",pid=1111,fd=4))
LISTEN 0 128 127.0.0.1:15557 0.0.0.0:* users:(("ssh",pid=2222,fd=5))`,
			port:    15557,
			wantPID: 1111,
			wantOK:  true,
		},
		{
			name:     "multiple pids on same line extracts first",
			ssOutput: `LISTEN 0 128 127.0.0.1:15557 0.0.0.0:* users:(("ssh",pid=987,fd=4),("ssh",pid=654,fd=5))`,
			port:     15557,
			wantPID:  987,
			wantOK:   true,
		},
		{
			name:     "pid terminated by non-digit without comma",
			ssOutput: `LISTEN 0 128 127.0.0.1:8080 0.0.0.0:* pid=555)`,
			port:     8080,
			wantPID:  555,
			wantOK:   true,
		},
		{
			name:     "longer port sharing prefix is not a match",
			ssOutput: `LISTEN 0 128 127.0.0.1:155570 0.0.0.0:* users:(("ssh",pid=7777,fd=4))`,
			port:     15557,
			wantPID:  0,
			wantOK:   false,
		},
		{
			name:     "shorter port sharing prefix is not a match",
			ssOutput: `LISTEN 0 128 127.0.0.1:15557 0.0.0.0:* users:(("ssh",pid=7777,fd=4))`,
			port:     1555,
			wantPID:  0,
			wantOK:   false,
		},
		{
			name:     "pid zero is not a killable pid",
			ssOutput: `LISTEN 0 128 127.0.0.1:15557 0.0.0.0:* users:(("ssh",pid=0,fd=4))`,
			port:     15557,
			wantPID:  0,
			wantOK:   false,
		},
		{
			name: "other port ignored",
			ssOutput: `LISTEN 0 128 127.0.0.1:9999 0.0.0.0:* users:(("ssh",pid=1234,fd=4))
LISTEN 0 128 127.0.0.1:15557 0.0.0.0:* users:(("ssh",pid=5678,fd=4))`,
			port:    15557,
			wantPID: 5678,
			wantOK:  true,
		},
		{
			name:     "no match empty input",
			ssOutput: "",
			port:     15557,
			wantPID:  0,
			wantOK:   false,
		},
		{
			name:     "no match missing pid=",
			ssOutput: `LISTEN 0 128 127.0.0.1:15557 0.0.0.0:*`,
			port:     15557,
			wantPID:  0,
			wantOK:   false,
		},
		{
			name:     "no match non-loopback address",
			ssOutput: `LISTEN 0 128 0.0.0.0:15557 0.0.0.0:* users:(("ssh",pid=4321,fd=4))`,
			port:     15557,
			wantPID:  0,
			wantOK:   false,
		},
		{
			name:     "pid= malformed non-digits",
			ssOutput: `LISTEN 0 128 127.0.0.1:15557 0.0.0.0:* users:(("ssh",pid=abc,fd=4))`,
			port:     15557,
			wantPID:  0,
			wantOK:   false,
		},
		{
			name:     "pid= malformed empty at end of line",
			ssOutput: `LISTEN 0 128 127.0.0.1:15557 0.0.0.0:* pid=`,
			port:     15557,
			wantPID:  0,
			wantOK:   false,
		},
	}

	for _, tc := range tests {
		t.Run(tc.name, func(t *testing.T) {
			gotPID, gotOK := parseListenerPID(tc.ssOutput, tc.port)
			if gotPID != tc.wantPID || gotOK != tc.wantOK {
				t.Fatalf("parseListenerPID(%q, %d) = (%d, %v), want (%d, %v)",
					tc.ssOutput, tc.port, gotPID, gotOK, tc.wantPID, tc.wantOK)
			}
		})
	}
}

func TestIsOurRelay(t *testing.T) {
	tests := []struct {
		name    string
		cmdline string
		port    int
		want    bool
	}{
		{
			name:    "valid space-separated cmdline",
			cmdline: "/usr/bin/ssh -N -L 15557:127.0.0.1:8000 user@example.com",
			port:    15557,
			want:    true,
		},
		{
			name:    "valid NUL-separated procfs cmdline",
			cmdline: "/usr/bin/ssh\x00-N\x00-L\x00127.0.0.1:15557:localhost:80\x00user@host\x00",
			port:    15557,
			want:    true,
		},
		{
			name:    "missing ssh",
			cmdline: "/usr/bin/socat\x00TCP-LISTEN:15557,fork\x00TCP:127.0.0.1:80",
			port:    15557,
			want:    false,
		},
		{
			name:    "missing port colon",
			cmdline: "/usr/bin/ssh -p 15557 user@example.com",
			port:    15557,
			want:    false,
		},
		{
			name:    "wrong port",
			cmdline: "/usr/bin/ssh -N -L 15558:127.0.0.1:8000 user@example.com",
			port:    15557,
			want:    false,
		},
		{
			name:    "sshd is not our ssh relay",
			cmdline: "/usr/sbin/sshd -L 15557:127.0.0.1:8000",
			port:    15557,
			want:    false,
		},
		{
			name:    "ssh as a path component is not the program",
			cmdline: "/opt/ssh/server -L 15557:127.0.0.1:8000",
			port:    15557,
			want:    false,
		},
		{
			name:    "longer forward port sharing suffix is not a match",
			cmdline: "/usr/bin/ssh -N -L 215557:127.0.0.1:8000 user@example.com",
			port:    15557,
			want:    false,
		},
		{
			name:    "NUL inside ssh prevents false match",
			cmdline: "s\x00sh 15557:localhost:80",
			port:    15557,
			want:    false,
		},
		{
			// ssh as a later argument does not make another
			// program our relay; only argv[0] is the program.
			name:    "ssh as an argument is not the program",
			cmdline: "python3\x00relay.py\x00ssh\x00-L\x0015557:localhost:80\x00",
			port:    15557,
			want:    false,
		},
		{
			name:    "bare ssh argv0",
			cmdline: "ssh\x00-N\x00-L\x0015557:localhost:80\x00user@host\x00",
			port:    15557,
			want:    true,
		},
	}

	for _, tc := range tests {
		t.Run(tc.name, func(t *testing.T) {
			got := isOurRelay(tc.cmdline, tc.port)
			if got != tc.want {
				t.Fatalf("isOurRelay(%q, %d) = %v, want %v", tc.cmdline, tc.port, got, tc.want)
			}
		})
	}
}

func TestRunCLI(t *testing.T) {
	tests := []struct {
		name           string
		args           []string
		stdin          string
		wantExit       int
		wantStdout     string
		wantStderrNonE bool
	}{
		{
			name:       "pid found exits 0",
			args:       []string{"pid", "--port", "15557"},
			stdin:      "LISTEN 0 128 127.0.0.1:15557 0.0.0.0:* users:((\"ssh\",pid=31337,fd=3))\n",
			wantExit:   0,
			wantStdout: "31337\n",
		},
		{
			name:       "pid not found exits 1 with empty stdout",
			args:       []string{"pid", "--port", "15557"},
			stdin:      "LISTEN 0 128 127.0.0.1:9999 0.0.0.0:* users:((\"ssh\",pid=31337,fd=3))\n",
			wantExit:   1,
			wantStdout: "",
		},
		{
			name:       "pid malformed exits 1 with empty stdout",
			args:       []string{"pid", "--port", "15557"},
			stdin:      "LISTEN 0 128 127.0.0.1:15557 0.0.0.0:* pid=bad\n",
			wantExit:   1,
			wantStdout: "",
		},
		{
			name:       "is-ours match prints yes and exits 0",
			args:       []string{"is-ours", "--port", "15557"},
			stdin:      "ssh\x00-L\x0015557:localhost:80\x00host",
			wantExit:   0,
			wantStdout: "yes\n",
		},
		{
			name:       "is-ours mismatch prints no and exits 1",
			args:       []string{"is-ours", "--port", "15557"},
			stdin:      "nginx: master process",
			wantExit:   1,
			wantStdout: "no\n",
		},
		{
			name:           "no arguments exits 2",
			args:           []string{},
			stdin:          "",
			wantExit:       2,
			wantStdout:     "",
			wantStderrNonE: true,
		},
		{
			name:           "unknown subcommand exits 2",
			args:           []string{"status", "--port", "15557"},
			stdin:          "",
			wantExit:       2,
			wantStdout:     "",
			wantStderrNonE: true,
		},
		{
			name:           "missing port flag exits 2",
			args:           []string{"pid"},
			stdin:          "",
			wantExit:       2,
			wantStdout:     "",
			wantStderrNonE: true,
		},
		{
			name:           "port 0 out of range exits 2",
			args:           []string{"pid", "--port", "0"},
			stdin:          "",
			wantExit:       2,
			wantStdout:     "",
			wantStderrNonE: true,
		},
		{
			name:           "port 65536 out of range exits 2",
			args:           []string{"is-ours", "--port", "65536"},
			stdin:          "",
			wantExit:       2,
			wantStdout:     "",
			wantStderrNonE: true,
		},
		{
			name:           "unknown flag exits 2",
			args:           []string{"pid", "--port", "15557", "--bogus"},
			stdin:          "",
			wantExit:       2,
			wantStdout:     "",
			wantStderrNonE: true,
		},
		{
			name:           "unexpected positional argument exits 2",
			args:           []string{"is-ours", "--port", "15557", "extra"},
			stdin:          "",
			wantExit:       2,
			wantStdout:     "",
			wantStderrNonE: true,
		},
	}

	for _, tc := range tests {
		t.Run(tc.name, func(t *testing.T) {
			var stdout, stderr bytes.Buffer
			code := run(tc.args, strings.NewReader(tc.stdin), &stdout, &stderr)

			if code != tc.wantExit {
				t.Fatalf("exit code = %d, want %d (stderr: %q)", code, tc.wantExit, stderr.String())
			}
			if stdout.String() != tc.wantStdout {
				t.Fatalf("stdout = %q, want %q", stdout.String(), tc.wantStdout)
			}
			if tc.wantStderrNonE && stderr.Len() == 0 {
				t.Fatalf("expected usage message on stderr, got empty stderr")
			}
			if !tc.wantStderrNonE && stderr.Len() != 0 {
				t.Fatalf("expected empty stderr, got %q", stderr.String())
			}
		})
	}
}

func TestRunRejectsOversizeStdin(t *testing.T) {
	var stdout, stderr bytes.Buffer
	big := strings.NewReader(strings.Repeat("x", maxInputBytes+1))
	if code := run([]string{"pid", "--port", "1080"}, big, &stdout, &stderr); code != 1 {
		t.Fatalf("pid oversize: code=%d want 1", code)
	}
	if stdout.Len() != 0 {
		t.Fatalf("pid oversize: stdout=%q want empty", stdout.String())
	}
}
