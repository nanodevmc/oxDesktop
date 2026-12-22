package proxy

import (
	"context"
	"crypto/tls"
	"net"
	"net/url"
	"time"

	"github.com/gorilla/websocket"
)

func connectWebSocket(ctx context.Context, host, address, serverName string) (*websocket.Conn, error) {
	dialer := websocket.Dialer{
		HandshakeTimeout: 8 * time.Second,
		Subprotocols:     []string{"binary"},
		TLSClientConfig:  &tls.Config{ServerName: serverName, MinVersion: tls.VersionTLS12},
	}
	if address != "" {
		dialer.NetDialContext = func(ctx context.Context, network, _ string) (net.Conn, error) {
			return (&net.Dialer{}).DialContext(ctx, network, address)
		}
	}
	target := url.URL{Scheme: "wss", Host: host, Path: "/apiws"}
	conn, response, err := dialer.DialContext(ctx, target.String(), nil)
	if response != nil && response.Body != nil {
		response.Body.Close()
	}
	return conn, err
}

func connectTLS(ctx context.Context, host, address, serverName string) (net.Conn, error) {
	dialer := tls.Dialer{Config: &tls.Config{ServerName: serverName, MinVersion: tls.VersionTLS12}}
	return dialer.DialContext(ctx, "tcp", address)
}
