package proxy

import (
	"context"
	"fmt"
	"net"
	"strings"
	"sync"
	"sync/atomic"
	"time"

	"github.com/gorilla/websocket"
)

type hostKey struct {
	dc    uint16
	media bool
}

var safeSNI = []string{"vk.com", "mail.ru", "ya.ru", "yandex.ru", "ok.ru"}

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

func NewRouter(logger *Logger) *Router {
	return &Router{blocked: make(map[string]time.Time), logger: logger}
}

func (r *Router) markDead(address string) {
	r.mu.Lock()
	defer r.mu.Unlock()
	r.blocked[address] = time.Now().Add(10 * time.Minute)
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
	result := make([]string, 0, len(encodedDomains))
	for _, domain := range encodedDomains {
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
	hosts := dcHosts[hostKey{dc, media}]
	if len(hosts) == 0 {
		return nil
	}
	ctx, cancel := context.WithTimeout(parent, 12*time.Second)
	defer cancel()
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
			ctx, stop := context.WithTimeout(ctx, 5*time.Second)
			defer stop()
			ws, err := connectWebSocket(ctx, host, address, sni)
			if err != nil {
				return nil
			}
			return &Backend{WS: ws, Description: description}
		})
	}
	for _, host := range hosts {
		wsRoute(host, "", host, "direct WSS "+host, 0)
	}
	for i, ip := range dcIPs[dc] {
		for j, sni := range safeSNI {
			host := hosts[(i+j)%len(hosts)]
			wsRoute(host, net.JoinHostPort(ip, "443"), sni, "fronted WSS "+ip+" via "+sni, 0)
		}
	}
	domains := decodeDomains()
	start := int(r.cursor.Add(1)-1) % len(domains)
	for i := range domains {
		domain := domains[(i+start)%len(domains)]
		host := fmt.Sprintf("kws%d.%s", dc, domain)
		wsRoute(host, "", host, "Cloudflare WSS "+host, time.Duration(i)*40*time.Millisecond)
	}
	for _, ip := range dcTCPIPs[dc] {
		for _, port := range []string{"443", "80", "5222"} {
			address := net.JoinHostPort(ip, port)
			if !r.allowed(address) {
				continue
			}
			launch(3*time.Second, func(ctx context.Context) *Backend {
				ctx, stop := context.WithTimeout(ctx, 4500*time.Millisecond)
				defer stop()
				conn, err := (&net.Dialer{}).DialContext(ctx, "tcp", address)
				if err != nil {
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
	return nil
}
