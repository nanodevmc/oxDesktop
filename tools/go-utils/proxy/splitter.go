package proxy

import "encoding/binary"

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
