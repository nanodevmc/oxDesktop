package process

import (
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
)

func RemoveUninstallerAfterExit(root string) error {
	quote := func(s string) string { return "'" + strings.ReplaceAll(s, "'", "''") + "'" }
	script := fmt.Sprintf(
		"Wait-Process -Id %d -ErrorAction SilentlyContinue; Remove-Item -LiteralPath %s -Force -ErrorAction SilentlyContinue; try { [IO.Directory]::Delete(%s) } catch {}",
		os.Getpid(), quote(filepath.Join(root, "uninstall.exe")), quote(root))
	cmd := exec.Command("powershell.exe", "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden", "-Command", script)
	HideConsole(cmd)
	return cmd.Start()
}
