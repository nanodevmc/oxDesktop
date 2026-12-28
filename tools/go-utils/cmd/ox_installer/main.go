package main

import (
	"fmt"
	"os"
	"path/filepath"
	"runtime/debug"
	"time"

	"github.com/nanodevmc/oxDesktop/tools/go-utils/bundle"
	"github.com/nanodevmc/oxDesktop/tools/go-utils/installer/core"
	"github.com/nanodevmc/oxDesktop/tools/go-utils/installer/platform"
	"github.com/nanodevmc/oxDesktop/tools/go-utils/installer/ui"
)

// Keep fatal Go runtime reports even when the installer has no console.
func openCrashLog() *os.File {
	cache, err := os.UserCacheDir()
	if err != nil {
		return nil
	}
	dir := filepath.Join(cache, "oxDesktop", "installer")
	if os.MkdirAll(dir, 0700) != nil {
		return nil
	}
	file, err := os.OpenFile(filepath.Join(dir, "crash.log"), os.O_CREATE|os.O_WRONLY|os.O_APPEND, 0600)
	if err != nil {
		return nil
	}
	if err := debug.SetCrashOutput(file, debug.CrashOptions{}); err != nil {
		file.Close()
		return nil
	}
	fmt.Fprintln(file, "Installer started:", time.Now().Format(time.RFC3339))
	return file
}

func main() {
	if log := openCrashLog(); log != nil {
		defer log.Close()
	}
	command, err := core.ParseCommand(os.Args[1:], platform.DefaultRoot())
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(2)
	}
	if command.Help {
		fmt.Println(core.Usage())
		return
	}
	archive, err := bundle.Open()
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
	if !command.Silent && !command.Verify && !command.Repair && !command.Uninstall {
		os.Exit(ui.RunUI(archive, command))
	}
	os.Exit(core.RunTerminal(archive, command))
}
