package proxy

import (
	"context"
	"errors"
	"github.com/nanodevmc/oxDesktop/tools/go-utils/proxy/internal/settings"
	"io"
	"net"
	"sync/atomic"
	"time"

	"github.com/gorilla/websocket"
)

var (
	relayBufferSize  = defaults.RelayBufferBytes
	pingInterval     = settings.Milliseconds(defaults.PingIntervalMS)
	pingTimeout      = settings.Milliseconds(defaults.PingTimeoutMS)
	halfCloseTimeout = settings.Milliseconds(defaults.HalfCloseTimeoutMS)
)

func writeAll(w io.Writer, data []byte) error {
	for len(data) > 0 {
		n, err := w.Write(data)
		if err != nil {
			return err
		}
		if n == 0 {
			return io.ErrShortWrite
		}
		data = data[n:]
	}
	return nil
}

type relaySession struct {
	client          net.Conn
	backend         *Backend
	clientKeys      *ClientHandshake
	serverKeys      *RelayHandshake
	uploaded        atomic.Uint64
	downloaded      atomic.Uint64
	onFirstDownload func()
}

func (s *relaySession) send(data []byte) error {
	if s.backend.TCP != nil {
		return writeAll(s.backend.TCP, data)
	}
	return s.backend.WS.WriteMessage(websocket.BinaryMessage, data)
}

func (s *relaySession) upload() error {
	buffer := make([]byte, relayBufferSize)
	var splitter *MsgSplitter
	if s.backend.WS != nil {
		splitter = NewMsgSplitter(s.clientKeys.Transport)
	}
	for {
		n, err := s.client.Read(buffer)
		if n > 0 {
			clear := append([]byte(nil), buffer[:n]...)
			s.clientKeys.DecryptFromClient.XORKeyStream(clear, clear)
			encrypted := append([]byte(nil), clear...)
			s.serverKeys.EncryptToServer.XORKeyStream(encrypted, encrypted)
			parts := [][]byte{encrypted}
			if splitter != nil {
				parts = splitter.Split(encrypted, clear)
			}
			for _, part := range parts {
				if err := s.send(part); err != nil {
					return err
				}
			}
			s.uploaded.Add(uint64(n))
		}
		if err == nil {
			continue
		}
		if errors.Is(err, io.EOF) {
			if splitter != nil {
				for _, part := range splitter.Flush() {
					if err := s.send(part); err != nil {
						return err
					}
				}
			}
			if tcp, ok := s.backend.TCP.(interface{ CloseWrite() error }); ok {
				if err := tcp.CloseWrite(); err != nil {
					return err
				}
			}
		}
		return err
	}
}

func (s *relaySession) deliver(data []byte) error {
	if len(data) > 0 && s.onFirstDownload != nil {
		s.onFirstDownload()
		s.onFirstDownload = nil
	}
	s.serverKeys.DecryptFromServer.XORKeyStream(data, data)
	s.clientKeys.EncryptToClient.XORKeyStream(data, data)
	if err := writeAll(s.client, data); err != nil {
		return err
	}
	s.downloaded.Add(uint64(len(data)))
	return nil
}

func (s *relaySession) download() error {
	if s.backend.TCP != nil {
		buffer := make([]byte, relayBufferSize)
		for {
			n, err := s.backend.TCP.Read(buffer)
			if n > 0 {
				if err := s.deliver(buffer[:n]); err != nil {
					return err
				}
			}
			if err != nil {
				return err
			}
		}
	}
	for {
		kind, data, err := s.backend.WS.ReadMessage()
		if err != nil {
			return err
		}
		if kind == websocket.BinaryMessage {
			if err := s.deliver(data); err != nil {
				return err
			}
		}
	}
}

func (s *relaySession) ping(ctx context.Context) {
	ticker := time.NewTicker(pingInterval)
	defer ticker.Stop()
	for {
		select {
		case <-ctx.Done():
			return
		case <-ticker.C:
			if s.backend.WS.WriteControl(websocket.PingMessage, nil, time.Now().Add(pingTimeout)) != nil {
				s.client.Close()
				s.backend.Close()
				return
			}
		}
	}
}

func relay(client net.Conn, handshake *ClientHandshake, backend *Backend, router *Router, logger *Logger) {
	defer backend.Close()
	defer client.Close()
	keys, err := GenerateRelayHandshake(handshake.Transport, handshake.DCIndex)
	if err != nil {
		logger.Warn("relay handshake: %v", err)
		return
	}
	session := &relaySession{client: client, backend: backend, clientKeys: handshake, serverKeys: keys}
	if backend.TCP != nil {
		session.onFirstDownload = func() { router.remember(backend.key, backend.attempt) }
	}
	if err := session.send(keys.Bytes[:]); err != nil {
		logger.Warn("relay handshake write: %v", err)
		return
	}

	type result struct {
		upload bool
		err    error
	}
	results := make(chan result, 2)
	if backend.WS != nil {
		_ = backend.WS.SetReadDeadline(time.Now().Add(pingInterval + pingTimeout))
		backend.WS.SetPongHandler(func(string) error {
			return backend.WS.SetReadDeadline(time.Now().Add(pingInterval + pingTimeout))
		})
	}
	go func() { results <- result{upload: true, err: session.upload()} }()
	go func() { results <- result{err: session.download()} }()
	ctx, cancel := context.WithCancel(context.Background())
	defer cancel()
	if backend.WS != nil {
		go session.ping(ctx)
	}
	first := <-results
	remaining := 1
	if first.upload && errors.Is(first.err, io.EOF) {
		timer := time.NewTimer(halfCloseTimeout)
		select {
		case <-results:
			remaining--
		case <-timer.C:
			if backend.TCPAddress != "" && session.uploaded.Load() > 0 && session.downloaded.Load() == 0 {
				router.markUnresponsive(backend.TCPAddress)
				logger.Warn("%s did not reply before half-close timeout; temporarily paused", backend.TCPAddress)
			}
		}
		timer.Stop()
	} else if !first.upload && backend.TCPAddress != "" && session.uploaded.Load() > 0 && session.downloaded.Load() == 0 {
		router.markDead(backend.TCPAddress)
		logger.Warn("%s closed without a reply; paused for 10 minutes", backend.TCPAddress)
	}
	cancel()
	client.Close()
	backend.Close()
	for ; remaining > 0; remaining-- {
		<-results
	}
	direction := "server"
	if first.upload {
		direction = "client"
	}
	logger.Info("DC index %d stream closed (%s ended first, %d bytes up, %d bytes down, error: %v)", handshake.DCIndex, direction, session.uploaded.Load(), session.downloaded.Load(), first.err)
}
