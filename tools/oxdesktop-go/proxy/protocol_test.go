package proxy

import (
	"bytes"
	"crypto/cipher"
	"encoding/binary"
	"testing"
)

func clientPrefix(t *testing.T, secret []byte, transport Transport, dc int16) ([64]byte, cipher.Stream, cipher.Stream) {
	t.Helper()
	var raw [64]byte
	for i := range raw {
		raw[i] = byte(i*37 + 11)
	}
	send, err := derivedStream(raw[8:40], raw[40:56], secret)
	if err != nil {
		t.Fatal(err)
	}
	var reverse [48]byte
	for i := range reverse {
		reverse[i] = raw[55-i]
	}
	receive, err := derivedStream(reverse[:32], reverse[32:], secret)
	if err != nil {
		t.Fatal(err)
	}
	tag, _ := transport.tag()
	copy(raw[56:60], tag[:])
	binary.LittleEndian.PutUint16(raw[60:62], uint16(dc))
	encrypted := raw
	send.XORKeyStream(encrypted[:], encrypted[:])
	copy(raw[56:], encrypted[56:])
	return raw, send, receive
}

func TestClientHandshake(t *testing.T) {
	secret := bytes.Repeat([]byte{0x5a}, 16)
	for _, transport := range []Transport{Abridged, Intermediate, PaddedIntermediate} {
		for _, dc := range []int16{2, -4, 5} {
			raw, send, receive := clientPrefix(t, secret, transport, dc)
			parsed, err := ParseClientHandshake(raw, secret)
			if err != nil {
				t.Fatal(err)
			}
			if parsed.Transport != transport || parsed.DCIndex != dc || parsed.Media != (dc < 0) {
				t.Fatalf("bad handshake: %+v", parsed)
			}
			upload := []byte("client payload")
			send.XORKeyStream(upload, upload)
			parsed.DecryptFromClient.XORKeyStream(upload, upload)
			if string(upload) != "client payload" {
				t.Fatal("upload cipher mismatch")
			}
			download := []byte("server response")
			parsed.EncryptToClient.XORKeyStream(download, download)
			receive.XORKeyStream(download, download)
			if string(download) != "server response" {
				t.Fatal("download cipher mismatch")
			}
			if _, err := ParseClientHandshake(raw, bytes.Repeat([]byte{1}, 15)); err == nil {
				t.Fatal("accepted invalid secret length")
			}
			if _, err := ParseClientHandshake(raw, bytes.Repeat([]byte{1}, 16)); err == nil {
				t.Fatal("accepted wrong secret")
			}
		}
	}
}

func TestRelayHandshake(t *testing.T) {
	for _, transport := range []Transport{Abridged, Intermediate, PaddedIntermediate} {
		relay, err := GenerateRelayHandshake(transport, -4)
		if err != nil {
			t.Fatal(err)
		}
		stream, err := ctrStream(relay.Bytes[8:40], relay.Bytes[40:56])
		if err != nil {
			t.Fatal(err)
		}
		clear := relay.Bytes
		stream.XORKeyStream(clear[:], clear[:])
		tag, _ := transport.tag()
		if !bytes.Equal(clear[56:60], tag[:]) || int16(binary.LittleEndian.Uint16(clear[60:62])) != -4 {
			t.Fatal("invalid relay header")
		}
	}
	if _, err := GenerateRelayHandshake(Transport(255), 1); err == nil {
		t.Fatal("accepted invalid transport")
	}
}

func TestSplitter(t *testing.T) {
	for _, transport := range []Transport{Intermediate, PaddedIntermediate} {
		s := NewMsgSplitter(transport)
		data := []byte{3, 0, 0, 128, 'a', 'b', 'c', 1, 0, 0, 0, 'd'}
		encrypted := bytes.Repeat([]byte{0x77}, len(data))
		var frames [][]byte
		for i := range data {
			frames = append(frames, s.Split(encrypted[i:i+1], data[i:i+1])...)
		}
		if len(frames) != 2 || !bytes.Equal(bytes.Join(frames, nil), encrypted) {
			t.Fatalf("bad frames: %v", frames)
		}
		if len(s.Flush()) != 0 {
			t.Fatal("unexpected tail")
		}
	}
	s := NewMsgSplitter(Abridged)
	if got := s.Split([]byte("abc"), []byte{0x7f, 1, 0}); len(got) != 0 {
		t.Fatal("partial header emitted")
	}
	if got := s.Flush(); len(got) != 1 || string(got[0]) != "abc" {
		t.Fatal("lost partial tail")
	}
	if len(s.Flush()) != 0 {
		t.Fatal("duplicate tail")
	}
}

func TestInvalidFrameForwardsWithoutLoss(t *testing.T) {
	s := NewMsgSplitter(Intermediate)
	got := s.Split([]byte("abcdef"), []byte{0, 0, 0, 0, 1, 2})
	if len(got) != 1 || string(got[0]) != "abcdef" {
		t.Fatal("lost invalid frame")
	}
	got = s.Split([]byte("tail"), []byte("tail"))
	if len(got) != 1 || string(got[0]) != "tail" {
		t.Fatal("lost disabled stream")
	}
}

func FuzzSplitter(f *testing.F) {
	f.Add([]byte{3, 0, 0, 0, 1, 2, 3})
	f.Add([]byte{255, 255, 255, 255})
	f.Fuzz(func(t *testing.T, data []byte) {
		if len(data) > maxPacketLength+8 {
			t.Skip()
		}
		for _, transport := range []Transport{Abridged, Intermediate, PaddedIntermediate} {
			s := NewMsgSplitter(transport)
			frames := s.Split(data, data)
			frames = append(frames, s.Flush()...)
			if !bytes.Equal(bytes.Join(frames, nil), data) {
				t.Fatal("stream bytes lost")
			}
		}
	})
}
