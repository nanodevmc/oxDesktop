package main

import (
	"fmt"
	"os"

	"github.com/nanodevmc/oxDesktop/tools/go-utils/installer/core"
	"github.com/nanodevmc/oxDesktop/tools/go-utils/installer/platform"
	"github.com/nanodevmc/oxDesktop/tools/go-utils/installer/ui"
)

func main() {
	command, err := core.ParseCommand(os.Args[1:], core.ExecutableRoot())
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(2)
	}
	if command.Help {
		fmt.Println(core.Usage())
		return
	}
	if !command.Silent && !ui.ConfirmUninstall() {
		os.Exit(1)
	}
	if err := platform.Uninstall(command.Root); err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
}
