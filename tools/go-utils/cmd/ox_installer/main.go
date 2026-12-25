package main

import (
	"fmt"
	"os"

	"github.com/nanodevmc/oxDesktop/tools/go-utils/bundle"
	"github.com/nanodevmc/oxDesktop/tools/go-utils/installer"
)

func main() {
	command, err := installer.ParseCommand(os.Args[1:], installer.DefaultRoot())
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(2)
	}
	if command.Help {
		fmt.Println(installer.Usage())
		return
	}
	archive, err := bundle.Open()
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
	if !command.Silent && !command.Verify && !command.Repair && !command.Uninstall {
		os.Exit(installer.RunUI(archive, command))
	}
	os.Exit(installer.RunTerminal(archive, command))
}
