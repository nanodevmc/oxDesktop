package proxy

import (
	"context"
	"errors"
	"io"
	"net"
	"sync/atomic"
	"time"

	"github.com/gorilla/websocket"
)

const (
	relayBufferSize  = 64 * 1024
	pingInterval     = 25 * time.Second
	pingTimeout      = 5 * time.Second
	halfCloseTimeout = 10 * time.Second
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

func relay(client net.Conn, handshake *ClientHandshake, backend *Backend, router *Router, logger *Logger) {
	defer backend.Close()
	defer client.Close()
	init, err := GenerateRelayHandshake(handshake.Transport, handshake.DCIndex)
	if err != nil {
		logger.Warn("relay handshake: %v", err)
		return
	}
	if backend.TCP != nil {
		err = writeAll(backend.TCP, init.Bytes[:])
	} else {
		err = backend.WS.WriteMessage(websocket.BinaryMessage, init.Bytes[:])
	}
	if err != nil {
		logger.Warn("relay handshake write: %v", err)
		return
	}

	ctx, cancel := context.WithCancel(context.Background())
	defer cancel()
	type result struct {
		upload, eof bool
		err         error
	}
	results := make(chan result, 2)
	var up, down atomic.Uint64
	go func() {
		buf := make([]byte, relayBufferSize)
		var splitter *MsgSplitter
		if backend.WS != nil {
			splitter = NewMsgSplitter(handshake.Transport)
		}
		send := func(data []byte) error {
			if backend.TCP != nil {
				return writeAll(backend.TCP, data)
			}
			return backend.WS.WriteMessage(websocket.BinaryMessage, data)
		}
		for {
			n, err := client.Read(buf)
			if n > 0 {
				clear := append([]byte(nil), buf[:n]...)
				handshake.DecryptFromClient.XORKeyStream(clear, clear)
				encrypted := append([]byte(nil), clear...)
				init.EncryptToServer.XORKeyStream(encrypted, encrypted)
				parts := [][]byte{encrypted}
				if splitter != nil {
					parts = splitter.Split(encrypted, clear)
				}
				for _, part := range parts {
					if e := send(part); e != nil {
						results <- result{upload: true, err: e}
						return
					}
				}
				up.Add(uint64(n))
			}
			if err != nil {
				eof := errors.Is(err, io.EOF)
				if eof && splitter != nil {
					for _, part := range splitter.Flush() {
						if e := send(part); e != nil {
							results <- result{upload: true, err: e}
							return
						}
					}
				}
				if eof && backend.TCP != nil {
					if tcp, ok := backend.TCP.(interface{ CloseWrite() error }); ok {
						if e := tcp.CloseWrite(); e != nil {
							results <- result{upload: true, err: e}
							return
						}
					}
				}
				results <- result{upload: true, eof: eof, err: err}
				return
			}
		}
	}()
	go func() {
		deliver := func(data []byte) error {
			down.Add(uint64(len(data)))
			init.DecryptFromServer.XORKeyStream(data, data)
			handshake.EncryptToClient.XORKeyStream(data, data)
			return writeAll(client, data)
		}
		if backend.TCP != nil {
			buf := make([]byte, relayBufferSize)
			for {
				n, err := backend.TCP.Read(buf)
				if n > 0 {
					if e := deliver(buf[:n]); e != nil {
						results <- result{err: e}
						return
					}
				}
				if err != nil {
					results <- result{eof: errors.Is(err, io.EOF), err: err}
					return
				}
			}
		}
		for {
			kind, data, err := backend.WS.ReadMessage()
			if err != nil {
				results <- result{err: err}
				return
			}
			if kind == websocket.BinaryMessage {
				if err := deliver(data); err != nil {
					results <- result{err: err}
					return
				}
			}
		}
	}()
	if backend.WS != nil {
		go func() {
			ticker := time.NewTicker(pingInterval)
			defer ticker.Stop()
			for {
				select {
				case <-ctx.Done():
					return
				case <-ticker.C:
					if backend.WS.WriteControl(websocket.PingMessage, nil, time.Now().Add(pingTimeout)) != nil {
						client.Close()
						backend.Close()
						return
					}
				}
			}
		}()
	}
	first := <-results
	if first.upload && first.eof {
		timer := time.NewTimer(halfCloseTimeout)
		select {
		case <-results:
		case <-timer.C:
		}
		timer.Stop()
	} else if !first.upload && backend.TCPAddress != "" && up.Load() > 0 && down.Load() == 0 {
		router.markDead(backend.TCPAddress)
		logger.Warn("%s closed without a reply; paused for 10 minutes", backend.TCPAddress)
	}
	logger.Info("DC index %d stream closed (%d bytes up, %d bytes down)", handshake.DCIndex, up.Load(), down.Load())
}
