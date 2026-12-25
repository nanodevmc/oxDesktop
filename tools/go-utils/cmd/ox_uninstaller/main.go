package main

import (
	"fmt"
	"os"

	"github.com/nanodevmc/oxdesktop/tools/go-utils/installer"
)

func main() {
	command, err := installer.ParseCommand(os.Args[1:], installer.ExecutableRoot())
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(2)
	}
	if command.Help {
		fmt.Println(installer.Usage())
		return
	}
	if !command.Silent && !installer.ConfirmUninstall() {
		os.Exit(1)
	}
	if err := installer.Uninstall(command.Root); err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
}
