package proxy

import (
	"bufio"
	"context"
	"errors"
	"fmt"
	"io"
	"net"
	"net/http"
	"net/url"
	"strconv"
	"strings"
	"sync/atomic"
	"time"
)

const badRequest = "HTTP/1.1 400 Bad Request\r\nConnection: close\r\n\r\n"
const badGateway = "HTTP/1.1 502 Bad Gateway\r\nConnection: close\r\n\r\n"
const selfResponse = "HTTP/1.1 200 OK\r\nContent-Type: text/plain\r\nConnection: close\r\nContent-Length: 13\r\n\r\noxWsProxy OK\n"

type bufferedConn struct {
	net.Conn
	reader *bufio.Reader
}

func (c *bufferedConn) Read(p []byte) (int, error) { return c.reader.Read(p) }

func (c *bufferedConn) CloseWrite() error {
	if half, ok := c.Conn.(interface{ CloseWrite() error }); ok {
		return half.CloseWrite()
	}
	return c.Conn.Close()
}

func readHTTPHeader(reader *bufio.Reader) ([]byte, error) {
	var header []byte
	for {
		part, err := reader.ReadSlice('\n')
		header = append(header, part...)
		if len(header) > 32768 {
			return nil, errors.New("HTTP header too large")
		}
		if strings.HasSuffix(string(header), "\r\n\r\n") {
			return header, nil
		}
		if err != nil && err != bufio.ErrBufferFull {
			return nil, err
		}
	}
}

func hostPort(text string, fallback uint16) (string, uint16, bool) {
	text = strings.TrimSpace(text)
	if text == "" {
		return "", 0, false
	}
	if strings.HasPrefix(text, "[") {
		end := strings.IndexByte(text, ']')
		if end < 2 {
			return "", 0, false
		}
		host, suffix := text[1:end], text[end+1:]
		if suffix == "" {
			return host, fallback, true
		}
		if !strings.HasPrefix(suffix, ":") {
			return "", 0, false
		}
		port, err := strconv.ParseUint(suffix[1:], 10, 16)
		return host, uint16(port), err == nil && port != 0
	}
	if strings.Count(text, ":") == 1 {
		host, value, _ := strings.Cut(text, ":")
		port, err := strconv.ParseUint(value, 10, 16)
		return host, uint16(port), host != "" && err == nil && port != 0
	}
	return text, fallback, true
}

func parseTarget(target, hostHeader string, tlsHint bool) (bool, string, uint16, string, bool) {
	if strings.HasPrefix(target, "http://") || strings.HasPrefix(target, "https://") {
		u, err := url.Parse(target)
		if err != nil || u.Host == "" || u.User != nil {
			return false, "", 0, "", false
		}
		secure := u.Scheme == "https" || tlsHint
		port := uint16(80)
		if secure {
			port = 443
		}
		host, port, ok := hostPort(u.Host, port)
		path := u.RequestURI()
		if path == "" {
			path = "/"
		}
		return secure, host, port, path, ok
	}
	port := uint16(80)
	if tlsHint {
		port = 443
	}
	host, port, ok := hostPort(hostHeader, port)
	if !strings.HasPrefix(target, "/") {
		target = "/" + target
	}
	return tlsHint, host, port, target, ok
}

func isSelf(host string, port, listen uint16) bool {
	return (strings.EqualFold(host, "localhost") || host == "127.0.0.1") && port == listen
}

type idleConn struct {
	net.Conn
	halfClosed *atomic.Bool
}

func (c idleConn) Read(p []byte) (int, error) {
	if c.halfClosed.Load() {
		_ = c.SetReadDeadline(time.Now().Add(10 * time.Second))
	}
	return c.Conn.Read(p)
}

func (c idleConn) Write(p []byte) (int, error) {
	if c.halfClosed.Load() {
		_ = c.SetWriteDeadline(time.Now().Add(10 * time.Second))
	}
	return c.Conn.Write(p)
}

func copyConnections(a, b net.Conn) {
	var halfClosed atomic.Bool
	done := make(chan struct{}, 2)
	copyOne := func(dst, src net.Conn) {
		_, _ = io.Copy(idleConn{dst, &halfClosed}, idleConn{src, &halfClosed})
		if half, ok := dst.(interface{ CloseWrite() error }); ok {
			_ = half.CloseWrite()
		}
		done <- struct{}{}
	}
	go copyOne(a, b)
	go copyOne(b, a)
	<-done
	halfClosed.Store(true)
	_ = a.SetDeadline(time.Now().Add(10 * time.Second))
	_ = b.SetDeadline(time.Now().Add(10 * time.Second))
	<-done
}

func handleHTTP(client net.Conn, reader *bufio.Reader, listen uint16, logger *Logger) {
	header, err := readHTTPHeader(reader)
	_ = client.SetReadDeadline(time.Time{})
	if err != nil {
		_ = writeAll(client, []byte(badRequest))
		return
	}
	req, err := http.ReadRequest(bufio.NewReader(strings.NewReader(string(header))))
	if err != nil {
		_ = writeAll(client, []byte(badRequest))
		return
	}
	if strings.EqualFold(req.Method, "CONNECT") {
		host, port, ok := hostPort(req.Host, 443)
		if !ok {
			_ = writeAll(client, []byte(badRequest))
			return
		}
		if isSelf(host, port, listen) {
			_ = writeAll(client, []byte(badGateway))
			return
		}
		upstream, err := net.DialTimeout("tcp", net.JoinHostPort(host, strconv.Itoa(int(port))), 10*time.Second)
		if err != nil {
			_ = writeAll(client, []byte(badGateway))
			return
		}
		defer upstream.Close()
		if writeAll(client, []byte("HTTP/1.1 200 Connection Established\r\n\r\n")) != nil {
			return
		}
		copyConnections(&bufferedConn{client, reader}, upstream)
		return
	}
	tlsHint := req.Header.Get("X-Ox-Tls") == "1"
	secure, host, port, path, ok := parseTarget(req.RequestURI, req.Host, tlsHint)
	if !ok {
		_ = writeAll(client, []byte(badRequest))
		return
	}
	if isSelf(host, port, listen) {
		_ = writeAll(client, []byte(selfResponse))
		return
	}
	address := net.JoinHostPort(host, strconv.Itoa(int(port)))
	var upstream net.Conn
	if secure {
		ctx, cancel := context.WithTimeout(context.Background(), 8*time.Second)
		upstream, err = connectTLS(ctx, host, address, host)
		cancel()
	} else {
		upstream, err = net.DialTimeout("tcp", address, 10*time.Second)
	}
	if err != nil || upstream == nil {
		_ = writeAll(client, []byte(badGateway))
		return
	}
	defer upstream.Close()
	var out strings.Builder
	fmt.Fprintf(&out, "%s %s HTTP/1.1\r\n", req.Method, path)
	hasHost := false
	for _, line := range strings.Split(string(header), "\r\n")[1:] {
		key, _, ok := strings.Cut(line, ":")
		if !ok {
			continue
		}
		switch strings.ToLower(strings.TrimSpace(key)) {
		case "connection", "proxy-connection", "proxy-authorization", "x-ox-tls":
			continue
		case "host":
			hasHost = true
			fmt.Fprintf(&out, "Host: %s\r\n", req.Host)
			continue
		}
		out.WriteString(line + "\r\n")
	}
	if !hasHost {
		fmt.Fprintf(&out, "Host: %s\r\n", req.Host)
	}
	out.WriteString("Connection: close\r\n\r\n")
	if writeAll(upstream, []byte(out.String())) != nil {
		return
	}
	logger.Info("HTTP %s %s", req.Method, address)
	copyConnections(&bufferedConn{client, reader}, upstream)
}
