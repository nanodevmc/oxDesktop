package main

import (
	"fmt"

	"github.com/nanodevmc/oxDesktop/tools/go-utils/bundle"
)

func main() {
	zr, err := bundle.Open()
	if err != nil {
		panic(err)
	}
	fmt.Println("bundle OK, files:", len(zr.File))
}