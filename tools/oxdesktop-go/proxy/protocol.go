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

type MsgSplitter struct {
	transport        Transport
	encrypted, plain []byte
	disabled         bool
}

func NewMsgSplitter(transport Transport) *MsgSplitter {
	return &MsgSplitter{transport: transport}
}

func (s *MsgSplitter) Split(encrypted, plain []byte) [][]byte {
	if len(encrypted) == 0 {
		return nil
	}
	if s.disabled {
		return [][]byte{append([]byte(nil), encrypted...)}
	}
	if len(encrypted) != len(plain) {
		s.disabled = true
		pending := append(s.encrypted, encrypted...)
		s.encrypted, s.plain = nil, nil
		return [][]byte{pending}
	}
	s.encrypted = append(s.encrypted, encrypted...)
	s.plain = append(s.plain, plain...)
	if len(s.encrypted) > maxPacketLength+4 {
		s.disabled = true
		pending := s.encrypted
		s.encrypted, s.plain = nil, nil
		return [][]byte{pending}
	}
	var frames [][]byte
	offset := 0
	for offset < len(s.plain) {
		header, size, invalid := s.frameLength(s.plain[offset:])
		if invalid {
			s.disabled = true
			frames = append(frames, append([]byte(nil), s.encrypted[offset:]...))
			offset = len(s.plain)
			break
		}
		if header == 0 || size > len(s.plain)-offset-header {
			break
		}
		end := offset + header + size
		frames = append(frames, append([]byte(nil), s.encrypted[offset:end]...))
		offset = end
	}
	s.encrypted = s.encrypted[offset:]
	s.plain = s.plain[offset:]
	return frames
}

func (s *MsgSplitter) frameLength(data []byte) (header, size int, invalid bool) {
	if s.transport == Abridged {
		if data[0] == 0x7f || data[0] == 0xff {
			if len(data) < 4 {
				return 0, 0, false
			}
			size = int(data[1]) | int(data[2])<<8 | int(data[3])<<16
			return 4, size * 4, size == 0 || size > maxPacketLength/4
		}
		size = int(data[0]&0x7f) * 4
		return 1, size, size == 0
	}
	if s.transport != Intermediate && s.transport != PaddedIntermediate {
		return 0, 0, true
	}
	if len(data) < 4 {
		return 0, 0, false
	}
	size = int(binary.LittleEndian.Uint32(data[:4]) & 0x7fffffff)
	return 4, size, size == 0 || size > maxPacketLength
}

func (s *MsgSplitter) Flush() [][]byte {
	if len(s.encrypted) == 0 {
		return nil
	}
	pending := s.encrypted
	s.encrypted, s.plain = nil, nil
	return [][]byte{pending}
}
