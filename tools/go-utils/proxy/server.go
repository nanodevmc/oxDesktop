package proxy

import (
	"bufio"
	"context"
	"io"
	"net"
	"strconv"
	"sync"
	"time"
)

const (
	maxConcurrentRoutes    = 2
	maxRouteFailures       = 4
	clientHandshakeTimeout = 15 * time.Second
	routeQueueTimeout      = 12 * time.Second
	minDataCenter          = 1
	maxDataCenter          = 5
)

type routeGate struct {
	slots    chan struct{}
	mu       sync.Mutex
	failures uint
	until    time.Time
}

func newRouteGate() *routeGate { return &routeGate{slots: make(chan struct{}, maxConcurrentRoutes)} }

func (g *routeGate) ready(now time.Time) bool {
	g.mu.Lock()
	defer g.mu.Unlock()
	return !now.Before(g.until)
}

func (g *routeGate) record(success bool, now time.Time) {
	g.mu.Lock()
	defer g.mu.Unlock()
	if success {
		g.failures, g.until = 0, time.Time{}
		return
	}
	if g.failures < maxRouteFailures {
		g.failures++
	}
	g.until = now.Add(time.Second * time.Duration(1<<g.failures))
}

func standardDC(index int16) (uint16, bool) {
	n := int(index)
	if n < 0 {
		n = -n
	}
	return uint16(n), n >= minDataCenter && n <= maxDataCenter
}

var httpMethods = []string{"GET ", "POST ", "HEAD ", "PUT ", "DELETE ", "OPTIONS ", "CONNECT ", "PATCH "}

func looksHTTP(reader *bufio.Reader) bool {
	for size := 1; size <= 8; size++ {
		prefix, err := reader.Peek(size)
		if err != nil {
			return false
		}
		possible := false
		for _, method := range httpMethods {
			if len(prefix) >= len(method) && string(prefix[:len(method)]) == method {
				return true
			}
			if len(prefix) < len(method) && string(prefix) == method[:len(prefix)] {
				possible = true
			}
		}
		if !possible {
			return false
		}
	}
	return false
}

func Serve(parent context.Context, config Config) error {
	ctx, cancel := context.WithCancel(parent)
	defer cancel()
	watchParent(ctx, config.ParentPID, cancel)
	listener, err := net.Listen("tcp4", net.JoinHostPort("127.0.0.1", strconv.Itoa(int(config.Port))))
	if err != nil {
		return err
	}
	defer listener.Close()
	stop := context.AfterFunc(ctx, func() { listener.Close() })
	defer stop()
	logger := NewLogger(config.LogFile)
	router := NewRouter(logger)
	var gates [maxDataCenter]*routeGate
	for i := range gates {
		gates[i] = newRouteGate()
	}
	logger.Info("listening on 127.0.0.1:%d", config.Port)
	var clients sync.WaitGroup
	defer func() { cancel(); clients.Wait() }()
	for {
		conn, err := listener.Accept()
		if err != nil {
			if ctx.Err() != nil {
				return nil
			}
			return err
		}
		clients.Add(1)
		go func() {
			defer clients.Done()
			defer conn.Close()
			stop := context.AfterFunc(ctx, func() { conn.Close() })
			defer stop()
			handleClient(ctx, conn, config, router, gates, logger)
		}()
	}
}

func handleClient(ctx context.Context, conn net.Conn, config Config, router *Router, gates [maxDataCenter]*routeGate, logger *Logger) {
	reader := bufio.NewReader(conn)
	_ = conn.SetReadDeadline(time.Now().Add(clientHandshakeTimeout))
	if looksHTTP(reader) {
		handleHTTP(conn, reader, config.Port, logger)
		return
	}
	var raw [handshakeLength]byte
	if _, err := io.ReadFull(reader, raw[:]); err != nil {
		return
	}
	_ = conn.SetReadDeadline(time.Time{})
	handshake, err := ParseClientHandshake(raw, config.Secret)
	if err != nil {
		logger.Warn("[%s] rejected MTProto handshake: %v", conn.RemoteAddr(), err)
		return
	}
	dc, ok := standardDC(handshake.DCIndex)
	if !ok {
		logger.Warn("[%s] unsupported DC index %d", conn.RemoteAddr(), handshake.DCIndex)
		return
	}
	gate := gates[dc-1]
	timer := time.NewTimer(routeQueueTimeout)
	defer timer.Stop()
	select {
	case gate.slots <- struct{}{}:
	case <-ctx.Done():
		return
	case <-timer.C:
		return
	}
	if !gate.ready(time.Now()) {
		<-gate.slots
		return
	}
	backend := router.Connect(ctx, dc, handshake.Media)
	gate.record(backend != nil, time.Now())
	<-gate.slots
	if backend == nil {
		logger.Warn("[%s] no route available for DC%d", conn.RemoteAddr(), dc)
		return
	}
	relay(&bufferedConn{conn, reader}, handshake, backend, router, logger)
}
