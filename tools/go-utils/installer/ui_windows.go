package installer

import (
	"archive/zip"
	"bytes"
	"context"
	"encoding/binary"
	"fmt"
	"os"
	"path/filepath"
	"runtime"
	"syscall"
	"unicode/utf16"
	"unsafe"

	"golang.org/x/sys/windows"
)

var user32 = windows.NewLazySystemDLL("user32.dll")
var shell32 = windows.NewLazySystemDLL("shell32.dll")

func uiCall(name string, args ...uintptr) uintptr {
	result, _, _ := user32.NewProc(name).Call(args...)
	return result
}

func wide(s string) *uint16 {
	p, _ := windows.UTF16PtrFromString(s)
	return p
}

func setText(hwnd uintptr, id int, text string) {
	uiCall("SetDlgItemTextW", hwnd, uintptr(id), uintptr(unsafe.Pointer(wide(text))))
}

func getText(hwnd uintptr, id int) string {
	control := uiCall("GetDlgItem", hwnd, uintptr(id))
	length := uiCall("GetWindowTextLengthW", control)
	buf := make([]uint16, length+1)
	uiCall("GetWindowTextW", control, uintptr(unsafe.Pointer(&buf[0])), uintptr(len(buf)))
	return windows.UTF16ToString(buf)
}

func message(hwnd uintptr, title, text string, flags uintptr) uintptr {
	return uiCall("MessageBoxW", hwnd, uintptr(unsafe.Pointer(wide(text))), uintptr(unsafe.Pointer(wide(title))), flags)
}

const (
	dialogStyle          = 0x82CA00C0
	editClass            = 0x81
	buttonClass          = 0x80
	editStyle            = 0x50010080
	ownerDrawButtonStyle = 0x5001000b
	dialogUnitSize       = 10
)

type dialogItem struct {
	id, x, y, w, h, class int
	style                 uint32
}

func dialogTemplate() []byte {
	var b bytes.Buffer
	put := func(v any) { binary.Write(&b, binary.LittleEndian, v) }
	str := func(s string) {
		for _, c := range append(utf16.Encode([]rune(s)), 0) {
			put(c)
		}
	}
	items := []dialogItem{
		{idFolder, 0, 0, dialogUnitSize, dialogUnitSize, editClass, editStyle},
		{idBrowse, 0, 0, dialogUnitSize, dialogUnitSize, buttonClass, ownerDrawButtonStyle},
		{idLanguage, 0, 0, dialogUnitSize, dialogUnitSize, buttonClass, ownerDrawButtonStyle},
		{idOCR, 0, 0, dialogUnitSize, dialogUnitSize, buttonClass, ownerDrawButtonStyle},
		{idPlugins, 0, 0, dialogUnitSize, dialogUnitSize, buttonClass, ownerDrawButtonStyle},
		{idProxy, 0, 0, dialogUnitSize, dialogUnitSize, buttonClass, ownerDrawButtonStyle},
		{idVerify, 0, 0, dialogUnitSize, dialogUnitSize, buttonClass, ownerDrawButtonStyle},
		{idRepair, 0, 0, dialogUnitSize, dialogUnitSize, buttonClass, ownerDrawButtonStyle},
		{idInstall, 0, 0, dialogUnitSize, dialogUnitSize, buttonClass, ownerDrawButtonStyle},
		{idCancel, 0, 0, dialogUnitSize, dialogUnitSize, buttonClass, ownerDrawButtonStyle},
		{idTelegram, 0, 0, dialogUnitSize, dialogUnitSize, buttonClass, ownerDrawButtonStyle},
		{idGitHub, 0, 0, dialogUnitSize, dialogUnitSize, buttonClass, ownerDrawButtonStyle},
	}
	put(uint32(dialogStyle))
	put(uint32(0))
	put(uint16(len(items)))
	for _, v := range []int16{0, 0, 344, 236} {
		put(v)
	}
	put(uint16(0))
	put(uint16(0))
	str("oxDesktop")
	put(uint16(9))
	str("Segoe UI")
	for _, item := range items {
		for b.Len()%4 != 0 {
			b.WriteByte(0)
		}
		put(item.style)
		put(uint32(0))
		for _, v := range []int{item.x, item.y, item.w, item.h} {
			put(int16(v))
		}
		put(uint16(item.id))
		put(uint16(0xffff))
		put(uint16(item.class))
		str("")
		put(uint16(0))
	}
	return b.Bytes()
}

type dialogState struct {
	archive   *zip.Reader
	command   Command
	languages []Locale
	locale    Locale
	busy      bool
	result    int
	completed chan error
	action    string
	dpi       int
	hover     map[int]float64
	status    string
	version   string
	finished  bool
	launch    bool
}

var activeDialog *dialogState

func (s *dialogState) refresh(hwnd uintptr) {
	l := s.locale
	labels := ComponentLabels(l["code"])
	setText(hwnd, idBrowse, l["browse"])
	setText(hwnd, idLanguage, "[ "+l["tag"]+" ]")
	for i := 0; i < 3; i++ {
		setText(hwnd, idOCR+i, labels[1+i])
	}
	setText(hwnd, idVerify, l["verify"])
	setText(hwnd, idRepair, l["repair"])
	setText(hwnd, idInstall, l["install"])
	setText(hwnd, idCancel, l["cancel"])
	setText(hwnd, idTelegram, "t.me/oxDesktop")
	setText(hwnd, idGitHub, "GitHub")
	s.refreshStatus(hwnd)
	uiCall("InvalidateRect", hwnd, 0, 1)
}

func (s *dialogState) refreshStatus(hwnd uintptr) {
	root := getText(hwnd, idFolder)
	status := s.locale["folder_empty"]
	if info, err := os.Stat(filepath.Join(root, "oxDesktop.exe")); err == nil && info.Mode().IsRegular() {
		status = s.locale["folder_installed"]
	}
	s.status = status
	s.version = s.installedVersion()
	uiCall("InvalidateRect", hwnd, 0, 0)
}

func (s *dialogState) start(hwnd uintptr, action string) {
	if s.busy {
		return
	}
	s.command.Root = getText(hwnd, idFolder)
	s.command.Verify = action == "verify"
	if action != "verify" {
		if WouldDowngrade(s.command.Root, s.archive) {
			if message(hwnd, s.locale["downgrade_title"], s.locale["downgrade_msg"], 0x34) != 6 {
				return
			}
		}
		if err := EnsureClientClosed(s.command.Root); err != nil {
			message(hwnd, s.locale["error_title"], s.locale["client_running"]+"\n"+err.Error(), 0x30)
			return
		}
	}
	s.busy = true
	s.action = action
	s.showControls(hwnd, false)
	uiCall("InvalidateRect", hwnd, 0, 0)
	command, locale := s.command, s.locale["code"]
	go func() {
		s.completed <- Execute(context.Background(), s.archive, command, locale)
		uiCall("PostMessageW", hwnd, wmCompleted, 0, 0)
	}()
}

func dialogProc(hwnd, msg, wp uintptr, lp unsafe.Pointer) uintptr {
	s := activeDialog
	if s == nil {
		return 0
	}
	switch msg {
	case wmInitDialog:
		s.setupCanvas(hwnd)
		module, _, _ := windows.NewLazySystemDLL("kernel32.dll").NewProc("GetModuleHandleW").Call(0)
		icon := uiCall("LoadIconW", module, 1)
		if icon != 0 {
			uiCall("SendMessageW", hwnd, 0x0080, 0, icon)
			uiCall("SendMessageW", hwnd, 0x0080, 1, icon)
		}
		setText(hwnd, idFolder, s.command.Root)
		s.refresh(hwnd)
		uiCall("SetFocus", uiCall("GetDlgItem", hwnd, idInstall))
		return 0
	case wmCommand:
		id, notification := int(wp&0xffff), wp>>16
		switch {
		case id == idFolder && notification == 0x0300:
			s.refreshStatus(hwnd)
		case id == idLanguage:
			s.chooseLanguage(hwnd)
		case id >= idOCR && id <= idProxy:
			if s.finished && id == idOCR {
				s.launch = !s.launch
			} else if !s.busy && !s.finished {
				switch id {
				case idOCR:
					s.command.Components.OCR = !s.command.Components.OCR
				case idPlugins:
					s.command.Components.Plugins = !s.command.Components.Plugins
				case idProxy:
					s.command.Components.Proxy = !s.command.Components.Proxy
				}
			}
			uiCall("InvalidateRect", uiCall("GetDlgItem", hwnd, uintptr(id)), 0, 1)
		case id == idBrowse:
			if folder := browseFolder(hwnd); folder != "" {
				setText(hwnd, idFolder, folder)
			}
		case id == idVerify:
			s.start(hwnd, "verify")
		case id == idRepair:
			s.start(hwnd, "repair")
		case id == idInstall:
			if s.finished {
				if s.launch {
					if err := Launch(s.command.Root); err != nil {
						message(hwnd, "oxDesktop", err.Error(), 0x10)
					}
				}
				s.result = 0
				uiCall("EndDialog", hwnd, 0)
			} else {
				s.start(hwnd, "install")
			}
		case id == idTelegram || id == idGitHub:
			openProjectPage(hwnd, id == idTelegram)
		case id == idCancel && !s.busy:
			if s.finished {
				s.result = 0
			}
			uiCall("EndDialog", hwnd, 1)
		}
		return 1
	case wmDrawItem:
		if s.drawControl(lp) {
			return 1
		}
	case wmPaint:
		s.paint(hwnd)
		return 1
	case wmShowWindow:
		if wp != 0 {
			uiCall("PostMessageW", hwnd, wmRedraw, 0, 0)
		}
	case wmRedraw:
		uiCall("RedrawWindow", hwnd, 0, 0, 0x185)
		return 1
	case wmTimer:
		s.animate(hwnd)
		return 1
	case wmEraseBackground:
		return 1
	case 0x0133, 0x0134, 0x0135, 0x0136, 0x0138:
		return s.controlColors(msg, wp)
	case wmCompleted:
		err := <-s.completed
		s.busy = false
		if err != nil {
			s.showControls(hwnd, true)
			message(hwnd, s.locale["error_title"], err.Error(), 0x10)
		} else if s.action == "verify" {
			s.showControls(hwnd, true)
			message(hwnd, s.locale["verify"], s.locale["verify_ok"], 0x40)
		} else {
			s.finished, s.launch = true, true
			s.showFinished(hwnd)
		}
		uiCall("InvalidateRect", hwnd, 0, 1)
		return 1
	case wmClose:
		if !s.busy {
			if s.finished {
				s.result = 0
			}
			uiCall("EndDialog", hwnd, 1)
		}
		return 1
	case wmDestroy:
		uiCall("KillTimer", hwnd, 1)
	}
	return 0
}

type browseInfo struct {
	owner, root, displayName, title uintptr
	flags                           uint32
	callback, param                 uintptr
	image                           int32
}

func browseFolder(hwnd uintptr) string {
	var display [windows.MAX_PATH]uint16
	info := browseInfo{owner: hwnd, displayName: uintptr(unsafe.Pointer(&display[0])), flags: 0x41}
	pidl, _, _ := shell32.NewProc("SHBrowseForFolderW").Call(uintptr(unsafe.Pointer(&info)))
	if pidl == 0 {
		return ""
	}
	defer windows.NewLazySystemDLL("ole32.dll").NewProc("CoTaskMemFree").Call(pidl)
	var path [windows.MAX_PATH]uint16
	ok, _, _ := shell32.NewProc("SHGetPathFromIDListW").Call(pidl, uintptr(unsafe.Pointer(&path[0])))
	if ok == 0 {
		return ""
	}
	return windows.UTF16ToString(path[:])
}

func RunUI(archive *zip.Reader, c Command) int {
	runtime.LockOSThread()
	defer runtime.UnlockOSThread()
	state := &dialogState{archive: archive, command: c, languages: Languages(), locale: GetLocale(SystemLocale()), result: 1, completed: make(chan error, 1), hover: make(map[int]float64)}
	activeDialog = state
	defer func() { activeDialog = nil }()
	template := dialogTemplate()
	callback := syscall.NewCallback(dialogProc)
	instance := windows.NewLazySystemDLL("kernel32.dll").NewProc("GetModuleHandleW")
	module, _, _ := instance.Call(0)
	result := uiCall("DialogBoxIndirectParamW", module, uintptr(unsafe.Pointer(&template[0])), 0, callback, 0)
	runtime.KeepAlive(template)
	if int64(result) == -1 {
		fmt.Fprintln(os.Stderr, "could not create installer dialog")
		return 1
	}
	return state.result
}

func ConfirmUninstall() bool {
	return message(0, "oxDesktop", "Remove oxDesktop?\n"+filepath.Base(ExecutableRoot()), 0x24) == 6
}
