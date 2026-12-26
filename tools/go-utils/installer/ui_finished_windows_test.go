//go:build windows

package installer

import (
	"testing"
	"time"
)

// Exercise the actual Win32 drawing calls used after an update.
func TestFinishedPageDrawing(t *testing.T) {
	initCanvas()
	screen := uiCall("GetDC", 0)
	if screen == 0 {
		t.Skip("no desktop device context")
	}
	defer uiCall("ReleaseDC", 0, screen)
	dc := canvasCall(canvasGDI, "CreateCompatibleDC", screen)
	if dc == 0 {
		t.Fatal("cannot create drawing context")
	}
	defer canvasCall(canvasGDI, "DeleteDC", dc)
	bitmap := canvasCall(canvasGDI, "CreateCompatibleBitmap", screen, canvasWidth, finishedHeight)
	if bitmap == 0 {
		t.Fatal("cannot create bitmap")
	}
	defer canvasCall(canvasGDI, "DeleteObject", bitmap)
	previous := canvasCall(canvasGDI, "SelectObject", dc, bitmap)
	defer canvasCall(canvasGDI, "SelectObject", dc, previous)
	saved := old_ver
	old_ver = "v7.5.4"
	defer func() { old_ver = saved }()
	state := dialogState{dpi: baseDPI, locale: GetLocale("en"), newVersion: "v7.5.5", action: "update", flipStart: time.Now()}
	state.paintFinished(dc)
	state.paintFlip(dc, uiRect{right: canvasWidth, bottom: finishedHeight})
}
