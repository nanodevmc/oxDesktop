//go:build !windows

package process

import "os/exec"

func HideConsole(cmd *exec.Cmd) {}
