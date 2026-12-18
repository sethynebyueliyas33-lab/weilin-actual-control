package main

import (
	"bytes"
	"encoding/json"
	"strings"
	"testing"
)

func sp(s string) *string { return &s }
func bp(b bool) *bool     { return &b }

func rn(text, desc string, clickable, editable bool, bounds ...int64) rawNode {
	if len(bounds) == 0 {
		bounds = []int64{0, 0, 100, 50}
	}
	return rawNode{
		Text: sp(text), Desc: sp(desc), Class: sp("TextView"),
		Clickable: bp(clickable), Editable: bp(editable),
		Bounds: bounds, Center: []int64{(bounds[0] + bounds[2]) / 2, (bounds[1] + bounds[3]) / 2},
	}
}

func labels(out []node) []string {
	s := make([]string, len(out))
	for i, n := range out {
		s[i] = n.Label
	}
	return s
}

func TestTextWinsDescFallback(t *testing.T) {
	out, err := compact([]rawNode{
		rn("微信", "desc", false, false, 0, 0, 10, 10),
		rn("", "发现", false, false, 0, 20, 10, 30),
		rn("  padded  ", "desc", false, false, 0, 40, 10, 50),
	})
	if err != nil {
		t.Fatal(err)
	}
	if got := labels(out); strings.Join(got, "|") != "微信|发现|padded" {
		t.Fatalf("labels=%q", got)
	}
}

func TestWhitespaceTextDoesNotFallThrough(t *testing.T) {
	// Python: ("   " or desc) is "   ", strip -> "" ; unlabeled and
	// not clickable/editable -> dropped, desc never consulted.
	out, _ := compact([]rawNode{rn("   ", "desc", false, false)})
	if len(out) != 0 {
		t.Fatalf("want dropped, got %+v", out)
	}
	out, _ = compact([]rawNode{rn("   ", "desc", true, false)})
	if len(out) != 1 || out[0].Label != "" {
		t.Fatalf("clickable whitespace-text node: %+v", out)
	}
}

func TestUnlabeledKeepRules(t *testing.T) {
	out, _ := compact([]rawNode{
		rn("", "", false, false, 0, 0, 10, 10),         // dropped
		rn("", "", true, false, 0, 20, 10, 30),         // clickable kept
		rn("", "", false, true, 0, 40, 10, 50),         // editable kept
		rn("null", "", true, false, 0, 60, 10, 70),     // null+clickable kept, label ""
		rn("null", "", false, true, 0, 80, 10, 90),     // null+editable-only dropped (quirk)
		rn("null", "", false, false, 0, 100, 10, 110),  // null plain dropped
		rn(" null ", "", true, false, 0, 120, 10, 130), // strips to null first
	})
	if len(out) != 4 {
		t.Fatalf("want 4 kept, got %d: %+v", len(out), out)
	}
	for _, n := range out {
		if n.Label != "" {
			t.Fatalf("label should be empty: %+v", n)
		}
	}
}

func TestDedupeKeyBeforeTruncation(t *testing.T) {
	long := strings.Repeat("a", 130)
	out, _ := compact([]rawNode{
		rn(long, "", false, false, 0, 0, 10, 10),
		rn(long, "", false, false, 0, 0, 10, 10),     // exact dup dropped
		rn(long+"b", "", false, false, 0, 0, 10, 10), // differs past 120: kept
		rn(long, "", false, false, 0, 20, 10, 30),    // same label, other bounds: kept
	})
	if len(out) != 3 {
		t.Fatalf("want 3, got %d", len(out))
	}
	for _, n := range out {
		if len([]rune(n.Label)) != 120 {
			t.Fatalf("label not truncated to 120 runes: %d", len([]rune(n.Label)))
		}
	}
}

func TestTruncateRunesNotBytes(t *testing.T) {
	out, _ := compact([]rawNode{rn(strings.Repeat("微", 121), "", false, false)})
	if len(out) != 1 || len([]rune(out[0].Label)) != 120 {
		t.Fatalf("rune truncation: %+v", out)
	}
}

func TestStableSortTopThenLeft(t *testing.T) {
	out, _ := compact([]rawNode{
		rn("c", "", false, false, 50, 100, 60, 110),
		rn("a", "", false, false, 0, 100, 10, 110),
		rn("top", "", false, false, 999, 0, 1000, 10),
		rn("b", "", false, false, 50, 100, 70, 110), // same y,x as c, diff bounds: after c
	})
	if got := strings.Join(labels(out), ","); got != "top,a,c,b" {
		t.Fatalf("order=%s", got)
	}
}

func TestPyStrip(t *testing.T) {
	if got := pyStrip("\x1c\x1f hello \u00a0"); got != "hello" {
		t.Fatalf("pyStrip=%q", got)
	}
}

func TestValidate(t *testing.T) {
	bad := rn("x", "", false, false)
	bad.Bounds = []int64{1, 2, 3}
	if _, err := compact([]rawNode{bad}); err == nil {
		t.Fatal("short bounds accepted")
	}
	bad = rn("x", "", false, false)
	bad.Text = nil
	if _, err := compact([]rawNode{bad}); err == nil {
		t.Fatal("missing text accepted")
	}
	bad = rn("x", "", false, false)
	bad.Center = []int64{1}
	if _, err := compact([]rawNode{bad}); err == nil {
		t.Fatal("short center accepted")
	}
}

func TestRunCLI(t *testing.T) {
	in := `[{"text":"微信","desc":"","class":"TextView","clickable":true,"editable":false,"bounds":[0,0,10,10],"center":[5,5]}]`
	var buf bytes.Buffer
	if rc := run(strings.NewReader(in), &buf); rc != 0 {
		t.Fatalf("rc=%d", rc)
	}
	var out []node
	if err := json.Unmarshal(buf.Bytes(), &out); err != nil || len(out) != 1 || out[0].Label != "微信" {
		t.Fatalf("out=%s err=%v", buf.String(), err)
	}
	// Empty array stays [] not null.
	buf.Reset()
	if rc := run(strings.NewReader(`[]`), &buf); rc != 0 || strings.TrimSpace(buf.String()) != "[]" {
		t.Fatalf("empty: rc=%d out=%q", rc, buf.String())
	}
	for _, bad := range []string{``, `null`, `{}`, `[] []`, `[{"text":1}]`,
		`[{"text":"x","desc":"","class":"C","clickable":false,"editable":false,"bounds":[0.5,0,1,1],"center":[0,0]}]`} {
		buf.Reset()
		if rc := run(strings.NewReader(bad), &buf); rc != 2 {
			t.Fatalf("input %q rc=%d want 2", bad, rc)
		}
	}
}

func TestRunOversize(t *testing.T) {
	var buf bytes.Buffer
	big := strings.NewReader("[" + strings.Repeat(" ", maxInputBytes) + "]")
	if rc := run(big, &buf); rc != 2 {
		t.Fatalf("oversize rc=%d want 2", rc)
	}
}
