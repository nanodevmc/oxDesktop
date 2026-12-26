//go:build !windows

package installer

import "os/exec"

func hideConsole(cmd *exec.Cmd) {}
