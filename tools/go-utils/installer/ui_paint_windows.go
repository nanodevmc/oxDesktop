package installer

import (
	"os"
	"strings"
	"time"
	"unsafe"
)

func (s *dialogState) paint(hwnd uintptr) {
	var ps struct {
		dc              uintptr
		erase           int32
		rect            uiRect
		restore, update int32
		reserved        [32]byte
	}
	dc := uiCall("BeginPaint", hwnd, uintptr(unsafe.Pointer(&ps)))
	if dc == 0 {
		return
	}
	defer uiCall("EndPaint", hwnd, uintptr(unsafe.Pointer(&ps)))
	var client uiRect
	uiCall("GetClientRect", hwnd, uintptr(unsafe.Pointer(&client)))
	mem := canvasCall(canvasGDI, "CreateCompatibleDC", dc)
	bitmap := canvasCall(canvasGDI, "CreateCompatibleBitmap", dc, uintptr(client.right), uintptr(client.bottom))
	if mem == 0 || bitmap == 0 {
		if bitmap != 0 {
			canvasCall(canvasGDI, "DeleteObject", bitmap)
		}
		if mem != 0 {
			canvasCall(canvasGDI, "DeleteDC", mem)
		}
		return
	}
	old := canvasCall(canvasGDI, "SelectObject", mem, bitmap)
	uiCall("FillRect", mem, uintptr(unsafe.Pointer(&client)), canvasBrush)
	if !s.flipStart.IsZero() {
		s.paintFlip(mem, client)
	} else if s.busy || s.finished {
		s.paintProgress(mem)
	} else {
		s.paintWelcome(mem)
	}
	canvasCall(canvasGDI, "BitBlt", dc, 0, 0, uintptr(client.right), uintptr(client.bottom), mem, 0, 0, 0x00cc0020)
	canvasCall(canvasGDI, "SelectObject", mem, old)
	canvasCall(canvasGDI, "DeleteObject", bitmap)
	canvasCall(canvasGDI, "DeleteDC", mem)
}

func (s *dialogState) paintBrand(dc uintptr, title, subtitle string) {
	s.logo(dc, 24, 24, 40)
	s.text(dc, s.rect(welcomeTitle), title, 22, 600, canvasText, drawEllipsis)
	s.text(dc, s.rect(welcomeSubtitle), subtitle, 13, 400, canvasSecondary, drawEllipsis)
}

func (s *dialogState) paintWelcome(dc uintptr) {
	s.paintBrand(dc, s.locale["setup_title"], s.locale["setup_version"]+BundleVersion(s.archive))
	s.text(dc, s.rect(folderLabel), s.locale["folder"], 13, 600, canvasText, drawLeft)
	s.round(dc, s.rect(folderBorder), controlRadius, canvasSurface, canvasBorder)
	if s.status == s.locale["folder_installed"] {
		s.text(dc, s.rect(folderStatusLabel), s.locale["current"]+s.version, 12, 400, canvasSecondary, drawLeft)
	}
	s.round(dc, s.rect(footerDivider), 0, canvasBorder, canvasBorder)
}

func (s *dialogState) installedVersion(root string) string {
	versionPath, err := installedInfoPath(root, versionName)
	if err != nil {
		return "—"
	}
	data, err := os.ReadFile(versionPath)
	if err != nil {
		return "—"
	}
	header, _, _ := strings.Cut(string(data), "\n")
	if version, ok := VersionFromHeader(header); ok {
		return "v" + version
	}
	return "—"
}

func (s *dialogState) paintProgress(dc uintptr) {
	if s.finished {
		s.paintFinished(dc)
		return
	}
	s.paintLoading(dc)
}

func (s *dialogState) paintLoading(dc uintptr) {
	s.logo(dc, (canvasWidth-48)/2, 40, 48)
	title, subtitle := s.locale["title_installing"], s.locale["unpacking"]
	if s.action == "verify" {
		title, subtitle = s.locale["verify"], s.locale["checking"]
	} else if s.action == "update" {
		title = s.locale["title_updating"]
	}
	s.text(dc, s.rect(progressTitle), title, 22, 700, canvasText, drawCenter)
	s.text(dc, s.rect(progressSubtitle), subtitle, 12, 400, canvasSecondary, drawCenter)
	s.round(dc, s.rect(progressTrack), 4, canvasSurface, canvasBorder)
	x := int(time.Now().UnixMilli()/8%412) - 60
	left, right := max(progressTrack.x, progressTrack.x+x), min(progressTrack.x+progressTrack.w, progressTrack.x+60+x)
	if right > left {
		s.round(dc, s.rect(canvasRect{left, progressTrack.y, right - left, progressTrack.h}), 4, canvasAccent, canvasAccent)
	}
}

func (s *dialogState) paintFinished(dc uintptr) {
	title, subtitle := s.locale["title_finished"], s.locale["installed_sub"]
	if old_ver != "" && s.action != "repair" {
		title, subtitle = s.locale["update_finished"], s.locale["update_sub"]
	}
	s.paintBrand(dc, title, subtitle)
	s.round(dc, s.rect(finishedFolder), controlRadius, canvasSurface, canvasBorder)
	s.text(dc, s.rect(finishedFolderLabel), s.locale["folder"], 12, 400, canvasSecondary, drawLeft)
	s.text(dc, s.rect(finishedFolderPath), s.command.Root, 13, 400, canvasText, drawEllipsis)
	s.round(dc, s.rect(footerDivider), 0, canvasBorder, canvasBorder)
	s.paintVersions(dc)
}

const flipDuration = 650 * time.Millisecond

// Slide the finished page over the progress page without distorting text.
func (s *dialogState) paintFlip(dc uintptr, client uiRect) {
	s.paintLoading(dc)
	page := canvasCall(canvasGDI, "CreateCompatibleDC", dc)
	bitmap := canvasCall(canvasGDI, "CreateCompatibleBitmap", dc, uintptr(client.right), uintptr(client.bottom))
	if page == 0 || bitmap == 0 {
		if page != 0 {
			canvasCall(canvasGDI, "DeleteDC", page)
		}
		if bitmap != 0 {
			canvasCall(canvasGDI, "DeleteObject", bitmap)
		}
		return
	}
	old := canvasCall(canvasGDI, "SelectObject", page, bitmap)
	uiCall("FillRect", page, uintptr(unsafe.Pointer(&client)), canvasBrush)
	s.paintFinished(page)
	t := min(1.0, max(0.0, float64(time.Since(s.flipStart))/float64(flipDuration)))
	eased := t * t * (3 - 2*t)
	offset := int(float64(client.right) * (1 - eased))
	width := int(client.right) - offset
	if width > 0 {
		canvasCall(canvasGDI, "BitBlt", dc, uintptr(offset), 0, uintptr(width), uintptr(client.bottom), page, 0, 0, 0x00cc0020)
		if offset > 1 {
			edge := uiRect{int32(offset - 2), 0, int32(offset), client.bottom}
			brush := canvasCall(canvasGDI, "CreateSolidBrush", canvasBorder)
			uiCall("FillRect", dc, uintptr(unsafe.Pointer(&edge)), brush)
			canvasCall(canvasGDI, "DeleteObject", brush)
		}
	}
	canvasCall(canvasGDI, "SelectObject", page, old)
	canvasCall(canvasGDI, "DeleteObject", bitmap)
	canvasCall(canvasGDI, "DeleteDC", page)
}

func (s *dialogState) paintVersions(dc uintptr) {
	if s.newVersion == "" {
		return
	}
	r := s.rect(finishedVersions)
	if old_ver == "" {
		s.text(dc, r, s.newVersion, 13, 600, canvasText, drawCenter)
		return
	}
	font := canvasCall(canvasGDI, "CreateFontW", uintptr(-s.scale(13)), 0, 0, 0, 400, 0, 0, 1, 1, 0, 0, 5, 0, uintptr(unsafe.Pointer(wide("Segoe UI"))))
	oldFont := canvasCall(canvasGDI, "SelectObject", dc, font)
	var size struct{ x, y int32 }
	measure := func(value string) int32 {
		text := wide(value)
		n := len([]rune(value))
		canvasCall(canvasGDI, "GetTextExtentPoint32W", dc, uintptr(unsafe.Pointer(text)), uintptr(n), uintptr(unsafe.Pointer(&size)))
		return size.x
	}
	oldWidth := measure(old_ver)
	canvasCall(canvasGDI, "SelectObject", dc, oldFont)
	canvasCall(canvasGDI, "DeleteObject", font)
	tail := "  \u2192  " + s.newVersion
	tailFont := s.makeFont(13, 600)
	oldFont = canvasCall(canvasGDI, "SelectObject", dc, tailFont)
	tailWidth := measure(tail)
	canvasCall(canvasGDI, "SelectObject", dc, oldFont)
	canvasCall(canvasGDI, "DeleteObject", tailFont)
	left := r.left + (r.right-r.left-oldWidth-tailWidth)/2
	oldRect := uiRect{left, r.top, left + oldWidth, r.bottom}
	s.text(dc, oldRect, old_ver, 13, 400, canvasSecondary, drawCenter)
	y := (r.top + r.bottom) / 2
	pen := canvasCall(canvasGDI, "CreatePen", 0, 1, canvasSecondary)
	previous := canvasCall(canvasGDI, "SelectObject", dc, pen)
	canvasCall(canvasGDI, "MoveToEx", dc, uintptr(left), uintptr(y), 0)
	canvasCall(canvasGDI, "LineTo", dc, uintptr(left+oldWidth), uintptr(y))
	canvasCall(canvasGDI, "SelectObject", dc, previous)
	canvasCall(canvasGDI, "DeleteObject", pen)
	r.left = left + oldWidth
	s.text(dc, r, tail, 13, 600, canvasText, drawLeft)
}
