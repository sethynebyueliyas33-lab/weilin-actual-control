package main

import (
	"bytes"
	"strings"
	"testing"
)

func mustParse(t *testing.T, in string) []node {
	t.Helper()
	nodes, err := parseNodes([]byte(in))
	if err != nil {
		t.Fatalf("parseNodes(%q): %v", in, err)
	}
	return nodes
}

func TestBasic(t *testing.T) {
	in := `<?xml version="1.0" encoding="UTF-8"?><hierarchy rotation="0">` +
		`<node text="微信" content-desc="" class="android.widget.TextView" clickable="true" bounds="[0,100][200,300]"/>` +
		`<node text="" content-desc="搜索" class="android.widget.EditText" clickable="false" bounds="[10,20][110,61]"/>` +
		`</hierarchy>`
	nodes := mustParse(t, in)
	if len(nodes) != 2 {
		t.Fatalf("got %d nodes", len(nodes))
	}
	if nodes[0].Text != "微信" || nodes[0].Class != "TextView" || !nodes[0].Clickable ||
		nodes[0].Editable || nodes[0].Center[0] != 100 || nodes[0].Center[1] != 200 {
		t.Fatalf("node0 = %+v", nodes[0])
	}
	// editable is "EditText" in the full class; center floors (61+20)/2=40.
	if !nodes[1].Editable || nodes[1].Desc != "搜索" || nodes[1].Center[1] != 40 {
		t.Fatalf("node1 = %+v", nodes[1])
	}
}

func TestShellNoisePrefix(t *testing.T) {
	in := "UI hierarchy dumped to: /sdcard/window_dump.xml\n<?xml version=\"1.0\"?>" +
		`<hierarchy><node text="a" class="android.view.View" bounds="[0,0][9,9]"/></hierarchy>`
	if nodes := mustParse(t, in); len(nodes) != 1 || nodes[0].Text != "a" {
		t.Fatalf("nodes = %+v", nodes)
	}
	// No declaration at all: whole text parsed as-is (Python find -> -1).
	in2 := `<hierarchy><node text="b" bounds="[0,0][9,9]"/></hierarchy>`
	if nodes := mustParse(t, in2); len(nodes) != 1 || nodes[0].Text != "b" {
		t.Fatalf("nodes = %+v", nodes)
	}
}

func TestBoundsQuirks(t *testing.T) {
	cases := []struct {
		bounds string
		keep   bool
	}{
		{"[0,0][10,10]", true},
		{"[0,0][10,10]trailing", true}, // re.match, not fullmatch
		{" [0,0][10,10]", false},       // anchored at start
		{"[-1,0][10,10]", false},       // \d+ has no sign
		{"[0,0][10]", false},
		{"", false},
		{"[007,0][10,10]", true},
	}
	for _, c := range cases {
		in := `<hierarchy><node text="x" bounds="` + c.bounds + `"/></hierarchy>`
		nodes := mustParse(t, in)
		if (len(nodes) == 1) != c.keep {
			t.Errorf("bounds %q: kept=%v want %v", c.bounds, len(nodes) == 1, c.keep)
		}
	}
}

func TestDefaultsAndClass(t *testing.T) {
	in := `<hierarchy>` +
		`<node bounds="[0,0][4,4]"/>` +
		`<node class="EditText" clickable="True" bounds="[0,0][4,4]"/>` +
		`<node class="com.example.MyEditTextBox" bounds="[0,0][4,4]"/>` +
		`<node class="nodot" bounds="[0,0][4,4]"/>` +
		`<node class="trailing." bounds="[0,0][4,4]"/>` +
		`</hierarchy>`
	nodes := mustParse(t, in)
	if len(nodes) != 5 {
		t.Fatalf("got %d", len(nodes))
	}
	if nodes[0].Text != "" || nodes[0].Class != "" || nodes[0].Clickable || nodes[0].Editable {
		t.Errorf("defaults = %+v", nodes[0])
	}
	if nodes[1].Clickable {
		t.Errorf("clickable=True must not count, only exact \"true\"")
	}
	if !nodes[1].Editable || !nodes[2].Editable {
		t.Errorf("EditText substring check failed: %+v %+v", nodes[1], nodes[2])
	}
	if nodes[3].Class != "nodot" || nodes[4].Class != "" {
		t.Errorf("short class: %q %q", nodes[3].Class, nodes[4].Class)
	}
}

func TestRootIsNodeAndNested(t *testing.T) {
	in := `<node text="root" bounds="[0,0][100,100]">` +
		`<node text="kid" bounds="[1,1][2,2]"/><other><node text="deep" bounds="[3,3][4,4]"/></other></node>`
	nodes := mustParse(t, in)
	if len(nodes) != 3 || nodes[0].Text != "root" || nodes[2].Text != "deep" {
		t.Fatalf("nodes = %+v", nodes)
	}
}

func TestEntitiesAndEscapes(t *testing.T) {
	in := `<hierarchy><node text="a &amp; &lt;b&gt; &quot;c&quot; &#24494;" bounds="[0,0][4,4]"/></hierarchy>`
	nodes := mustParse(t, in)
	if nodes[0].Text != `a & <b> "c" 微` {
		t.Fatalf("text = %q", nodes[0].Text)
	}
}

func TestRejects(t *testing.T) {
	bad := []string{
		``,
		`not xml`,
		`<hierarchy><node bounds="[0,0][4,4]"></hierarchy>`,
		`<hierarchy/><hierarchy/>`,
		`<hierarchy/>trailing`,
		`<!DOCTYPE hierarchy [<!ENTITY x "y">]><hierarchy/>`,
		`<hierarchy><node bounds="[99999999999999999999,0][4,4]"/></hierarchy>`,
		// Duplicate attributes: ElementTree rejects the dump;
		// last-wins would silently report the second text.
		`<hierarchy><node text="a" text="b" bounds="[0,0][4,4]"/></hierarchy>`,
		`<hierarchy rotation="0" rotation="1"><node bounds="[0,0][4,4]"/></hierarchy>`,
	}
	for _, in := range bad {
		if _, err := parseNodes([]byte(in)); err == nil {
			t.Errorf("parseNodes(%q) unexpectedly ok", in)
		}
	}
}

func TestRunExitCodesAndCap(t *testing.T) {
	var out, errb bytes.Buffer
	if rc := run(strings.NewReader(`<hierarchy/>`), &out, &errb); rc != 0 || out.String() != "[]\n" {
		t.Fatalf("empty hierarchy rc=%d out=%q", rc, out.String())
	}
	out.Reset()
	if rc := run(strings.NewReader(`<hierarchy`), &out, &errb); rc != 2 {
		t.Fatalf("malformed rc=%d", rc)
	}
	big := strings.NewReader(strings.Repeat("x", maxInput+1))
	if rc := run(big, &out, &errb); rc != 2 {
		t.Fatalf("oversize rc=%d", rc)
	}
}

func TestCenterOverflowSafe(t *testing.T) {
	// Near-int64-max bounds: (a+b)/2 would wrap negative; the exact
	// midpoint of 9223372036854775806 and ...807 is ...806.
	in := `<hierarchy><node text="x" bounds="[9223372036854775806,9223372036854775807][9223372036854775807,9223372036854775807]"/></hierarchy>`
	nodes := mustParse(t, in)
	if len(nodes) != 1 || nodes[0].Center[0] != 9223372036854775806 || nodes[0].Center[1] != 9223372036854775807 {
		t.Fatalf("center = %+v", nodes)
	}
	if midpoint(0, 1) != 0 || midpoint(1, 2) != 1 || midpoint(3, 4) != 3 {
		t.Fatalf("midpoint small values wrong")
	}
}
