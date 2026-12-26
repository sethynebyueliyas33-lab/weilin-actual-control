// uianodes-go: the pure uiautomator XML parsing from phone.py
// (_uia_nodes, minus the adb shell call) as a standalone Go CLI.
// XML dump text goes in on stdin, the node list nodecompact-go
// consumes comes out as JSON. No device contact, no network.
// phone.py stays authoritative until a side-by-side integration
// check, same as the earlier components.
package main

import (
	"bytes"
	"encoding/json"
	"encoding/xml"
	"fmt"
	"io"
	"os"
	"regexp"
	"strconv"
	"strings"
)

const maxInput = 16 << 20 // 16 MiB, same cap as nodecompact-go

type node struct {
	Text      string  `json:"text"`
	Desc      string  `json:"desc"`
	Class     string  `json:"class"`
	Clickable bool    `json:"clickable"`
	Editable  bool    `json:"editable"`
	Bounds    []int64 `json:"bounds"`
	Center    []int64 `json:"center"`
}

// Python: re.match(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]", bounds) —
// anchored at the start, trailing junk tolerated, no negatives.
var boundsRe = regexp.MustCompile(`^\[([0-9]+),([0-9]+)\]\[([0-9]+),([0-9]+)\]`)

// midpoint is (a+b)/2 for non-negative a, b without overflowing:
// bounds values parse as int64, so a dump carrying near-max values
// would wrap (a+b) negative and report a negative center where
// Python's arbitrary-precision // stays exact.
func midpoint(a, b int64) int64 {
	return a/2 + b/2 + (a%2+b%2)/2
}

func parseNodes(data []byte) ([]node, error) {
	// Python: start = xml.find("<?xml"); if start > 0: xml = xml[start:]
	// (shell noise before the declaration is skipped; no declaration
	// at all means the whole text is parsed as-is).
	if i := bytes.Index(data, []byte("<?xml")); i > 0 {
		data = data[i:]
	}
	// Deliberate hardening: reject DOCTYPE. uiautomator dumps never
	// carry one, and Go's decoder does not expand internal entities
	// the way ElementTree does, so accepting it would silently
	// diverge (entity references would come through unexpanded).
	if bytes.Contains(data, []byte("<!DOCTYPE")) {
		return nil, fmt.Errorf("DOCTYPE not allowed in uiautomator dump")
	}
	dec := xml.NewDecoder(bytes.NewReader(data))
	out := []node{}
	depth := 0
	seenRoot := false
	for {
		tok, err := dec.Token()
		if err == io.EOF {
			break
		}
		if err != nil {
			return nil, err
		}
		switch t := tok.(type) {
		case xml.StartElement:
			if depth == 0 {
				if seenRoot {
					return nil, fmt.Errorf("multiple root elements")
				}
				seenRoot = true
			}
			depth++
			// ElementTree rejects duplicate attributes anywhere in
			// the document; Go's decoder silently keeps the last
			// one, so a dump with text="a" text="b" would report
			// "b" where Python refuses the dump outright. Mirror
			// the rejection instead of guessing which value wins.
			seenAttr := map[string]bool{}
			for _, a := range t.Attr {
				k := a.Name.Space + "\x00" + a.Name.Local
				if seenAttr[k] {
					return nil, fmt.Errorf("duplicate attribute %q on <%s>", a.Name.Local, t.Name.Local)
				}
				seenAttr[k] = true
			}
			// Python root.iter("node") is document order and
			// includes the root itself when it is a <node>.
			// Namespaced tags do not match "node" in
			// ElementTree ({ns}node), nor here.
			if t.Name.Space != "" || t.Name.Local != "node" {
				continue
			}
			attrs := map[string]string{}
			for _, a := range t.Attr {
				// ElementTree keys namespaced attributes as
				// {ns}name, so el.get("text") misses them;
				// only unnamespaced attributes count here.
				if a.Name.Space == "" {
					attrs[a.Name.Local] = a.Value
				}
			}
			m := boundsRe.FindStringSubmatch(attrs["bounds"])
			if m == nil {
				continue
			}
			var b [4]int64
			for i := 0; i < 4; i++ {
				v, err := strconv.ParseInt(m[i+1], 10, 64)
				if err != nil {
					return nil, fmt.Errorf("bounds value out of range: %s", m[i+1])
				}
				b[i] = v
			}
			class := attrs["class"]
			short := class
			if i := strings.LastIndex(class, "."); i >= 0 {
				short = class[i+1:]
			}
			out = append(out, node{
				Text:      attrs["text"],
				Desc:      attrs["content-desc"],
				Class:     short,
				Clickable: attrs["clickable"] == "true",
				Editable:  strings.Contains(class, "EditText"),
				Bounds:    []int64{b[0], b[1], b[2], b[3]},
				// Python // is floor division; bounds are
				// non-negative here, so Go / matches.
				Center: []int64{midpoint(b[0], b[2]), midpoint(b[1], b[3])},
			})
		case xml.EndElement:
			depth--
		case xml.CharData:
			// ElementTree rejects non-whitespace text outside
			// the root element; mirror that instead of
			// silently accepting trailing shell noise.
			if depth == 0 && len(bytes.TrimSpace(t)) > 0 {
				return nil, fmt.Errorf("text outside root element")
			}
		}
	}
	if !seenRoot {
		return nil, fmt.Errorf("no root element")
	}
	return out, nil
}

func run(stdin io.Reader, stdout, stderr io.Writer) int {
	data, err := io.ReadAll(io.LimitReader(stdin, maxInput+1))
	if err != nil {
		fmt.Fprintln(stderr, err)
		return 2
	}
	if len(data) > maxInput {
		fmt.Fprintf(stderr, "input too large (limit %d bytes)\n", maxInput)
		return 2
	}
	nodes, err := parseNodes(data)
	if err != nil {
		fmt.Fprintln(stderr, err)
		return 2
	}
	enc := json.NewEncoder(stdout)
	enc.SetEscapeHTML(false)
	if err := enc.Encode(nodes); err != nil {
		fmt.Fprintln(stderr, err)
		return 2
	}
	return 0
}

func main() { os.Exit(run(os.Stdin, os.Stdout, os.Stderr)) }
