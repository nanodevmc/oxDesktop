package proxy

import (
	"crypto/aes"
	"crypto/cipher"
	"crypto/rand"
	"crypto/sha256"
	"encoding/binary"
	"errors"
	"fmt"
)

type Transport byte

const (
	Abridged Transport = iota
	Intermediate
	PaddedIntermediate
	handshakeLength = 64
	maxPacketLength = 16 * 1024 * 1024
)

func (t Transport) tag() ([4]byte, bool) {
	switch t {
	case Abridged:
		return [4]byte{0xef, 0xef, 0xef, 0xef}, true
	case Intermediate:
		return [4]byte{0xee, 0xee, 0xee, 0xee}, true
	case PaddedIntermediate:
		return [4]byte{0xdd, 0xdd, 0xdd, 0xdd}, true
	}
	return [4]byte{}, false
}

func transportFor(tag [4]byte) (Transport, bool) {
	for _, transport := range []Transport{Abridged, Intermediate, PaddedIntermediate} {
		if value, _ := transport.tag(); value == tag {
			return transport, true
		}
	}
	return 0, false
}

func ctrStream(key, iv []byte) (cipher.Stream, error) {
	block, err := aes.NewCipher(key)
	if err != nil {
		return nil, err
	}
	if len(iv) != aes.BlockSize {
		return nil, errors.New("invalid CTR IV length")
	}
	return cipher.NewCTR(block, iv), nil
}

func derivedStream(key, iv, secret []byte) (cipher.Stream, error) {
	hash := sha256.New()
	hash.Write(key)
	hash.Write(secret)
	return ctrStream(hash.Sum(nil), iv)
}

type ClientHandshake struct {
	DCIndex           int16
	Media             bool
	Transport         Transport
	DecryptFromClient cipher.Stream
	EncryptToClient   cipher.Stream
}

func ParseClientHandshake(raw [handshakeLength]byte, secret []byte) (*ClientHandshake, error) {
	if len(secret) != 16 {
		return nil, errors.New("MTProto proxy secret must be exactly 16 bytes")
	}
	decrypt, err := derivedStream(raw[8:40], raw[40:56], secret)
	if err != nil {
		return nil, err
	}
	clear := raw
	decrypt.XORKeyStream(clear[:], clear[:])
	transport, ok := transportFor([4]byte(clear[56:60]))
	if !ok {
		return nil, fmt.Errorf("unsupported MTProto transport tag %x", clear[56:60])
	}
	reversed := make([]byte, 48)
	for i := range reversed {
		reversed[i] = raw[55-i]
	}
	encrypt, err := derivedStream(reversed[:32], reversed[32:], secret)
	if err != nil {
		return nil, err
	}
	dc := int16(binary.LittleEndian.Uint16(clear[60:62]))
	return &ClientHandshake{dc, dc < 0, transport, decrypt, encrypt}, nil
}

type RelayHandshake struct {
	Bytes             [handshakeLength]byte
	EncryptToServer   cipher.Stream
	DecryptFromServer cipher.Stream
}

func GenerateRelayHandshake(transport Transport, dc int16) (*RelayHandshake, error) {
	tag, ok := transport.tag()
	if !ok {
		return nil, errors.New("invalid MTProto transport")
	}
	var raw [handshakeLength]byte
	for {
		if _, err := rand.Read(raw[:]); err != nil {
			return nil, err
		}
		header := string(raw[:4])
		if raw[0] != 0xef && header != "HEAD" && header != "POST" && header != "GET " &&
			header != "\xee\xee\xee\xee" && header != "\xdd\xdd\xdd\xdd" &&
			header != "\x16\x03\x01\x02" && header != "OPTI" && [4]byte(raw[4:8]) != [4]byte{} {
			break
		}
	}
	encrypt, err := ctrStream(raw[8:40], raw[40:56])
	if err != nil {
		return nil, err
	}
	var reversed [48]byte
	for i := range reversed {
		reversed[i] = raw[55-i]
	}
	decrypt, err := ctrStream(reversed[:32], reversed[32:])
	if err != nil {
		return nil, err
	}
	stream := make([]byte, handshakeLength)
	encrypt.XORKeyStream(stream, stream)
	var tail [8]byte
	copy(tail[:4], tag[:])
	binary.LittleEndian.PutUint16(tail[4:6], uint16(dc))
	copy(tail[6:], raw[62:])
	for i := range tail {
		raw[56+i] = tail[i] ^ stream[56+i]
	}
	return &RelayHandshake{raw, encrypt, decrypt}, nil
}
