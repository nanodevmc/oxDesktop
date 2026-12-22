package proxy

import (
	"bytes"
	"io"
	"net"
	"testing"
	"time"
)

func tcpPair(t *testing.T) (*net.TCPConn, *net.TCPConn) {
	t.Helper()
	listener, err := net.ListenTCP("tcp", &net.TCPAddr{IP: net.IPv4(127, 0, 0, 1)})
	if err != nil {
		t.Fatal(err)
	}
	defer listener.Close()
	a, err := net.DialTCP("tcp", nil, listener.Addr().(*net.TCPAddr))
	if err != nil {
		t.Fatal(err)
	}
	b, err := listener.AcceptTCP()
	if err != nil {
		a.Close()
		t.Fatal(err)
	}
	deadline := time.Now().Add(5 * time.Second)
	a.SetDeadline(deadline)
	b.SetDeadline(deadline)
	return a, b
}

func TestRelayTCPHalfClose(t *testing.T) {
	client, incoming := tcpPair(t)
	defer client.Close()
	outgoing, server := tcpPair(t)
	defer server.Close()
	secret := bytes.Repeat([]byte{7}, 16)
	prefix, send, receive := clientPrefix(t, secret, Intermediate, 2)
	handshake, err := ParseClientHandshake(prefix, secret)
	if err != nil {
		t.Fatal(err)
	}
	logger := NewLogger("")
	done := make(chan struct{})
	go func() {
		defer close(done)
		relay(incoming, handshake, &Backend{TCP: outgoing}, NewRouter(logger), logger)
	}()
	var header [64]byte
	if _, err := io.ReadFull(server, header[:]); err != nil {
		t.Fatal(err)
	}
	decrypt, err := ctrStream(header[8:40], header[40:56])
	if err != nil {
		t.Fatal(err)
	}
	var reverse [48]byte
	for i := range reverse {
		reverse[i] = header[55-i]
	}
	encrypt, err := ctrStream(reverse[:32], reverse[32:])
	if err != nil {
		t.Fatal(err)
	}
	decrypt.XORKeyStream(header[:], header[:])
	data := []byte("hello from client")
	send.XORKeyStream(data, data)
	if err := writeAll(client, data); err != nil {
		t.Fatal(err)
	}
	if err := client.CloseWrite(); err != nil {
		t.Fatal(err)
	}
	received, err := io.ReadAll(server)
	if err != nil {
		t.Fatal(err)
	}
	decrypt.XORKeyStream(received, received)
	if string(received) != "hello from client" {
		t.Fatalf("got %q", received)
	}
	reply := []byte("delayed response")
	encrypt.XORKeyStream(reply, reply)
	if err := writeAll(server, reply); err != nil {
		t.Fatal(err)
	}
	server.CloseWrite()
	reply, err = io.ReadAll(client)
	if err != nil {
		t.Fatal(err)
	}
	receive.XORKeyStream(reply, reply)
	if string(reply) != "delayed response" {
		t.Fatalf("got %q", reply)
	}
	select {
	case <-done:
	case <-time.After(5 * time.Second):
		t.Fatal("relay did not stop")
	}
}
