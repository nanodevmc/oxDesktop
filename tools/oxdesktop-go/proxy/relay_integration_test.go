package proxy

import (
	"bytes"
	"io"
	"net"
	"testing"
	"time"
)

func TestRelayEncryptedRoundTrip(t *testing.T) {
	secret := bytes.Repeat([]byte{0x42}, 16)
	prefix, clientSend, clientReceive := clientPrefix(t, secret, Intermediate, 2)
	handshake, err := ParseClientHandshake(prefix, secret)
	if err != nil {
		t.Fatal(err)
	}
	client, proxyClient := net.Pipe()
	proxyServer, server := net.Pipe()
	defer client.Close()
	defer server.Close()
	deadline := time.Now().Add(5 * time.Second)
	for _, conn := range []net.Conn{client, proxyClient, proxyServer, server} {
		conn.SetDeadline(deadline)
	}
	done := make(chan struct{})
	logger := NewLogger("")
	go func() {
		defer close(done)
		relay(proxyClient, handshake, &Backend{TCP: proxyServer}, NewRouter(logger), logger)
	}()
	result := make(chan error, 1)
	go func() {
		var raw [64]byte
		if _, err := io.ReadFull(server, raw[:]); err != nil {
			result <- err
			return
		}
		decrypt, err := ctrStream(raw[8:40], raw[40:56])
		if err != nil {
			result <- err
			return
		}
		header := raw
		decrypt.XORKeyStream(header[:], header[:])
		var reverse [48]byte
		for i := range reverse {
			reverse[i] = raw[55-i]
		}
		encrypt, err := ctrStream(reverse[:32], reverse[32:])
		if err != nil {
			result <- err
			return
		}
		var upload [6]byte
		if _, err := io.ReadFull(server, upload[:]); err != nil {
			result <- err
			return
		}
		decrypt.XORKeyStream(upload[:], upload[:])
		if string(upload[:]) != "upload" {
			result <- io.ErrUnexpectedEOF
			return
		}
		reply := []byte("reply")
		encrypt.XORKeyStream(reply, reply)
		_, err = server.Write(reply)
		result <- err
	}()
	upload := []byte("upload")
	clientSend.XORKeyStream(upload, upload)
	if _, err := client.Write(upload); err != nil {
		t.Fatal(err)
	}
	reply := make([]byte, 5)
	if _, err := io.ReadFull(client, reply); err != nil {
		t.Fatal(err)
	}
	clientReceive.XORKeyStream(reply, reply)
	if string(reply) != "reply" {
		t.Fatalf("unexpected reply %q", reply)
	}
	if err := <-result; err != nil {
		t.Fatal(err)
	}
	client.Close()
	server.Close()
	select {
	case <-done:
	case <-time.After(5 * time.Second):
		t.Fatal("relay did not stop")
	}
}
