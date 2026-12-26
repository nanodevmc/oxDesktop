package installer

import (
	"archive/zip"
	"context"
	"fmt"
	"os"
	"path/filepath"
	"runtime"
	"syscall"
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
	setText(hwnd, idBrowse, l["browse"])
	setText(hwnd, idLanguage, l["tag"])
	setText(hwnd, idOCR, l["configure_components"])
	setText(hwnd, idVerify, l["maintenance"])
	setText(hwnd, idInstall, l["install"])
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
	s.version = s.installedVersion(root)
	uiCall("InvalidateRect", hwnd, 0, 0)
}

// The normal installation uses the saved component selection, or all
// components for a new installation. Advanced choices live in this menu.
func (s *dialogState) chooseComponents(hwnd uintptr) {
	menu := uiCall("CreatePopupMenu")
	if menu == 0 {
		return
	}
	defer uiCall("DestroyMenu", menu)
	labels := ComponentLabels(s.locale["code"])
	flags := func(checked bool) uintptr {
		if checked {
			return 8
		}
		return 0
	}
	uiCall("AppendMenuW", menu, flags(s.command.Components.OCR), 1, uintptr(unsafe.Pointer(wide(labels[1]))))
	uiCall("AppendMenuW", menu, flags(s.command.Components.Plugins), 2, uintptr(unsafe.Pointer(wide(labels[2]))))
	uiCall("AppendMenuW", menu, flags(s.command.Components.Proxy), 3, uintptr(unsafe.Pointer(wide(labels[3]))))
	uiCall("AppendMenuW", menu, 0x800, 0, 0)
	uiCall("AppendMenuW", menu, 0, 4, uintptr(unsafe.Pointer(wide(s.locale["all_components"]))))
	uiCall("AppendMenuW", menu, 0, 5, uintptr(unsafe.Pointer(wide(s.locale["no_components"]))))
	switch popupForControl(hwnd, idOCR, menu) {
	case 1:
		s.command.Components.OCR = !s.command.Components.OCR
	case 2:
		s.command.Components.Plugins = !s.command.Components.Plugins
	case 3:
		s.command.Components.Proxy = !s.command.Components.Proxy
	case 4:
		s.command.Components = Components{OCR: true, Plugins: true, Proxy: true}
	case 5:
		s.command.Components = Components{}
	}
}

func (s *dialogState) chooseMaintenance(hwnd uintptr) {
	menu := uiCall("CreatePopupMenu")
	if menu == 0 {
		return
	}
	defer uiCall("DestroyMenu", menu)
	uiCall("AppendMenuW", menu, 0, 1, uintptr(unsafe.Pointer(wide(s.locale["verify"]))))
	uiCall("AppendMenuW", menu, 0, 2, uintptr(unsafe.Pointer(wide(s.locale["repair"]))))
	switch popupForControl(hwnd, idVerify, menu) {
	case 1:
		s.start(hwnd, "verify")
	case 2:
		s.start(hwnd, "repair")
	}
}

func popupForControl(hwnd uintptr, id int, menu uintptr) uintptr {
	var bounds uiRect
	uiCall("GetWindowRect", uiCall("GetDlgItem", hwnd, uintptr(id)), uintptr(unsafe.Pointer(&bounds)))
	return uiCall("TrackPopupMenu", menu, 0x0102, uintptr(bounds.left), uintptr(bounds.bottom), 0, hwnd, 0)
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
		case id == idOCR:
			if s.finished {
				s.launch = !s.launch
				uiCall("InvalidateRect", uiCall("GetDlgItem", hwnd, idOCR), 0, 1)
			} else if !s.busy {
				s.chooseComponents(hwnd)
			}
		case id == idBrowse:
			if folder := browseFolder(hwnd); folder != "" {
				setText(hwnd, idFolder, folder)
			}
		case id == idVerify:
			s.chooseMaintenance(hwnd)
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
