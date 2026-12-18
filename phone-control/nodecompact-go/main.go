// nodecompact-go: the pure node-compaction verdict from phone.py
// (_compact, fed by _uia_nodes) as a standalone Go CLI.
//
// Input (stdin): a JSON array of uiautomator-shaped nodes
//
//	[{"text":"...","desc":"...","class":"Button","clickable":true,
//	  "editable":false,"bounds":[x1,y1,x2,y2],"center":[cx,cy]}, ...]
//
// Output (stdout): the compacted JSON array phone.py snapshots carry:
//
//	[{"label":"...","class":"Button","clickable":true,"editable":false,
//	  "bounds":[x1,y1,x2,y2],"center":[cx,cy]}, ...]
//
// No device contact, no network. phone.py stays authoritative until a
// side-by-side integration check; this is the equivalent-replacement
// candidate, same as the earlier components (portalloc-go,
// relayident-go, snapcheck-go, healdecide-go, gesturepath-go,
// shotbudget-go).
//
// Semantics mirror _compact exactly, including its quirks:
//   - label = (text or desc or "").strip()  -- text wins, desc only
//     when text is empty; whitespace-only text does NOT fall through
//     to desc, it strips to empty.
//   - unlabeled nodes survive only when clickable or editable.
//   - label "null" (uiautomator's missing-text marker) becomes empty
//     and then survives only when clickable -- an editable-only
//     "null" node is dropped, unlike a plain empty editable node.
//   - dedupe key is (label, bounds) with the label BEFORE the
//     120-rune truncation, so labels differing only past rune 120
//     are not duplicates.
//   - stable sort by (bounds[1], bounds[0]): top-to-bottom, then
//     left-to-right; equal keys keep input order.
//
// Deliberate hardening differences (fail closed instead of Python's
// KeyError/TypeError crash or unbounded read):
//   - stdin is capped at 16 MiB; oversize input is a usage error.
//   - every node must carry all seven fields with the right types;
//     bounds must be exactly 4 integers, center exactly 2.
//   - malformed JSON / non-array top level / trailing data: exit 2.
//
// Exit codes: 0 ok, 2 usage or input error (message on stderr).
package main

import (
	"bytes"
	"encoding/json"
	"fmt"
	"io"
	"os"
	"sort"
	"strings"
	"unicode"
)

const maxInputBytes = 16 << 20 // 16 MiB; a uiautomator dump is far smaller
const maxLabelRunes = 120

type rawNode struct {
	Text      *string `json:"text"`
	Desc      *string `json:"desc"`
	Class     *string `json:"class"`
	Clickable *bool   `json:"clickable"`
	Editable  *bool   `json:"editable"`
	Bounds    []int64 `json:"bounds"`
	Center    []int64 `json:"center"`
}

type node struct {
	Label     string  `json:"label"`
	Class     string  `json:"class"`
	Clickable bool    `json:"clickable"`
	Editable  bool    `json:"editable"`
	Bounds    []int64 `json:"bounds"`
	Center    []int64 `json:"center"`
}

// pyStrip trims like Python str.strip(): Unicode whitespace plus the
// C0 separators \x1c-\x1f Python also treats as whitespace.
func pyStrip(s string) string {
	return strings.TrimFunc(s, func(r rune) bool {
		return unicode.IsSpace(r) || (r >= 0x1c && r <= 0x1f)
	})
}

func truncateRunes(s string, n int) string {
	r := []rune(s)
	if len(r) <= n {
		return s
	}
	return string(r[:n])
}

func validate(i int, n rawNode) error {
	switch {
	case n.Text == nil:
		return fmt.Errorf("node %d: missing text", i)
	case n.Desc == nil:
		return fmt.Errorf("node %d: missing desc", i)
	case n.Class == nil:
		return fmt.Errorf("node %d: missing class", i)
	case n.Clickable == nil:
		return fmt.Errorf("node %d: missing clickable", i)
	case n.Editable == nil:
		return fmt.Errorf("node %d: missing editable", i)
	case len(n.Bounds) != 4:
		return fmt.Errorf("node %d: bounds must be 4 integers", i)
	case len(n.Center) != 2:
		return fmt.Errorf("node %d: center must be 2 integers", i)
	}
	return nil
}

func compact(in []rawNode) ([]node, error) {
	type key struct {
		label  string
		bounds [4]int64
	}
	seen := make(map[key]bool)
	out := []node{}
	for i, n := range in {
		if err := validate(i, n); err != nil {
			return nil, err
		}
		label := *n.Text
		if label == "" {
			label = *n.Desc
		}
		label = pyStrip(label)
		if label == "" && !*n.Clickable && !*n.Editable {
			continue
		}
		if label == "null" {
			label = ""
			if !*n.Clickable {
				continue
			}
		}
		k := key{label, [4]int64{n.Bounds[0], n.Bounds[1], n.Bounds[2], n.Bounds[3]}}
		if seen[k] {
			continue
		}
		seen[k] = true
		out = append(out, node{
			Label:     truncateRunes(label, maxLabelRunes),
			Class:     *n.Class,
			Clickable: *n.Clickable,
			Editable:  *n.Editable,
			Bounds:    n.Bounds,
			Center:    n.Center,
		})
	}
	sort.SliceStable(out, func(a, b int) bool {
		if out[a].Bounds[1] != out[b].Bounds[1] {
			return out[a].Bounds[1] < out[b].Bounds[1]
		}
		return out[a].Bounds[0] < out[b].Bounds[0]
	})
	return out, nil
}

func run(stdin io.Reader, stdout io.Writer) int {
	data, err := io.ReadAll(io.LimitReader(stdin, maxInputBytes+1))
	if err != nil {
		fmt.Fprintln(os.Stderr, "nodecompact: read stdin:", err)
		return 2
	}
	if len(data) > maxInputBytes {
		fmt.Fprintln(os.Stderr, "nodecompact: input exceeds 16 MiB cap")
		return 2
	}
	dec := json.NewDecoder(bytes.NewReader(data))
	var in []rawNode
	if err := dec.Decode(&in); err != nil {
		fmt.Fprintln(os.Stderr, "nodecompact: invalid input:", err)
		return 2
	}
	if in == nil {
		fmt.Fprintln(os.Stderr, "nodecompact: input must be a JSON array")
		return 2
	}
	if dec.More() {
		fmt.Fprintln(os.Stderr, "nodecompact: trailing data after JSON array")
		return 2
	}
	out, err := compact(in)
	if err != nil {
		fmt.Fprintln(os.Stderr, "nodecompact:", err)
		return 2
	}
	enc := json.NewEncoder(stdout)
	enc.SetEscapeHTML(false)
	if err := enc.Encode(out); err != nil {
		fmt.Fprintln(os.Stderr, "nodecompact: write stdout:", err)
		return 2
	}
	return 0
}

func main() {
	if len(os.Args) != 1 {
		fmt.Fprintln(os.Stderr, "usage: nodecompact < nodes.json > compact.json")
		os.Exit(2)
	}
	os.Exit(run(os.Stdin, os.Stdout))
}
