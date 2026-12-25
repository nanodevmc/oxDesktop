package proxy

import (
	"bufio"
	"strings"
	"testing"
	"time"
)

func TestStandardDC(t *testing.T) {
	for _, n := range []int16{1, -2, 5} {
		if _, ok := standardDC(n); !ok {
			t.Errorf("rejected %d", n)
		}
	}
	for _, n := range []int16{0, 6, -32768} {
		if _, ok := standardDC(n); ok {
			t.Errorf("accepted %d", n)
		}
	}
}

func TestRouteGateBackoff(t *testing.T) {
	gate := newRouteGate()
	now := time.Now()
	gate.record(false, now)
	if gate.ready(now.Add(time.Second)) || !gate.ready(now.Add(2*time.Second)) {
		t.Fatal("bad backoff")
	}
	gate.record(true, now)
	if !gate.ready(now) {
		t.Fatal("did not recover")
	}
}

func TestHTTPDetection(t *testing.T) {
	for _, method := range httpMethods {
		if !looksHTTP(bufio.NewReader(strings.NewReader(method + "target"))) {
			t.Errorf("missed %s", method)
		}
	}
	if looksHTTP(bufio.NewReader(strings.NewReader("\xef\xef\xef\xef"))) {
		t.Fatal("MTProto detected as HTTP")
	}
}
