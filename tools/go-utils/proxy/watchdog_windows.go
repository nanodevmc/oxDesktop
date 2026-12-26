package proxy

import (
	"context"
	"golang.org/x/sys/windows"
)

func watchParent(ctx context.Context, pid uint32, cancel context.CancelFunc) {
	if pid == 0 {
		return
	}
	handle, err := windows.OpenProcess(windows.SYNCHRONIZE, false, pid)
	if err != nil {
		cancel()
		return
	}
	go func() {
		defer windows.CloseHandle(handle)
		for ctx.Err() == nil {
			result, err := windows.WaitForSingleObject(handle, 2000)
			if err != nil {
				cancel()
				return
			}
			if result == windows.WAIT_OBJECT_0 {
				cancel()
				return
			}
		}
	}()
}
