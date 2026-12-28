//go:build windows

package process

import (
	"os/exec"
	"syscall"
)

// Background tools must not create a console window in the GUI installer.
func HideConsole(cmd *exec.Cmd) {
	cmd.SysProcAttr = &syscall.SysProcAttr{HideWindow: true, CreationFlags: 0x08000000}
}
