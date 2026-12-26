//go:build windows

package installer

import (
	"bytes"
	_ "embed"
	"image/png"
	"runtime"
	"unsafe"
)

// Brand marks are embedded as transparent masks for the native menu.
// See assets/brands/README.md for their sources and licenses.
//go:embed assets/brands/github.png
var githubMark []byte

//go:embed assets/brands/telegram.png
var telegramMark []byte

type bitmapHeader struct {
	size                        uint32
	width, height               int32
	planes, bits                uint16
	compression, imageSize      uint32
	xPixels, yPixels            int32
	colorsUsed, colorsImportant uint32
}

func (s *dialogState) brandMenuIcon(menu uintptr, position int, mark []byte) func() {
	img, err := png.Decode(bytes.NewReader(mark))
	if err != nil {
		return func() {}
	}
	screen := uiCall("GetDC", 0)
	if screen == 0 {
		return func() {}
	}
	defer uiCall("ReleaseDC", 0, screen)
	size, glyph := s.scale(20), s.scale(16)
	bitmap := canvasCall(canvasGDI, "CreateCompatibleBitmap", screen, uintptr(size), uintptr(size))
	if bitmap == 0 {
		return func() {}
	}
	bg, fg := uiCall("GetSysColor", 4), uiCall("GetSysColor", 7)
	pixels := make([]byte, size*size*4)
	pad := (size - glyph) / 2
	bounds := img.Bounds()
	// Average the source alpha over each destination pixel for clean edges.
	for y := 0; y < size; y++ {
		for x := 0; x < size; x++ {
			alpha := 0.0
			if x >= pad && x < pad+glyph && y >= pad && y < pad+glyph {
				x0, x1 := (x-pad)*bounds.Dx()/glyph, (x-pad+1)*bounds.Dx()/glyph
				y0, y1 := (y-pad)*bounds.Dy()/glyph, (y-pad+1)*bounds.Dy()/glyph
				count := 0
				for sy := y0; sy < max(y0+1, y1); sy++ {
					for sx := x0; sx < max(x0+1, x1); sx++ {
						_, _, _, a := img.At(bounds.Min.X+sx, bounds.Min.Y+sy).RGBA()
						alpha += float64(a) / 65535
						count++
					}
				}
				alpha /= float64(count)
			}
			i := (y*size + x) * 4
			for channel := 0; channel < 3; channel++ {
				shift := uint(channel * 8)
				back, front := float64((bg>>shift)&255), float64((fg>>shift)&255)
				pixels[i+2-channel] = byte(back + (front-back)*alpha + 0.5)
			}
		}
	}
	header := bitmapHeader{size: 40, width: int32(size), height: -int32(size), planes: 1, bits: 32}
	ok := canvasCall(canvasGDI, "SetDIBits", screen, bitmap, 0, uintptr(size), uintptr(unsafe.Pointer(&pixels[0])), uintptr(unsafe.Pointer(&header)), 0)
	runtime.KeepAlive(pixels)
	if ok == 0 {
		canvasCall(canvasGDI, "DeleteObject", bitmap)
		return func() {}
	}
	uiCall("SetMenuItemBitmaps", menu, uintptr(position), 0x400, bitmap, bitmap)
	return func() { canvasCall(canvasGDI, "DeleteObject", bitmap) }
}
