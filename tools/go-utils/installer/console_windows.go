//go:build windows

package installer

import (
	"os/exec"
	"syscall"
)

// Background tools must not create a console window in the GUI installer.
func hideConsole(cmd *exec.Cmd) {
	cmd.SysProcAttr = &syscall.SysProcAttr{HideWindow: true, CreationFlags: 0x08000000}
}
