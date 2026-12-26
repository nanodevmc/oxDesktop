package installer

import (
	"errors"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"strconv"
	"strings"
	"syscall"
	"time"

	"golang.org/x/sys/unix"
)

func processIdentity(pid int) (string, bool) {
	data, err := os.ReadFile("/proc/" + strconv.Itoa(pid) + "/stat")
	if err != nil {
		return "", false
	}
	end := strings.LastIndexByte(string(data), ')')
	if end < 0 {
		return "", false
	}
	fields := strings.Fields(string(data[end+1:]))
	if len(fields) <= 19 {
		return "", false
	}
	if fields[0] == "Z" {
		return "Z", true
	}
	return fields[19], true
}

func WaitForProcess(pid int) error {
	if pid <= 0 {
		return fmt.Errorf("invalid process ID: %d", pid)
	}
	identity, known := processIdentity(pid)
	if identity == "Z" {
		return nil
	}
	deadline := time.Now().Add(2 * time.Minute)
	for {
		err := syscall.Kill(pid, 0)
		if errors.Is(err, syscall.ESRCH) {
			return nil
		}
		if err != nil {
			return err
		}
		if known {
			current, running := processIdentity(pid)
			if !running || current != identity {
				return nil
			}
		}
		if time.Now().After(deadline) {
			return fmt.Errorf("timed out waiting for process %d", pid)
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

func availableSpace(root string) (uint64, error) {
	var stats unix.Statfs_t
	if err := unix.Statfs(root, &stats); err != nil {
		return 0, err
	}
	return stats.Bavail * uint64(stats.Bsize), nil
}
