package installer

import (
	"errors"
	"os/exec"
	"path/filepath"
	"syscall"
	"time"
)

func WaitForProcess(pid int) error {
	for {
		err := syscall.Kill(pid, 0)
		if errors.Is(err, syscall.ESRCH) {
			return nil
		}
		if err != nil {
			return err
		}
		time.Sleep(200 * time.Millisecond)
	}
}

func Launch(root string) error {
	return exec.Command(filepath.Join(root, "oxDesktop.AppImage")).Start()
}

func removeUninstallerAfterExit(root string) error {
	return nil
}
