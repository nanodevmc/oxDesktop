package proxy

import (
	"bytes"
	"context"
	"crypto/rand"
	"encoding/binary"
	"fmt"
	"io"
	"net"
	"os"
	"strconv"
	"testing"
	"time"
)

// This opt-in test sends an unauthenticated req_pq_multi through the local
// proxy. A matching resPQ proves that both directions reached Telegram.
func TestLiveTelegramThroughProxy(t *testing.T) {
	if os.Getenv("OXWSPROXY_LIVE_TEST") != "1" {
		t.Skip("set OXWSPROXY_LIVE_TEST=1 to test real Telegram connections")
	}
	listener, err := net.Listen("tcp4", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	port := listener.Addr().(*net.TCPAddr).Port
	listener.Close()
	secret := make([]byte, 16)
	if _, err := rand.Read(secret); err != nil {
		t.Fatal(err)
	}
	ctx, cancel := context.WithCancel(context.Background())
	done := make(chan error, 1)
	go func() { done <- Serve(ctx, Config{Port: uint16(port), Secret: secret}) }()
	defer func() {
		cancel()
		if err := <-done; err != nil {
			t.Errorf("proxy: %v", err)
		}
	}()
	address := net.JoinHostPort("127.0.0.1", strconv.Itoa(port))
	for i := 0; ; i++ {
		conn, err := net.DialTimeout("tcp4", address, 100*time.Millisecond)
		if err == nil {
			conn.Close()
			break
		}
		if i >= 50 {
			t.Fatalf("proxy did not start: %v", err)
		}
		time.Sleep(20 * time.Millisecond)
	}
	for dc := int16(1); dc <= 5; dc++ {
		for attempt := 1; attempt <= 2; attempt++ {
			t.Run(fmt.Sprintf("DC%d/attempt%d", dc, attempt), func(t *testing.T) {
				conn, err := net.DialTimeout("tcp4", address, 2*time.Second)
				if err != nil {
					t.Fatal(err)
				}
				defer conn.Close()
				conn.SetDeadline(time.Now().Add(25 * time.Second))
				header, send, receive := clientPrefix(t, secret, Intermediate, dc)
				if err := writeAll(conn, header[:]); err != nil {
					t.Fatal(err)
				}
				var nonce [16]byte
				if _, err := rand.Read(nonce[:]); err != nil {
					t.Fatal(err)
				}
				// Intermediate framing, unencrypted MTProto envelope, req_pq_multi.
				packet := make([]byte, 4+20+20)
				binary.LittleEndian.PutUint32(packet[0:4], 40)
				binary.LittleEndian.PutUint64(packet[12:20], uint64(time.Now().Unix())<<32)
				binary.LittleEndian.PutUint32(packet[20:24], 20)
				binary.LittleEndian.PutUint32(packet[24:28], 0xbe7e8ef1)
				copy(packet[28:], nonce[:])
				send.XORKeyStream(packet, packet)
				if err := writeAll(conn, packet); err != nil {
					t.Fatal(err)
				}
				var size [4]byte
				if _, err := io.ReadFull(conn, size[:]); err != nil {
					t.Fatalf("response length: %v", err)
				}
				receive.XORKeyStream(size[:], size[:])
				n := binary.LittleEndian.Uint32(size[:]) & 0x7fffffff
				if n < 40 || n > 1024*1024 {
					t.Fatalf("invalid response size %d", n)
				}
				response := make([]byte, n)
				if _, err := io.ReadFull(conn, response); err != nil {
					t.Fatal(err)
				}
				receive.XORKeyStream(response, response)
				if binary.LittleEndian.Uint64(response[:8]) != 0 ||
					binary.LittleEndian.Uint32(response[20:24]) != 0x05162463 ||
					!bytes.Equal(response[24:40], nonce[:]) {
					t.Fatalf("unexpected Telegram response")
				}
				t.Log("verified resPQ from Telegram")
			})
		}
	}
}
