package proxy

import (
	"context"
	"os"
	"os/exec"
	"testing"
	"time"
)

func TestWatchParent(t *testing.T) {
	if os.Getenv("OX_TEST_PARENT") == "1" {
		time.Sleep(100 * time.Millisecond)
		return
	}
	cmd := exec.Command(os.Args[0], "-test.run=^TestWatchParent$")
	cmd.Env = append(os.Environ(), "OX_TEST_PARENT=1")
	if err := cmd.Start(); err != nil {
		t.Fatal(err)
	}
	ctx, cancel := context.WithTimeout(context.Background(), 6*time.Second)
	defer cancel()
	watchParent(ctx, uint32(cmd.Process.Pid), cancel)
	if err := cmd.Wait(); err != nil {
		t.Fatal(err)
	}
	select {
	case <-ctx.Done():
		if ctx.Err() != context.Canceled {
			t.Fatal("watchdog timed out")
		}
	case <-time.After(5 * time.Second):
		t.Fatal("watchdog did not detect parent exit")
	}
}
