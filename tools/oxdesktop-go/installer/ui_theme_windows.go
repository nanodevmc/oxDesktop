package installer

import (
	"embed"
	"image/png"
	"sync"
	"unsafe"

	"golang.org/x/sys/windows"
)

//go:embed assets/banner.png assets/banner_en.png
var bannerFiles embed.FS

var gdi32 = windows.NewLazySystemDLL("gdi32.dll")
var themeDLL = windows.NewLazySystemDLL("uxtheme.dll")

const (
	backgroundColor = 0x241c16
	fieldColor      = 0x30251e
	textColor       = 0xf2eee8
	mutedColor      = 0xb5a99d
	accentColor     = 0x255cf5
	buttonColor     = 0x382c23
)

var themeOnce sync.Once
var backgroundBrush, fieldBrush uintptr

func gdiCall(name string, args ...uintptr) uintptr {
	result, _, _ := gdi32.NewProc(name).Call(args...)
	return result
}

func initTheme() {
	themeOnce.Do(func() {
		backgroundBrush = gdiCall("CreateSolidBrush", backgroundColor)
		fieldBrush = gdiCall("CreateSolidBrush", fieldColor)
	})
}

func setupDialogTheme(hwnd uintptr) {
	initTheme()
	for _, id := range []uintptr{109, 110, 111} {
		control := uiCall("GetDlgItem", hwnd, id)
		themeDLL.NewProc("SetWindowTheme").Call(control, uintptr(unsafe.Pointer(wide(""))), uintptr(unsafe.Pointer(wide(""))))
	}
}

type uiRect struct {
	left, top, right, bottom int32
}

func fillDialogBackground(hwnd, dc uintptr) {
	initTheme()
	var rect uiRect
	uiCall("GetClientRect", hwnd, uintptr(unsafe.Pointer(&rect)))
	uiCall("FillRect", dc, uintptr(unsafe.Pointer(&rect)), backgroundBrush)
}

func dialogControlColors(msg, dc uintptr) uintptr {
	initTheme()
	gdiCall("SetTextColor", dc, textColor)
	if msg == 0x0133 || msg == 0x0134 || msg == 0x0136 {
		gdiCall("SetBkColor", dc, fieldColor)
		return fieldBrush
	}
	gdiCall("SetBkColor", dc, backgroundColor)
	return backgroundBrush
}

type drawItem struct {
	controlType, controlID, itemID, action, state uint32
	window, dc                                    uintptr
	rect                                          uiRect
	data                                          uintptr
}

type bitmapInfo struct {
	size                   uint32
	width, height          int32
	planes, bits           uint16
	compression, imageSize uint32
	xppm, yppm             int32
	colors, important      uint32
}

type bannerBitmap struct {
	info   bitmapInfo
	pixels []byte
}

var banners = map[string]*bannerBitmap{}

func loadBanner(code string) *bannerBitmap {
	name := "assets/banner_en.png"
	if code == "ru" {
		name = "assets/banner.png"
	}
	if bitmap, ok := banners[name]; ok {
		return bitmap
	}
	file, err := bannerFiles.Open(name)
	if err != nil {
		return nil
	}
	defer file.Close()
	image, err := png.Decode(file)
	if err != nil {
		return nil
	}
	bounds := image.Bounds()
	w, h := bounds.Dx(), bounds.Dy()
	bitmap := &bannerBitmap{
		info:   bitmapInfo{size: 40, width: int32(w), height: -int32(h), planes: 1, bits: 32},
		pixels: make([]byte, w*h*4),
	}
	for y := 0; y < h; y++ {
		for x := 0; x < w; x++ {
			r, g, b, _ := image.At(x+bounds.Min.X, y+bounds.Min.Y).RGBA()
			i := (y*w + x) * 4
			bitmap.pixels[i], bitmap.pixels[i+1], bitmap.pixels[i+2] = byte(b>>8), byte(g>>8), byte(r>>8)
		}
	}
	banners[name] = bitmap
	return bitmap
}

func drawDialogItem(ptr unsafe.Pointer, code string) bool {
	if ptr == nil {
		return false
	}
	item := (*drawItem)(ptr)
	r := item.rect
	if item.controlID == 101 {
		if banner := loadBanner(code); banner != nil {
			gdiCall("SetStretchBltMode", item.dc, 4)
			gdiCall("StretchDIBits", item.dc, uintptr(r.left), uintptr(r.top), uintptr(r.right-r.left), uintptr(r.bottom-r.top),
				0, 0, uintptr(banner.info.width), uintptr(-banner.info.height), uintptr(unsafe.Pointer(&banner.pixels[0])),
				uintptr(unsafe.Pointer(&banner.info)), 0, 0x00cc0020)
		} else {
			uiCall("FillRect", item.dc, uintptr(unsafe.Pointer(&r)), backgroundBrush)
		}
		return true
	}
	if item.controlID != 2 && item.controlID != 105 && (item.controlID < 112 || item.controlID > 114) {
		return false
	}
	color := uintptr(buttonColor)
	if item.controlID == 114 {
		color = accentColor
	}
	if item.state&1 != 0 {
		color = 0x49392c
		if item.controlID == 114 {
			color = 0x3874ff
		}
	}
	brush := gdiCall("CreateSolidBrush", color)
	pen := gdiCall("CreatePen", 0, 1, color)
	oldBrush := gdiCall("SelectObject", item.dc, brush)
	oldPen := gdiCall("SelectObject", item.dc, pen)
	gdiCall("RoundRect", item.dc, uintptr(r.left), uintptr(r.top), uintptr(r.right), uintptr(r.bottom), 10, 10)
	gdiCall("SelectObject", item.dc, oldPen)
	gdiCall("SelectObject", item.dc, oldBrush)
	gdiCall("DeleteObject", pen)
	gdiCall("DeleteObject", brush)
	font := uiCall("SendMessageW", item.window, 0x0031, 0, 0)
	oldFont := gdiCall("SelectObject", item.dc, font)
	gdiCall("SetBkMode", item.dc, 1)
	gdiCall("SetTextColor", item.dc, textColor)
	length := uiCall("GetWindowTextLengthW", item.window)
	buf := make([]uint16, length+1)
	uiCall("GetWindowTextW", item.window, uintptr(unsafe.Pointer(&buf[0])), uintptr(len(buf)))
	uiCall("DrawTextW", item.dc, uintptr(unsafe.Pointer(&buf[0])), ^uintptr(0), uintptr(unsafe.Pointer(&r)), 0x25)
	gdiCall("SelectObject", item.dc, oldFont)
	if item.state&0x10 != 0 && item.state&0x100 == 0 {
		r.left += 4
		r.top += 4
		r.right -= 4
		r.bottom -= 4
		uiCall("DrawFocusRect", item.dc, uintptr(unsafe.Pointer(&r)))
	}
	return true
}

func openProjectPage(hwnd uintptr) {
	shell32.NewProc("ShellExecuteW").Call(hwnd, uintptr(unsafe.Pointer(wide("open"))),
		uintptr(unsafe.Pointer(wide("https://github.com/nanodevmc/oxDesktop"))), 0, 0, 1)
}
