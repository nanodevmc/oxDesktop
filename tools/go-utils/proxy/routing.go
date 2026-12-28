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
	attempt     routeAttempt
	key         routeKey
}

func (b *Backend) Close() {
	if b.TCP != nil {
		b.TCP.Close()
	}
	if b.WS != nil {
		b.WS.Close()
	}
}

type routeKey struct {
	dc    uint16
	media bool
}

type Router struct {
	mu        sync.Mutex
	blocked   map[string]time.Time
	preferred map[routeKey]routeAttempt
	cursor    atomic.Uint64
	logger    *Logger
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
	return &Router{blocked: make(map[string]time.Time), preferred: make(map[routeKey]routeAttempt), logger: logger}
}

func (r *Router) remember(key routeKey, attempt routeAttempt) {
	if attempt.description == "" {
		return
	}
	r.mu.Lock()
	defer r.mu.Unlock()
	r.preferred[key] = attempt
}

func (r *Router) markUnresponsive(address string) {
	r.mu.Lock()
	defer r.mu.Unlock()
	r.blocked[address] = time.Now().Add(settings.Milliseconds(defaults.UnresponsiveRouteMS))
}

func (r *Router) markDead(address string) {
	r.mu.Lock()
	defer r.mu.Unlock()
	r.blocked[address] = time.Now().Add(settings.Milliseconds(defaults.BlockedDurationMS))
}

func (r *Router) allowed(address string) bool {
	r.mu.Lock()
	defer r.mu.Unlock()
	until, blocked := r.blocked[address]
	if blocked && !time.Now().Before(until) {
		delete(r.blocked, address)
		return true
	}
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
			switch {
			case c >= 'a' && c <= 'z':
				c = 'a' + (c-'a'+26-shift)%26
			case c >= 'A' && c <= 'Z':
				c = 'A' + (c-'A'+26-shift)%26
			}
			decoded.WriteByte(c)
		}
		result = append(result, decoded.String()+".co.uk")
	}
	return result
}

// Keep a working route ahead of the fallback race on subsequent connections.
func (r *Router) prefer(attempts []routeAttempt, key routeKey) {
	r.mu.Lock()
	preferred, ok := r.preferred[key]
	r.mu.Unlock()
	if !ok {
		return
	}
	found := -1
	for i, attempt := range attempts {
		if attempt.description == preferred.description {
			found = i
			break
		}
	}
	if found < 0 {
		return
	}
	for i := range attempts {
		if i == found {
			attempts[i].delay = 0
		} else {
			attempts[i].delay += settings.Milliseconds(defaults.PreferredRouteDelayMS)
		}
	}
}

// A route attempt describes one connection without starting network I/O.
type routeAttempt struct {
	host, address, sni, description string
	delay                           time.Duration
	tcp                             bool
}

func (r *Router) plan(dc uint16, media bool) []routeAttempt {
	route := defaults.Routes[dc]
	hosts := route.Hosts
	if media {
		hosts = route.MediaHosts
	}
	if len(hosts) == 0 {
		return nil
	}
	var attempts []routeAttempt
	for _, host := range hosts {
		attempts = append(attempts, routeAttempt{host: host, sni: host, description: "direct WSS " + host})
	}
	for i, ip := range route.WebsocketIPs {
		for j, sni := range defaults.SNIHosts {
			host := hosts[(i+j)%len(hosts)]
			attempts = append(attempts, routeAttempt{
				host: host, address: net.JoinHostPort(ip, "443"), sni: sni,
				description: "fronted WSS " + ip + " via " + sni,
			})
		}
	}
	domains := decodeDomains()
	if len(domains) > 0 {
		start := int((r.cursor.Add(1) - 1) % uint64(len(domains)))
		for i := range domains {
			host := fmt.Sprintf("kws%d.%s", dc, domains[(i+start)%len(domains)])
			attempts = append(attempts, routeAttempt{
				host: host, sni: host, description: "Cloudflare WSS " + host,
				delay: settings.Milliseconds(i * defaults.RouteStaggerMS),
			})
		}
	}
	for _, ip := range route.TCPIPs {
		for _, port := range []string{"443", "80", "5222"} {
			address := net.JoinHostPort(ip, port)
			if r.allowed(address) {
				attempts = append(attempts, routeAttempt{
					address: address, description: "direct MTProto TCP " + address, tcp: true,
					delay: settings.Milliseconds(defaults.TCPFallbackDelayMS),
				})
			}
		}
	}
	return attempts
}

func (a routeAttempt) connect(ctx context.Context) (*Backend, error) {
	timeout := defaults.WebsocketTimeoutMS
	if a.tcp {
		timeout = defaults.TCPTimeoutMS
	}
	ctx, cancel := context.WithTimeout(ctx, settings.Milliseconds(timeout))
	defer cancel()
	if a.tcp {
		conn, err := (&net.Dialer{}).DialContext(ctx, "tcp", a.address)
		if err != nil {
			return nil, err
		}
		return &Backend{TCP: conn, TCPAddress: a.address, Description: a.description}, nil
	}
	conn, err := connectWebSocket(ctx, a.host, a.address, a.sni)
	if err != nil {
		return nil, err
	}
	return &Backend{WS: conn, Description: a.description}, nil
}

func (r *Router) Connect(parent context.Context, dc uint16, media bool) *Backend {
	attempts := r.plan(dc, media)
	if len(attempts) == 0 {
		return nil
	}
	ctx, cancel := context.WithTimeout(parent, settings.Milliseconds(defaults.ConnectTimeoutMS))
	defer cancel()
	key := routeKey{dc: dc, media: media}
	r.prefer(attempts, key)
	type connectionResult struct {
		backend *Backend
		attempt routeAttempt
	}
	results := make(chan connectionResult)
	failures := &routeFailures{counts: make(map[string]int)}
	var workers sync.WaitGroup
	for _, attempt := range attempts {
		workers.Add(1)
		go func(a routeAttempt) {
			defer workers.Done()
			if a.delay > 0 {
				timer := time.NewTimer(a.delay)
				defer timer.Stop()
				select {
				case <-ctx.Done():
					return
				case <-timer.C:
				}
			}
			backend, err := a.connect(ctx)
			if err != nil {
				kind := "WSS"
				if a.tcp {
					kind = "TCP"
				}
				failures.add(kind, err)
				return
			}
			// Only the winning connection is handed to the caller.
			select {
			case results <- connectionResult{backend: backend, attempt: a}:
			case <-ctx.Done():
				backend.Close()
			}
		}(attempt)
	}
	done := make(chan struct{})
	go func() { workers.Wait(); close(done) }()
	select {
	case result := <-results:
		result.backend.attempt = result.attempt
		result.backend.key = key
		// A TCP connect alone does not establish that Telegram can reply.
		// Remember TCP routes only after the first response in relay.
		if result.backend.WS != nil {
			r.remember(key, result.attempt)
		}
		r.logger.Info("connected via %s to DC%d", result.backend.Description, dc)
		return result.backend
	case <-done:
	case <-ctx.Done():
	}
	if parent.Err() == nil {
		r.logger.Warn("no route available for DC%d (media=%t, failures: %s)", dc, media, failures.summary())
	}
	return nil
}
