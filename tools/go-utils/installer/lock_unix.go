//go:build linux || darwin || freebsd || openbsd || netbsd || dragonfly

package installer

import (
	"fmt"
	"os"
	"syscall"
)

func acquireInstallationLock(root string) (func(), error) {
	dir, err := os.Open(root)
	if err != nil {
		return nil, err
	}
	if err := syscall.Flock(int(dir.Fd()), syscall.LOCK_EX|syscall.LOCK_NB); err != nil {
		dir.Close()
		return nil, fmt.Errorf("installation is already locked: %w", err)
	}
	return func() { dir.Close() }, nil
}
