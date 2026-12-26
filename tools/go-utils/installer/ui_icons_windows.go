//go:build windows

package installer

import (
	"runtime"
	"unsafe"
)

// Segoe MDL2 Assets is supplied by Windows.
const (
	iconSettings rune = 0xe713
	iconCheck    rune = 0xe73e
	iconRepair   rune = 0xe90f
	iconLanguage rune = 0xe774
	iconExternal rune = 0xe8a7
)

func (s *dialogState) systemIcon(dc uintptr, bounds uiRect, icon rune, color uintptr, size int) {
	font := canvasCall(canvasGDI, "CreateFontW", uintptr(-s.scale(size)), 0, 0, 0, 400, 0, 0, 0, 1, 0, 0, 5, 0, uintptr(unsafe.Pointer(wide("Segoe MDL2 Assets"))))
	if font == 0 {
		return
	}
	old := canvasCall(canvasGDI, "SelectObject", dc, font)
	canvasCall(canvasGDI, "SetBkMode", dc, 1)
	canvasCall(canvasGDI, "SetTextColor", dc, color)
	uiCall("DrawTextW", dc, uintptr(unsafe.Pointer(wide(string(icon)))), ^uintptr(0), uintptr(unsafe.Pointer(&bounds)), drawCenter)
	canvasCall(canvasGDI, "SelectObject", dc, old)
	canvasCall(canvasGDI, "DeleteObject", font)
}

// Menu bitmaps use the system menu background and text colors.
func (s *dialogState) menuIcon(menu uintptr, position int, icon rune) func() {
	screen := uiCall("GetDC", 0)
	if screen == 0 {
		return func() {}
	}
	defer uiCall("ReleaseDC", 0, screen)
	dc := canvasCall(canvasGDI, "CreateCompatibleDC", screen)
	if dc == 0 {
		return func() {}
	}
	defer canvasCall(canvasGDI, "DeleteDC", dc)
	size := s.scale(20)
	bitmap := canvasCall(canvasGDI, "CreateCompatibleBitmap", screen, uintptr(size), uintptr(size))
	if bitmap == 0 {
		return func() {}
	}
	old := canvasCall(canvasGDI, "SelectObject", dc, bitmap)
	bounds := uiRect{right: int32(size), bottom: int32(size)}
	background := uiCall("GetSysColor", 4)
	brush := canvasCall(canvasGDI, "CreateSolidBrush", background)
	uiCall("FillRect", dc, uintptr(unsafe.Pointer(&bounds)), brush)
	canvasCall(canvasGDI, "DeleteObject", brush)
	s.systemIcon(dc, bounds, icon, uiCall("GetSysColor", 7), 16)
	canvasCall(canvasGDI, "SelectObject", dc, old)
	uiCall("SetMenuItemBitmaps", menu, uintptr(position), 0x400, bitmap, bitmap)
	return func() { canvasCall(canvasGDI, "DeleteObject", bitmap) }
}

type tooltipInfo struct {
	size, flags     uint32
	window, id      uintptr
	rect            uiRect
	instance        uintptr
	text            *uint16
	param, reserved uintptr
}

func (s *dialogState) updateSettingsTip(hwnd uintptr) {
	s.tipText = wide(s.locale["options"])
	if s.tooltip == 0 {
		s.tooltip = uiCall("CreateWindowExW", 8, uintptr(unsafe.Pointer(wide("tooltips_class32"))), 0, 0x80000001, 0, 0, 0, 0, hwnd, 0, 0, 0)
		if s.tooltip == 0 {
			return
		}
	}
	info := tooltipInfo{flags: 0x11, window: hwnd, id: uiCall("GetDlgItem", hwnd, idVerify), text: s.tipText}
	info.size = uint32(unsafe.Sizeof(info))
	if !s.tipAdded {
		s.tipAdded = uiCall("SendMessageW", s.tooltip, 0x432, 0, uintptr(unsafe.Pointer(&info))) != 0
	} else {
		uiCall("SendMessageW", s.tooltip, 0x439, 0, uintptr(unsafe.Pointer(&info)))
	}
	runtime.KeepAlive(s.tipText)
}
