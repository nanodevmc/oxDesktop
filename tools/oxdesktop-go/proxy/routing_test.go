package proxy

import (
	"strings"
	"testing"
	"time"
)

func TestRoutingTables(t *testing.T) {
	for dc := uint16(1); dc <= 5; dc++ {
		if len(dcIPs[dc]) == 0 || len(dcTCPIPs[dc]) == 0 ||
			len(dcHosts[hostKey{dc, false}]) == 0 || len(dcHosts[hostKey{dc, true}]) == 0 {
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
