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
	if s.busy || s.finished {
		s.paintProgress(mem)
	} else {
		s.paintWelcome(mem)
	}
	canvasCall(canvasGDI, "BitBlt", dc, 0, 0, uintptr(client.right), uintptr(client.bottom), mem, 0, 0, 0x00cc0020)
	canvasCall(canvasGDI, "SelectObject", mem, old)
	canvasCall(canvasGDI, "DeleteObject", bitmap)
	canvasCall(canvasGDI, "DeleteDC", mem)
}

func (s *dialogState) paintHeader(dc uintptr) {
	s.round(dc, s.rect(headerBackground), 0, canvasSurface, canvasSurface)
	s.round(dc, s.rect(canvasRect{32, 119, 576, 1}), 0, canvasBorder, canvasBorder)
}

func (s *dialogState) paintWelcome(dc uintptr) {
	s.paintHeader(dc)
	s.logo(dc, 32, 28, 56)
	s.text(dc, s.rect(welcomeTitle), "oxDesktop", 26, 600, canvasText, drawLeft)
	s.text(dc, s.rect(welcomeSubtitle), s.locale["slogan"], 13, 400, canvasSecondary, drawEllipsis)
	s.text(dc, s.rect(folderLabel), s.locale["folder"], 13, 600, canvasSecondary, drawLeft)
	s.round(dc, s.rect(folderBorder), controlRadius, canvasSurface, canvasBorder)
	statusColor := uintptr(canvasSecondary)
	if s.status == s.locale["folder_installed"] {
		statusColor = canvasGreen
	}
	s.text(dc, s.rect(folderStatusLabel), s.status, 13, 400, statusColor, drawLeft)
	s.text(dc, s.rect(currentVersionLabel), s.locale["current"]+s.version, 12, 400, canvasSecondary, drawEllipsis)
	s.text(dc, s.rect(newVersionLabel), s.locale["new_version"]+"v"+BundleVersion(s.archive), 12, 400, canvasSecondary, drawEllipsis)
	s.text(dc, s.rect(componentsLabel), ComponentLabels(s.locale["code"])[0], 14, 600, canvasText, drawLeft)
	s.round(dc, s.rect(welcomeFooter), 0, canvasSurface, canvasSurface)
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
	s.logo(dc, (canvasWidth-64)/2, 128, 64)
	title, subtitle := s.locale["title_installing"], s.locale["unpacking"]
	if s.action == "verify" {
		title, subtitle = s.locale["verify"], s.locale["checking"]
	}
	s.text(dc, s.rect(progressTitle), title, 22, 700, canvasText, drawCenter)
	s.text(dc, s.rect(progressSubtitle), subtitle, 12, 400, canvasSecondary, drawCenter)
	s.round(dc, s.rect(progressTrack), 4, canvasSurface, canvasBorder)
	x := int(time.Now().UnixMilli()/8%460) - 60
	left, right := max(progressTrack.x, progressTrack.x+x), min(progressTrack.x+progressTrack.w, progressTrack.x+60+x)
	if right > left {
		s.round(dc, s.rect(canvasRect{left, progressTrack.y, right - left, progressTrack.h}), 4, canvasAccent, canvasAccent)
	}
}

func (s *dialogState) paintFinished(dc uintptr) {
	s.paintHeader(dc)
	s.logo(dc, 32, 28, 56)
	s.text(dc, s.rect(finishedTitle), s.locale["title_finished"], 20, 700, canvasText, drawEllipsis)
	s.text(dc, s.rect(finishedSubtitle), s.locale["installed_sub"], 12, 400, canvasSecondary, drawEllipsis)
	s.round(dc, s.rect(finishedFolder), 8, canvasSurface, canvasBorder)
	s.text(dc, s.rect(finishedFolderLabel), s.locale["folder"], 11, 400, canvasSecondary, drawLeft)
	s.text(dc, s.rect(finishedFolderPath), s.command.Root, 12, 400, canvasText, drawEllipsis)
	s.round(dc, s.rect(finishedDivider), 0, canvasBorder, canvasBorder)
}
