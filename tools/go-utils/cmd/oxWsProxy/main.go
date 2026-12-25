package main

import (
	"context"
	"fmt"
	"os"
	"os/signal"

	"github.com/nanodevmc/oxDesktop/tools/go-utils/proxy"
)

func main() {
	config, err := proxy.ParseConfig(os.Args[1:])
	if err == nil {
		ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt)
		defer stop()
		err = proxy.Serve(ctx, config)
	}
	if err != nil {
		fmt.Fprintln(os.Stderr, "oxWsProxy:", err)
		os.Exit(1)
	}
}
