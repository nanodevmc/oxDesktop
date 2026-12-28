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
)

// MTProto obfuscated transport header layout, in bytes.
const (
	handshakeLength   = 64
	keyStart          = 8
	keyEnd            = 40
	ivEnd             = 56
	tagEnd            = 60
	dcEnd             = 62
	keyMaterialLength = ivEnd - keyStart
	maxPacketLength   = 16 * 1024 * 1024
	proxySecretLength = 16
)

func (t Transport) tag() ([4]byte, bool) {
	switch t {
	case Abridged:
		return [4]byte{0xef, 0xef, 0xef, 0xef}, true
	case Intermediate:
		return [4]byte{0xee, 0xee, 0xee, 0xee}, true
	case PaddedIntermediate:
		return [4]byte{0xdd, 0xdd, 0xdd, 0xdd}, true
	default:
		return [4]byte{}, false
	}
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

// Reverse the key and IV region for the opposite direction.
func reverseKeyMaterial(raw [handshakeLength]byte) [keyMaterialLength]byte {
	var reversed [keyMaterialLength]byte
	for i := range reversed {
		reversed[i] = raw[ivEnd-1-i]
	}
	return reversed
}

type ClientHandshake struct {
	DCIndex           int16
	Media             bool
	Transport         Transport
	DecryptFromClient cipher.Stream
	EncryptToClient   cipher.Stream
}

func ParseClientHandshake(raw [handshakeLength]byte, secret []byte) (*ClientHandshake, error) {
	if len(secret) != proxySecretLength {
		return nil, errors.New("MTProto proxy secret must be exactly 16 bytes")
	}
	decrypt, err := derivedStream(raw[keyStart:keyEnd], raw[keyEnd:ivEnd], secret)
	if err != nil {
		return nil, err
	}
	clear := raw
	decrypt.XORKeyStream(clear[:], clear[:])
	transport, ok := transportFor([4]byte(clear[ivEnd:tagEnd]))
	if !ok {
		return nil, fmt.Errorf("unsupported MTProto transport tag %x", clear[ivEnd:tagEnd])
	}
	reversed := reverseKeyMaterial(raw)
	encrypt, err := derivedStream(reversed[:keyEnd-keyStart], reversed[keyEnd-keyStart:], secret)
	if err != nil {
		return nil, err
	}
	dc := int16(binary.LittleEndian.Uint16(clear[tagEnd:dcEnd]))
	return &ClientHandshake{
		DCIndex: dc, Media: dc < 0, Transport: transport,
		DecryptFromClient: decrypt, EncryptToClient: encrypt,
	}, nil
}

type RelayHandshake struct {
	Bytes             [handshakeLength]byte
	EncryptToServer   cipher.Stream
	DecryptFromServer cipher.Stream
}

func randomHeader() ([handshakeLength]byte, error) {
	var raw [handshakeLength]byte
	for {
		if _, err := rand.Read(raw[:]); err != nil {
			return raw, err
		}
		if raw[0] == 0xef || [4]byte(raw[4:keyStart]) == [4]byte{} {
			continue
		}
		switch string(raw[:4]) {
		case "HEAD", "POST", "GET ", "OPTI", "\xee\xee\xee\xee", "\xdd\xdd\xdd\xdd", "\x16\x03\x01\x02":
			continue
		}
		return raw, nil
	}
}

func GenerateRelayHandshake(transport Transport, dc int16) (*RelayHandshake, error) {
	tag, ok := transport.tag()
	if !ok {
		return nil, errors.New("invalid MTProto transport")
	}
	raw, err := randomHeader()
	if err != nil {
		return nil, err
	}
	encrypt, err := ctrStream(raw[keyStart:keyEnd], raw[keyEnd:ivEnd])
	if err != nil {
		return nil, err
	}
	reversed := reverseKeyMaterial(raw)
	decrypt, err := ctrStream(reversed[:keyEnd-keyStart], reversed[keyEnd-keyStart:])
	if err != nil {
		return nil, err
	}
	// Advance the outgoing stream through the entire header.
	var stream [handshakeLength]byte
	encrypt.XORKeyStream(stream[:], stream[:])
	var tail [handshakeLength - ivEnd]byte
	copy(tail[:], tag[:])
	binary.LittleEndian.PutUint16(tail[tagEnd-ivEnd:dcEnd-ivEnd], uint16(dc))
	copy(tail[dcEnd-ivEnd:], raw[dcEnd:])
	for i := range tail {
		raw[ivEnd+i] = tail[i] ^ stream[ivEnd+i]
	}
	return &RelayHandshake{Bytes: raw, EncryptToServer: encrypt, DecryptFromServer: decrypt}, nil
}
