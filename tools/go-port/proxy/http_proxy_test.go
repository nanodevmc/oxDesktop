package proxy

import (
	"bufio"
	"fmt"
	"io"
	"net"
	"net/http"
	"strings"
	"testing"
	"time"
)

func TestTargetParsing(t *testing.T) {
	for _, test := range []struct {
		target, header   string
		hint, secure, ok bool
		host, path       string
		port             uint16
	}{
		{"https://example.com/a?q=1", "", false, true, true, "example.com", "/a?q=1", 443},
		{"http://example.com:8080/a", "", false, false, true, "example.com", "/a", 8080},
		{"/a", "[::1]:123", true, true, true, "::1", "/a", 123},
		{"/a", "", false, false, false, "", "/a", 0},
		{"https://user@example.com/", "", false, false, false, "", "", 0},
	} {
		secure, host, port, path, ok := parseTarget(test.target, test.header, test.hint)
		if ok != test.ok || secure != test.secure || host != test.host || port != test.port || path != test.path {
			t.Errorf("%+v => %v %q %d %q %v", test, secure, host, port, path, ok)
		}
	}
}

func TestHTTPProxyForwardsChunkedBody(t *testing.T) {
	listener, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	defer listener.Close()
	done := make(chan error, 1)
	go func() {
		conn, err := listener.Accept()
		if err != nil {
			done <- err
			return
		}
		defer conn.Close()
		req, err := http.ReadRequest(bufio.NewReader(conn))
		if err != nil {
			done <- err
			return
		}
		body, err := io.ReadAll(req.Body)
		if err == nil && (req.URL.RequestURI() != "/path?q=1" || string(body) != "hello" || req.Header.Get("X-Ox-Tls") != "") {
			err = fmt.Errorf("unexpected request %s %q", req.URL, body)
		}
		if err == nil {
			_, err = io.WriteString(conn, "HTTP/1.1 200 OK\r\nContent-Length: 2\r\nConnection: close\r\n\r\nOK")
		}
		done <- err
	}()
	client, proxy := net.Pipe()
	defer client.Close()
	go func() { defer proxy.Close(); handleHTTP(proxy, bufio.NewReader(proxy), 1443, NewLogger("")) }()
	client.SetDeadline(time.Now().Add(5 * time.Second))
	request := "POST http://" + listener.Addr().String() + "/path?q=1 HTTP/1.1\r\nHost: " + listener.Addr().String() + "\r\nTransfer-Encoding: chunked\r\n\r\n5\r\nhello\r\n0\r\n\r\n"
	if _, err := io.WriteString(client, request); err != nil {
		t.Fatal(err)
	}
	response, err := http.ReadResponse(bufio.NewReader(client), nil)
	if err != nil {
		t.Fatal(err)
	}
	body, err := io.ReadAll(response.Body)
	if err != nil || string(body) != "OK" {
		t.Fatalf("response %q: %v", body, err)
	}
	if err := <-done; err != nil {
		t.Fatal(err)
	}
}

func TestHTTPHeaderLimitAndLoop(t *testing.T) {
	reader := bufio.NewReader(strings.NewReader("GET / HTTP/1.1\r\nX: " + strings.Repeat("x", 32768) + "\r\n\r\n"))
	if _, err := readHTTPHeader(reader); err == nil {
		t.Fatal("accepted oversized header")
	}
	if !isSelf("localhost", 1443, 1443) || isSelf("localhost", 443, 1443) {
		t.Fatal("incorrect loop detection")
	}
}
