package proxy

import (
	"context"
	"crypto/tls"
	"errors"
	"fmt"
	"net"
	"sort"
	"strings"
	"sync"
	"sync/atomic"
	"time"

	"github.com/gorilla/websocket"
	"github.com/nanodevmc/oxDesktop/tools/go-utils/proxy/internal/settings"
)

var defaults = settings.Load()

type Backend struct {
	TCP         net.Conn
	WS          *websocket.Conn
	Description string
	TCPAddress  string
}

func (b *Backend) Close() {
	if b.TCP != nil {
		b.TCP.Close()
	}
	if b.WS != nil {
		b.WS.Close()
	}
}

type Router struct {
	mu      sync.Mutex
	blocked map[string]time.Time
	cursor  atomic.Uint64
	logger  *Logger
}

type routeFailures struct {
	mu     sync.Mutex
	counts map[string]int
}

func (f *routeFailures) add(kind string, err error) {
	var dns *net.DNSError
	var network net.Error
	var certificate *tls.CertificateVerificationError
	switch {
	case errors.As(err, &dns):
		kind += " DNS"
	case errors.As(err, &certificate):
		kind += " certificate"
	case errors.Is(err, websocket.ErrBadHandshake):
		kind += " handshake"
	case errors.As(err, &network) && network.Timeout():
		kind += " timeout"
	case errors.Is(err, context.Canceled):
		kind += " canceled"
	default:
		kind += " connection"
	}
	f.mu.Lock()
	defer f.mu.Unlock()
	f.counts[kind]++
}

func (f *routeFailures) summary() string {
	f.mu.Lock()
	defer f.mu.Unlock()
	parts := make([]string, 0, len(f.counts))
	for kind, count := range f.counts {
		parts = append(parts, fmt.Sprintf("%s: %d", kind, count))
	}
	sort.Strings(parts)
	return strings.Join(parts, ", ")
}

func NewRouter(logger *Logger) *Router {
	return &Router{blocked: make(map[string]time.Time), logger: logger}
}

func (r *Router) markDead(address string) {
	r.mu.Lock()
	defer r.mu.Unlock()
	r.blocked[address] = time.Now().Add(settings.Milliseconds(defaults.BlockedDurationMS))
}

func (r *Router) allowed(address string) bool {
	r.mu.Lock()
	defer r.mu.Unlock()
	now := time.Now()
	for key, until := range r.blocked {
		if !now.Before(until) {
			delete(r.blocked, key)
		}
	}
	_, blocked := r.blocked[address]
	return !blocked
}

func decodeDomains() []string {
	result := make([]string, 0, len(defaults.EncodedDomains))
	for _, domain := range defaults.EncodedDomains {
		prefix := strings.TrimSuffix(domain, ".com")
		shift := byte(len(prefix) % 26)
		var decoded strings.Builder
		for i := 0; i < len(prefix); i++ {
			c := prefix[i]
			if c >= 'a' && c <= 'z' {
				c = 'a' + (c-'a'+26-shift)%26
			}
			if c >= 'A' && c <= 'Z' {
				c = 'A' + (c-'A'+26-shift)%26
			}
			decoded.WriteByte(c)
		}
		result = append(result, decoded.String()+".co.uk")
	}
	return result
}

func (r *Router) Connect(parent context.Context, dc uint16, media bool) *Backend {
	route := defaults.Routes[dc]
	hosts := route.Hosts
	if media {
		hosts = route.MediaHosts
	}
	if len(hosts) == 0 {
		return nil
	}
	ctx, cancel := context.WithTimeout(parent, settings.Milliseconds(defaults.ConnectTimeoutMS))
	defer cancel()
	failures := &routeFailures{counts: make(map[string]int)}
	results := make(chan *Backend)
	var workers sync.WaitGroup
	launch := func(delay time.Duration, connect func(context.Context) *Backend) {
		workers.Add(1)
		go func() {
			defer workers.Done()
			if delay > 0 {
				timer := time.NewTimer(delay)
				defer timer.Stop()
				select {
				case <-ctx.Done():
					return
				case <-timer.C:
				}
			}
			backend := connect(ctx)
			if backend == nil {
				return
			}
			select {
			case results <- backend:
			case <-ctx.Done():
				backend.Close()
			}
		}()
	}
	wsRoute := func(host, address, sni, description string, delay time.Duration) {
		launch(delay, func(ctx context.Context) *Backend {
			ctx, stop := context.WithTimeout(ctx, settings.Milliseconds(defaults.WebsocketTimeoutMS))
			defer stop()
			ws, err := connectWebSocket(ctx, host, address, sni)
			if err != nil {
				failures.add("WSS", err)
				return nil
			}
			return &Backend{WS: ws, Description: description}
		})
	}
	for _, host := range hosts {
		wsRoute(host, "", host, "direct WSS "+host, 0)
	}
	for i, ip := range route.WebsocketIPs {
		for j, sni := range defaults.SNIHosts {
			host := hosts[(i+j)%len(hosts)]
			wsRoute(host, net.JoinHostPort(ip, "443"), sni, "fronted WSS "+ip+" via "+sni, 0)
		}
	}
	domains := decodeDomains()
	start := int(r.cursor.Add(1)-1) % len(domains)
	for i := range domains {
		domain := domains[(i+start)%len(domains)]
		host := fmt.Sprintf("kws%d.%s", dc, domain)
		wsRoute(host, "", host, "Cloudflare WSS "+host, settings.Milliseconds(i*defaults.RouteStaggerMS))
	}
	for _, ip := range route.TCPIPs {
		for _, port := range []string{"443", "80", "5222"} {
			address := net.JoinHostPort(ip, port)
			if !r.allowed(address) {
				continue
			}
			launch(settings.Milliseconds(defaults.TCPFallbackDelayMS), func(ctx context.Context) *Backend {
				ctx, stop := context.WithTimeout(ctx, settings.Milliseconds(defaults.TCPTimeoutMS))
				defer stop()
				conn, err := (&net.Dialer{}).DialContext(ctx, "tcp", address)
				if err != nil {
					failures.add("TCP", err)
					return nil
				}
				return &Backend{TCP: conn, Description: "direct MTProto TCP " + address, TCPAddress: address}
			})
		}
	}
	done := make(chan struct{})
	go func() { workers.Wait(); close(done) }()
	select {
	case backend := <-results:
		r.logger.Info("connected via %s to DC%d", backend.Description, dc)
		return backend
	case <-done:
	case <-ctx.Done():
	}
	if parent.Err() == nil {
		r.logger.Warn("no route available for DC%d (media=%t, failures: %s)", dc, media, failures.summary())
	}
	return nil
}
