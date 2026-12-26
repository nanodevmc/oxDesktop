package installer

import (
	"testing"
	"unsafe"
)

func TestCanvasLogoAndScale(t *testing.T) {
	initCanvas()
	if plusLogo == 0 {
		t.Fatal("embedded installer logo could not be decoded by GDI+")
	}
	var width, height uint32
	if canvasCall(canvasPlus, "GdipGetImageWidth", plusLogo, uintptr(unsafe.Pointer(&width))) != 0 ||
		canvasCall(canvasPlus, "GdipGetImageHeight", plusLogo, uintptr(unsafe.Pointer(&height))) != 0 ||
		width == 0 || height == 0 {
		t.Fatal("invalid installer logo dimensions")
	}
	for _, dpi := range []int{96, 120, 144, 192} {
		state := dialogState{dpi: dpi}
		for id, rect := range welcomeControls {
			r := state.rect(rect)
			if r.left < 0 || r.top < 0 || r.right > int32(state.scale(canvasWidth)) ||
				r.bottom > int32(state.scale(welcomeHeight)) || r.left >= r.right || r.top >= r.bottom {
				t.Errorf("control %d is outside the canvas at %d DPI", id, dpi)
			}
		}
	}
}
