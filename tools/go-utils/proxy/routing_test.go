package proxy

import (
	"context"
	"net"
	"strings"
	"testing"
	"time"

	"github.com/gorilla/websocket"
)

func TestRouteFailureSummary(t *testing.T) {
	failures := &routeFailures{counts: make(map[string]int)}
	failures.add("WSS", websocket.ErrBadHandshake)
	failures.add("TCP", &net.DNSError{Err: "not found"})
	failures.add("TCP", context.Canceled)
	failures.add("WSS", websocket.ErrBadHandshake)
	if got, want := failures.summary(), "TCP DNS: 1, TCP canceled: 1, WSS handshake: 2"; got != want {
		t.Fatalf("summary = %q, want %q", got, want)
	}
}

func TestRoutingTables(t *testing.T) {
	for dc := uint16(1); dc <= 5; dc++ {
		route := defaults.Routes[dc]
		if len(route.WebsocketIPs) == 0 || len(route.TCPIPs) == 0 ||
			len(route.Hosts) == 0 || len(route.MediaHosts) == 0 {
			t.Errorf("missing routes for DC%d", dc)
		}
	}
	for _, domain := range decodeDomains() {
		if !strings.HasSuffix(domain, ".co.uk") {
			t.Errorf("bad domain %q", domain)
		}
	}
}

func TestDeadRouteExpiresIndependently(t *testing.T) {
	r := NewRouter(NewLogger(""))
	r.markDead("192.0.2.1:443")
	if r.allowed("192.0.2.1:443") || !r.allowed("192.0.2.1:80") {
		t.Fatal("bad cooldown")
	}
	r.blocked["192.0.2.1:443"] = time.Now().Add(-time.Second)
	if !r.allowed("192.0.2.1:443") {
		t.Fatal("expired route remains blocked")
	}
}

func TestPreferredRouteKeepsFallbacks(t *testing.T) {
	r := NewRouter(NewLogger(""))
	key := routeKey{dc: 2}
	r.preferred[key] = routeAttempt{description: "working"}
	attempts := []routeAttempt{
		{description: "other", delay: time.Second},
		{description: "working", delay: time.Second},
	}
	r.prefer(attempts, key)
	if attempts[1].delay != 0 || attempts[0].delay <= time.Second {
		t.Fatal("preferred route did not get a head start")
	}
	other := []routeAttempt{{description: "working", delay: time.Second}}
	r.prefer(other, routeKey{dc: 2, media: true})
	if other[0].delay != time.Second {
		t.Fatal("media routes must have independent preferences")
	}
}
