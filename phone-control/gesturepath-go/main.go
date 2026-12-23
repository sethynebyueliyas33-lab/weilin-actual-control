package main

import (
	"bufio"
	"crypto/rand"
	"encoding/binary"
	"flag"
	"fmt"
	"io"
	"math"
	"os"
	"strconv"
	"strings"
	"time"
)

type Point struct {
	X int
	Y int
}

type mt19937 struct {
	mt  [624]uint32
	mti int
}

func (m *mt19937) initGenrand(s uint32) {
	m.mt[0] = s
	for i := 1; i < 624; i++ {
		m.mt[i] = 1812433253*(m.mt[i-1]^(m.mt[i-1]>>30)) + uint32(i)
	}
	m.mti = 624
}

func (m *mt19937) initByArray(key []uint32) {
	m.initGenrand(19650218)
	i := 1
	j := 0
	k := 624
	if len(key) > k {
		k = len(key)
	}
	for ; k > 0; k-- {
		m.mt[i] = (m.mt[i] ^ ((m.mt[i-1] ^ (m.mt[i-1] >> 30)) * 1664525)) + key[j] + uint32(j)
		i++
		j++
		if i >= 624 {
			m.mt[0] = m.mt[623]
			i = 1
		}
		if j >= len(key) {
			j = 0
		}
	}
	for k = 623; k > 0; k-- {
		m.mt[i] = (m.mt[i] ^ ((m.mt[i-1] ^ (m.mt[i-1] >> 30)) * 1566083941)) - uint32(i)
		i++
		if i >= 624 {
			m.mt[0] = m.mt[623]
			i = 1
		}
	}
	m.mt[0] = 0x80000000
}

func (m *mt19937) genrand() uint32 {
	var y uint32
	mag01 := [2]uint32{0x0, 0x9908b0df}
	if m.mti >= 624 {
		var kk int
		for kk = 0; kk < 624-397; kk++ {
			y = (m.mt[kk] & 0x80000000) | (m.mt[kk+1] & 0x7fffffff)
			m.mt[kk] = m.mt[kk+397] ^ (y >> 1) ^ mag01[y&0x1]
		}
		for ; kk < 623; kk++ {
			y = (m.mt[kk] & 0x80000000) | (m.mt[kk+1] & 0x7fffffff)
			m.mt[kk] = m.mt[kk+(397-624)] ^ (y >> 1) ^ mag01[y&0x1]
		}
		y = (m.mt[623] & 0x80000000) | (m.mt[0] & 0x7fffffff)
		m.mt[623] = m.mt[396] ^ (y >> 1) ^ mag01[y&0x1]
		m.mti = 0
	}
	y = m.mt[m.mti]
	m.mti++
	y ^= y >> 11
	y ^= (y << 7) & 0x9d2c5680
	y ^= (y << 15) & 0xefc60000
	y ^= y >> 18
	return y
}

func seedToKey(seed int64) []uint32 {
	var u uint64
	if seed < 0 {
		u = uint64(-seed)
	} else {
		u = uint64(seed)
	}
	if u == 0 {
		return []uint32{0}
	}
	var key []uint32
	for u > 0 {
		key = append(key, uint32(u&0xffffffff))
		u >>= 32
	}
	return key
}

func pyRandom(seed int64) float64 {
	var m mt19937
	m.initByArray(seedToKey(seed))
	a := m.genrand() >> 5
	b := m.genrand() >> 6
	return (float64(a)*67108864.0 + float64(b)) * (1.0 / 9007199254740992.0)
}

func pyUniform(seed int64, a, b float64) float64 {
	return a + (b-a)*pyRandom(seed)
}

// entropySeed mirrors phone.py's random.Random(None): when --seed is
// omitted each call varies instead of replaying the seed-0 path.
func entropySeed() int64 {
	var buf [8]byte
	if _, err := rand.Read(buf[:]); err == nil {
		return int64(binary.LittleEndian.Uint64(buf[:]))
	}
	return time.Now().UnixNano() ^ int64(os.Getpid())<<32
}

// resolveSeed keeps an explicitly supplied seed (including 0)
// deterministic and draws entropy only when the flag was omitted.
func resolveSeed(explicit bool, seed int64) int64 {
	if explicit {
		return seed
	}
	return entropySeed()
}

func ease(t float64, kind string) float64 {
	switch kind {
	case "out":
		u := 1.0 - t
		return 1.0 - u*u*u
	case "inout":
		return t * t * (3.0 - 2.0*t)
	case "in":
		return t * t
	default:
		return t
	}
}

// maxCoord bounds path coordinates and jitter. Real screens are a
// few thousand px; without a bound, 1e308-scale inputs overflow dx
// or the wobble to +Inf and the int conversion yields garbage
// points instead of an error.
const maxCoord = 100000

func gesturePath(x1, y1, x2, y2 float64, kind string, jitter float64, points int, seed int64) ([]Point, error) {
	for _, c := range []float64{x1, y1, x2, y2} {
		if math.IsNaN(c) || math.IsInf(c, 0) || math.Abs(c) > maxCoord {
			return nil, fmt.Errorf("coordinate %v out of range +/-%d", c, maxCoord)
		}
	}
	if math.IsNaN(jitter) || math.IsInf(jitter, 0) || jitter < 0 || jitter > maxCoord {
		return nil, fmt.Errorf("jitter %v out of range 0..%d", jitter, maxCoord)
	}
	if points < 2 {
		return nil, fmt.Errorf("points must be >= 2")
	}
	if points > maxPoints {
		return nil, fmt.Errorf("points must be <= %d", maxPoints)
	}
	dx := x2 - x1
	dy := y2 - y1
	dist := math.Hypot(dx, dy)
	if dist == 0 {
		dist = 1
	}
	px := -dy / dist
	py := dx / dist
	phase := pyUniform(seed, 0, 6.28)
	res := make([]Point, points)
	for i := 0; i < points; i++ {
		t := float64(i) / float64(points-1)
		e := ease(t, kind)
		wob := jitter * math.Sin(phase+t*5.0) * math.Sin(t*math.Pi)
		x := int(math.RoundToEven(x1 + dx*e + px*wob))
		y := int(math.RoundToEven(y1 + dy*e + py*wob))
		res[i] = Point{X: x, Y: y}
	}
	res[0] = Point{X: int(x1), Y: int(y1)}
	res[points-1] = Point{X: int(x2), Y: int(y2)}
	return res, nil
}

func gestureScript(points []Point, totalMs float64) (string, error) {
	n := len(points)
	if n < 1 {
		return "", fmt.Errorf("at least 1 point required")
	}
	if math.IsNaN(totalMs) || math.IsInf(totalMs, 0) || totalMs < 0 || totalMs > maxTotalMs {
		return "", fmt.Errorf("total_ms must be between 0 and %v", maxTotalMs)
	}
	// Same coordinate bound as gesturePath: script points arrive on
	// stdin, so without this the maxCoord cap is bypassable by
	// feeding points directly instead of generating the path.
	for _, p := range points {
		if p.X > maxCoord || p.X < -maxCoord || p.Y > maxCoord || p.Y < -maxCoord {
			return "", fmt.Errorf("point %d %d out of range +/-%d", p.X, p.Y, maxCoord)
		}
	}
	denom := float64(max(1, n-1))
	sleepS := max(0.0, (totalMs/1000.0-float64(n)*0.05)/denom)
	var parts []string
	parts = append(parts, fmt.Sprintf("input motionevent DOWN %d %d", points[0].X, points[0].Y))
	for i := 1; i < n-1; i++ {
		if sleepS >= 0.004 {
			parts = append(parts, fmt.Sprintf("sleep %.3f", sleepS))
		}
		parts = append(parts, fmt.Sprintf("input motionevent MOVE %d %d", points[i].X, points[i].Y))
	}
	if sleepS >= 0.004 {
		parts = append(parts, fmt.Sprintf("sleep %.3f", sleepS))
	}
	parts = append(parts, fmt.Sprintf("input motionevent UP %d %d", points[n-1].X, points[n-1].Y))
	return strings.Join(parts, "; "), nil
}

// maxPoints caps stdin point lines for the script subcommand and the
// --points flag for path; a real gesture path is at most a few
// thousand points.
const maxPoints = 100000

// maxTotalMs caps the script subcommand's total duration; phone.py
// runs the generated script with a 30s shell timeout, so anything
// past 10 minutes is a caller bug, not a gesture.
const maxTotalMs = 600000

func run(args []string, stdin io.Reader, stdout io.Writer) int {
	return runWithStderr(args, stdin, stdout, os.Stderr)
}

func runWithStderr(args []string, stdin io.Reader, stdout, stderr io.Writer) int {
	if len(args) < 1 {
		fmt.Fprintln(stderr, "usage: gesturepath <ease|path|script> [args...]")
		return 2
	}
	sub := args[0]
	switch sub {
	case "ease":
		if len(args) != 3 {
			fmt.Fprintln(stderr, "usage: gesturepath ease <t> <kind>")
			return 2
		}
		t, err := strconv.ParseFloat(args[1], 64)
		if err != nil || math.IsNaN(t) || math.IsInf(t, 0) || t < 0 || t > 1 {
			fmt.Fprintln(stderr, "invalid t:", args[1])
			return 2
		}
		val := ease(t, args[2])
		fmt.Fprintf(stdout, "%.6f\n", val)
		return 0

	case "path":
		if len(args) < 5 {
			fmt.Fprintln(stderr, "usage: gesturepath path <x1> <y1> <x2> <y2> [--ease KIND] [--jitter PX] [--points N] [--seed N]")
			return 2
		}
		coords := make([]float64, 4)
		for i := 0; i < 4; i++ {
			v, err := strconv.ParseFloat(args[1+i], 64)
			if err != nil || math.IsNaN(v) || math.IsInf(v, 0) {
				fmt.Fprintln(stderr, "invalid coordinate:", args[1+i])
				return 2
			}
			coords[i] = v
		}
		fs := flag.NewFlagSet("path", flag.ContinueOnError)
		fs.SetOutput(stderr)
		easeKind := fs.String("ease", "out", "easing kind")
		jitter := fs.Float64("jitter", 3.0, "jitter px")
		points := fs.Int("points", 14, "number of points")
		seed := fs.Int64("seed", 0, "random seed (omit for entropy, like phone.py seed=None)")
		if err := fs.Parse(args[5:]); err != nil {
			return 2
		}
		seedSet := false
		fs.Visit(func(f *flag.Flag) {
			if f.Name == "seed" {
				seedSet = true
			}
		})
		*seed = resolveSeed(seedSet, *seed)
		if fs.NArg() != 0 {
			fmt.Fprintln(stderr, "unexpected trailing arguments")
			return 2
		}
		if math.IsNaN(*jitter) || math.IsInf(*jitter, 0) {
			fmt.Fprintln(stderr, "invalid jitter")
			return 2
		}
		pts, err := gesturePath(coords[0], coords[1], coords[2], coords[3], *easeKind, *jitter, *points, *seed)
		if err != nil {
			fmt.Fprintln(stderr, err)
			return 2
		}
		for _, p := range pts {
			fmt.Fprintf(stdout, "%d %d\n", p.X, p.Y)
		}
		return 0

	case "script":
		if len(args) != 2 {
			fmt.Fprintln(stderr, "usage: gesturepath script <total_ms>")
			return 2
		}
		totalMs, err := strconv.ParseFloat(args[1], 64)
		if err != nil || math.IsNaN(totalMs) || math.IsInf(totalMs, 0) {
			fmt.Fprintln(stderr, "invalid total_ms:", args[1])
			return 2
		}
		var pts []Point
		scanner := bufio.NewScanner(stdin)
		for scanner.Scan() {
			line := strings.TrimSpace(scanner.Text())
			if line == "" {
				continue
			}
			fields := strings.Fields(line)
			if len(fields) != 2 {
				fmt.Fprintln(stderr, "invalid point line:", line)
				return 2
			}
			x, err1 := strconv.Atoi(fields[0])
			y, err2 := strconv.Atoi(fields[1])
			if err1 != nil || err2 != nil {
				fmt.Fprintln(stderr, "invalid point coordinates:", line)
				return 2
			}
			if len(pts) >= maxPoints {
				fmt.Fprintln(stderr, "too many points (limit", maxPoints, ")")
				return 2
			}
			pts = append(pts, Point{X: x, Y: y})
		}
		if err := scanner.Err(); err != nil {
			fmt.Fprintln(stderr, "error reading stdin:", err)
			return 2
		}
		out, err := gestureScript(pts, totalMs)
		if err != nil {
			fmt.Fprintln(stderr, err)
			return 2
		}
		fmt.Fprintln(stdout, out)
		return 0

	default:
		fmt.Fprintln(stderr, "unknown subcommand:", sub)
		return 2
	}
}

func main() {
	os.Exit(run(os.Args[1:], os.Stdin, os.Stdout))
}
