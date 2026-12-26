package installer

import (
	_ "embed"
	"math"
	"sync"
	"unsafe"

	"golang.org/x/sys/windows"
)

//go:embed assets/delta_avatar.png
var logoBytes []byte

//go:embed assets/material-symbols.ttf
var materialSymbols []byte

var canvasGDI = windows.NewLazySystemDLL("gdi32.dll")
var canvasPlus = windows.NewLazySystemDLL("gdiplus.dll")
var canvasShell = windows.NewLazySystemDLL("shlwapi.dll")
var canvasOnce sync.Once
var canvasBrush, fieldBrush, plusToken, plusLogo, logoStream uintptr
var materialFont uintptr

const (
	canvasBackground = 0x17120e
	canvasSurface    = 0x241c16
	canvasHover      = 0x30251e
	canvasBorder     = 0x3f3127
	canvasText       = 0xffffff
	canvasSecondary  = 0x9b8b7e
	canvasMuted      = 0x695a50
	canvasAccent     = 0x255cf5
	canvasGreen      = 0x95c753
)

func canvasCall(dll *windows.LazyDLL, name string, args ...uintptr) uintptr {
	result, _, _ := dll.NewProc(name).Call(args...)
	return result
}

func initCanvas() {
	canvasOnce.Do(func() {
		canvasBrush = canvasCall(canvasGDI, "CreateSolidBrush", canvasBackground)
		fieldBrush = canvasCall(canvasGDI, "CreateSolidBrush", canvasSurface)
		var count uint32
		materialFont = canvasCall(canvasGDI, "AddFontMemResourceEx", uintptr(unsafe.Pointer(&materialSymbols[0])),
			uintptr(len(materialSymbols)), 0, uintptr(unsafe.Pointer(&count)))
		input := struct {
			version uint32
			debug   uintptr
			thread  uint32
			codecs  uint32
		}{version: 1}
		if canvasCall(canvasPlus, "GdiplusStartup", uintptr(unsafe.Pointer(&plusToken)), uintptr(unsafe.Pointer(&input)), 0) != 0 {
			return
		}
		logoStream = canvasCall(canvasShell, "SHCreateMemStream", uintptr(unsafe.Pointer(&logoBytes[0])), uintptr(len(logoBytes)))
		if logoStream != 0 {
			canvasCall(canvasPlus, "GdipCreateBitmapFromStream", logoStream, uintptr(unsafe.Pointer(&plusLogo)))
		}
	})
}

func (s *dialogState) scale(n int) int {
	if n < 0 {
		return -s.scale(-n)
	}
	return (n*s.dpi + baseDPI/2) / baseDPI
}

func (s *dialogState) rect(r canvasRect) uiRect {
	return uiRect{int32(s.scale(r.x)), int32(s.scale(r.y)), int32(s.scale(r.x + r.w)), int32(s.scale(r.y + r.h))}
}

type uiRect struct {
	left, top, right, bottom int32
}

func (s *dialogState) place(hwnd uintptr, id int, r canvasRect) {
	uiCall("MoveWindow", uiCall("GetDlgItem", hwnd, uintptr(id)), uintptr(s.scale(r.x)), uintptr(s.scale(r.y)),
		uintptr(s.scale(r.w)), uintptr(s.scale(r.h)), 1)
}

func (s *dialogState) setupCanvas(hwnd uintptr) {
	initCanvas()
	s.dpi = baseDPI
	dpiProc := user32.NewProc("GetDpiForWindow")
	if dpiProc.Find() == nil {
		if dpi, _, _ := dpiProc.Call(hwnd); dpi != 0 {
			s.dpi = int(dpi)
		}
	}
	s.setCanvasSize(hwnd, canvasWidth, welcomeHeight)
	dwm := windows.NewLazySystemDLL("dwmapi.dll")
	dark := uint32(1)
	canvasCall(dwm, "DwmSetWindowAttribute", hwnd, 20, uintptr(unsafe.Pointer(&dark)), 4)
	for id, r := range welcomeControls {
		s.place(hwnd, id, r)
	}
	font := s.makeFont(12, 400)
	for id := range welcomeControls {
		uiCall("SendDlgItemMessageW", hwnd, uintptr(id), 0x0030, font, 1)
	}
	uiCall("SetTimer", hwnd, 1, 30, 0)
}

func (s *dialogState) setCanvasSize(hwnd uintptr, w, h int) {
	var bounds = uiRect{right: int32(s.scale(w)), bottom: int32(s.scale(h))}
	style := uiCall("GetWindowLongW", hwnd, ^uintptr(15))
	exstyle := uiCall("GetWindowLongW", hwnd, ^uintptr(19))
	uiCall("AdjustWindowRectEx", uintptr(unsafe.Pointer(&bounds)), style, 0, exstyle)
	width, height := int(bounds.right-bounds.left), int(bounds.bottom-bounds.top)
	x := (int(uiCall("GetSystemMetrics", 0)) - width) / 2
	y := (int(uiCall("GetSystemMetrics", 1)) - height) / 2
	uiCall("SetWindowPos", hwnd, 0, uintptr(x), uintptr(y), uintptr(width), uintptr(height), 0x14)
}

func (s *dialogState) showControls(hwnd uintptr, show bool) {
	for id := range welcomeControls {
		visible := show
		if s.finished {
			visible = show && (id == idOCR || id == idInstall)
		}
		flag := uintptr(0)
		if visible {
			flag = 5
		}
		uiCall("ShowWindow", uiCall("GetDlgItem", hwnd, uintptr(id)), flag)
	}
}

func (s *dialogState) showFinished(hwnd uintptr) {
	s.setCanvasSize(hwnd, canvasWidth, finishedHeight)
	s.place(hwnd, idOCR, canvasRect{52, 228, 490, 28})
	s.place(hwnd, idInstall, canvasRect{416, 286, 148, 40})
	setText(hwnd, idOCR, s.locale["launch_now"])
	setText(hwnd, idInstall, s.locale["finish"])
	s.showControls(hwnd, true)
}

func (s *dialogState) chooseLanguage(hwnd uintptr) {
	menu := uiCall("CreatePopupMenu")
	if menu == 0 {
		return
	}
	defer uiCall("DestroyMenu", menu)
	for i, l := range s.languages {
		flags := uintptr(0)
		if l["code"] == s.locale["code"] {
			flags = 8
		}
		uiCall("AppendMenuW", menu, flags, uintptr(2000+i), uintptr(unsafe.Pointer(wide(l["name"]))))
	}
	var r uiRect
	uiCall("GetWindowRect", uiCall("GetDlgItem", hwnd, idLanguage), uintptr(unsafe.Pointer(&r)))
	id := uiCall("TrackPopupMenu", menu, 0x0102, uintptr(r.left), uintptr(r.bottom), 0, hwnd, 0)
	if index := int(id) - 2000; index >= 0 && index < len(s.languages) {
		s.locale = s.languages[index]
		s.refresh(hwnd)
	}
}

func (s *dialogState) controlColors(msg, dc uintptr) uintptr {
	canvasCall(canvasGDI, "SetTextColor", dc, canvasText)
	if msg == 0x0133 {
		canvasCall(canvasGDI, "SetBkColor", dc, canvasSurface)
		return fieldBrush
	}
	canvasCall(canvasGDI, "SetBkColor", dc, canvasBackground)
	return canvasBrush
}

func (s *dialogState) makeFont(size, weight int) uintptr {
	height := -s.scale(size)
	return canvasCall(canvasGDI, "CreateFontW", uintptr(height), 0, 0, 0, uintptr(weight), 0, 0, 0, 1, 0, 0, 5, 0, uintptr(unsafe.Pointer(wide("Segoe UI"))))
}

func (s *dialogState) animate(hwnd uintptr) {
	var point struct{ x, y int32 }
	uiCall("GetCursorPos", uintptr(unsafe.Pointer(&point)))
	for id := range welcomeControls {
		if id == idFolder {
			continue
		}
		control := uiCall("GetDlgItem", hwnd, uintptr(id))
		if uiCall("IsWindowVisible", control) == 0 {
			continue
		}
		var r uiRect
		uiCall("GetWindowRect", control, uintptr(unsafe.Pointer(&r)))
		hover := point.x >= r.left && point.x < r.right && point.y >= r.top && point.y < r.bottom
		target := 0.0
		if hover {
			target = 1
		}
		current := s.hover[id]
		if math.Abs(target-current) > 0.02 {
			s.hover[id] = current + (target-current)*0.3
			uiCall("InvalidateRect", control, 0, 0)
		} else if current != target {
			s.hover[id] = target
			uiCall("InvalidateRect", control, 0, 0)
		}
	}
	if s.busy {
		uiCall("InvalidateRect", hwnd, 0, 0)
	}
}

type canvasDrawItem struct {
	controlType, controlID, itemID, action, state uint32
	window, dc                                    uintptr
	rect                                          uiRect
	data                                          uintptr
}

func mixColor(a, b uintptr, t float64) uintptr {
	var out uintptr
	for shift := uint(0); shift < 24; shift += 8 {
		x, y := float64((a>>shift)&255), float64((b>>shift)&255)
		out |= uintptr(x+(y-x)*t) << shift
	}
	return out
}

func (s *dialogState) round(dc uintptr, r uiRect, radius int, fill, border uintptr) {
	brush := canvasCall(canvasGDI, "CreateSolidBrush", fill)
	pen := canvasCall(canvasGDI, "CreatePen", 0, 1, border)
	oldBrush := canvasCall(canvasGDI, "SelectObject", dc, brush)
	oldPen := canvasCall(canvasGDI, "SelectObject", dc, pen)
	d := uintptr(s.scale(radius * 2))
	canvasCall(canvasGDI, "RoundRect", dc, uintptr(r.left), uintptr(r.top), uintptr(r.right), uintptr(r.bottom), d, d)
	canvasCall(canvasGDI, "SelectObject", dc, oldPen)
	canvasCall(canvasGDI, "SelectObject", dc, oldBrush)
	canvasCall(canvasGDI, "DeleteObject", pen)
	canvasCall(canvasGDI, "DeleteObject", brush)
}

func (s *dialogState) text(dc uintptr, r uiRect, value string, size, weight int, color uintptr, flags uintptr) {
	font := s.makeFont(size, weight)
	old := canvasCall(canvasGDI, "SelectObject", dc, font)
	canvasCall(canvasGDI, "SetBkMode", dc, 1)
	canvasCall(canvasGDI, "SetTextColor", dc, color)
	uiCall("DrawTextW", dc, uintptr(unsafe.Pointer(wide(value))), ^uintptr(0), uintptr(unsafe.Pointer(&r)), flags)
	canvasCall(canvasGDI, "SelectObject", dc, old)
	canvasCall(canvasGDI, "DeleteObject", font)
}

func (s *dialogState) materialIcon(dc uintptr, r uiRect, codepoint rune, color uintptr) {
	if materialFont == 0 {
		return
	}
	font := canvasCall(canvasGDI, "CreateFontW", uintptr(-s.scale(16)), 0, 0, 0, 400, 0, 0, 0, 1, 0, 0, 5, 0,
		uintptr(unsafe.Pointer(wide("Material Symbols Sharp"))))
	old := canvasCall(canvasGDI, "SelectObject", dc, font)
	canvasCall(canvasGDI, "SetBkMode", dc, 1)
	canvasCall(canvasGDI, "SetTextColor", dc, color)
	uiCall("DrawTextW", dc, uintptr(unsafe.Pointer(wide(string(codepoint)))), ^uintptr(0), uintptr(unsafe.Pointer(&r)), drawCenter)
	canvasCall(canvasGDI, "SelectObject", dc, old)
	canvasCall(canvasGDI, "DeleteObject", font)
}

func (s *dialogState) drawControl(ptr unsafe.Pointer) bool {
	if ptr == nil {
		return false
	}
	item := (*canvasDrawItem)(ptr)
	id := int(item.controlID)
	r := item.rect
	background := uintptr(canvasBackground)
	if id == idBrowse || id == idLanguage || id == idTelegram || id == idGitHub || id == idVerify || id == idInstall {
		background = canvasSurface
	}
	brush := canvasCall(canvasGDI, "CreateSolidBrush", background)
	uiCall("FillRect", item.dc, uintptr(unsafe.Pointer(&r)), brush)
	canvasCall(canvasGDI, "DeleteObject", brush)
	if id == idOCR && s.finished {
		checked := s.launch
		if !s.finished {
			checked = []bool{s.command.Components.OCR, s.command.Components.Plugins, s.command.Components.Proxy}[id-idOCR]
		}
		box := uiRect{0, int32(s.scale(2)), int32(s.scale(16)), int32(s.scale(18))}
		fill, border := uintptr(canvasHover), uintptr(canvasBorder)
		if checked {
			fill, border = canvasAccent, canvasAccent
		}
		s.round(item.dc, box, 4, fill, border)
		if checked {
			s.text(item.dc, box, "✓", 12, 600, canvasText, drawCenter)
		}
		r.left = int32(s.scale(24))
		s.text(item.dc, r, controlText(item.window), 12, 400, canvasText, drawLeft)
		return true
	}
	if id == idTelegram || id == idGitHub {
		color := mixColor(canvasSecondary, canvasAccent, s.hover[id])
		icon := rune(0xe163)
		if id == idGitHub {
			icon = 0xe86f
		}
		if materialFont != 0 {
			iconRect := r
			iconRect.right = iconRect.left + int32(s.scale(18))
			s.materialIcon(item.dc, iconRect, icon, color)
			r.left += int32(s.scale(22))
		}
		s.text(item.dc, r, controlText(item.window), 12, 400, color, drawLeft)
		return true
	}
	fill := mixColor(canvasHover, 0x41352a, s.hover[id])
	border := uintptr(canvasBorder)
	if id == idInstall {
		fill = mixColor(canvasAccent, 0x3d6fff, s.hover[id])
		border = fill
	}
	if item.state&1 != 0 {
		fill = 0x1a44de
	}
	s.round(item.dc, r, controlRadius, fill, border)
	size := 14
	if id == idBrowse || id == idLanguage {
		size = 12
	}
	s.text(item.dc, r, controlText(item.window), size, 600, canvasText, drawCenter)
	if item.state&0x10 != 0 && item.state&0x200 == 0 {
		focus := r
		inset := int32(s.scale(4))
		focus.left += inset
		focus.top += inset
		focus.right -= inset
		focus.bottom -= inset
		uiCall("DrawFocusRect", item.dc, uintptr(unsafe.Pointer(&focus)))
	}
	return true
}

func (s *dialogState) checkMark(dc uintptr, box uiRect) {
	pen := canvasCall(canvasGDI, "CreatePen", 0, uintptr(s.scale(2)), canvasText)
	old := canvasCall(canvasGDI, "SelectObject", dc, pen)
	x, y := int(box.left), int(box.top)
	canvasCall(canvasGDI, "MoveToEx", dc, uintptr(x+s.scale(3)), uintptr(y+s.scale(8)), 0)
	canvasCall(canvasGDI, "LineTo", dc, uintptr(x+s.scale(7)), uintptr(y+s.scale(12)))
	canvasCall(canvasGDI, "LineTo", dc, uintptr(x+s.scale(14)), uintptr(y+s.scale(4)))
	canvasCall(canvasGDI, "SelectObject", dc, old)
	canvasCall(canvasGDI, "DeleteObject", pen)
}

func controlText(hwnd uintptr) string {
	length := uiCall("GetWindowTextLengthW", hwnd)
	buf := make([]uint16, length+1)
	uiCall("GetWindowTextW", hwnd, uintptr(unsafe.Pointer(&buf[0])), uintptr(len(buf)))
	return windows.UTF16ToString(buf)
}

func (s *dialogState) logo(dc uintptr, x, y, w int) {
	if plusLogo == 0 {
		return
	}
	var graphics uintptr
	if canvasCall(canvasPlus, "GdipCreateFromHDC", dc, uintptr(unsafe.Pointer(&graphics))) != 0 {
		return
	}
	canvasCall(canvasPlus, "GdipSetInterpolationMode", graphics, 7)
	canvasCall(canvasPlus, "GdipDrawImageRectI", graphics, plusLogo, uintptr(s.scale(x)), uintptr(s.scale(y)), uintptr(s.scale(w)), uintptr(s.scale(w)))
	canvasCall(canvasPlus, "GdipDeleteGraphics", graphics)
}

func openProjectPage(hwnd uintptr, telegram bool) {
	url := "https://github.com/nanodevmc/oxDesktop"
	if telegram {
		url = "https://t.me/oxDesktop"
	}
	shell32.NewProc("ShellExecuteW").Call(hwnd, uintptr(unsafe.Pointer(wide("open"))),
		uintptr(unsafe.Pointer(wide(url))), 0, 0, 1)
}
