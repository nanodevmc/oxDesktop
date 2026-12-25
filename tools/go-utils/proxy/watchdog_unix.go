//go:build !windows

package proxy

import (
	"context"
	"syscall"
	"time"
)

func watchParent(ctx context.Context, pid uint32, cancel context.CancelFunc) {
	if pid == 0 {
		return
	}
	go func() {
		ticker := time.NewTicker(2 * time.Second)
		defer ticker.Stop()
		for {
			select {
			case <-ctx.Done():
				return
			case <-ticker.C:
				if err := syscall.Kill(int(pid), 0); err == syscall.ESRCH {
					cancel()
					return
				}
			}
		}
	}()
}
