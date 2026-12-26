package main

import (
	"fmt"
	"os"

	"github.com/nanodevmc/oxDesktop/tools/go-utils/internal/pack"
)

func main() {
	if len(os.Args) != 3 {
		fmt.Fprintln(os.Stderr, "usage: pack-installer SOURCE DESTINATION")
		os.Exit(2)
	}
	if err := pack.Pack(os.Args[1], os.Args[2]); err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
}
