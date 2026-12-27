package dialog

import (
	"archive/zip"
	"context"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"runtime"
	"syscall"
	"unsafe"

	"golang.org/x/sys/windows"

	"github.com/nanodevmc/oxDesktop/tools/go-utils/installer/core"
	"github.com/nanodevmc/oxDesktop/tools/go-utils/installer/i18n"
	"github.com/nanodevmc/oxDesktop/tools/go-utils/installer/payload"
	"github.com/nanodevmc/oxDesktop/tools/go-utils/installer/platform"
	"github.com/nanodevmc/oxDesktop/tools/go-utils/installer/process"
	"github.com/nanodevmc/oxDesktop/tools/go-utils/installer/revision"
)

var user32 = windows.NewLazySystemDLL("user32.dll")
var shell32 = windows.NewLazySystemDLL("shell32.dll")

// Keep pointer arguments alive and immovable across the Win32 call.
//go:uintptrescapes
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
	archive                                    *zip.Reader
	command                                    core.Command
	languages                                  []i18n.Locale
	locale                                     i18n.Locale
	busy                                       bool
	result                                     int
	completed                                  chan error
	action                                     string
	dpi                                        int
	hover                                      map[int]float64
	status                                     string
	version                                    string
	finished                                   bool
	launch                                     bool
	tooltip                                    uintptr
	tipText                                    *uint16
	tipAdded                                   bool
	newVersion                                 string
	revisionRoot                               string
	revisionGeneration                         uint64
	revisionPending, sameRevision, bundleValid bool
	bundleRevision, installedRevision          revision.Revision
	revisionResults                            chan revisionResult
	primaryAction                              string
}

// old_ver holds the version present before this installation starts.
var old_ver string

var activeDialog *dialogState

func (s *dialogState) refresh(hwnd uintptr) {
	l := s.locale
	setText(hwnd, idBrowse, l["browse"])
	setText(hwnd, idVerify, l["options"])
	s.updateSettingsTip(hwnd)
	setText(hwnd, idInstall, l["install"])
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
	s.scheduleRevision(hwnd, root, status == s.locale["folder_installed"])
	s.refreshPrimary(hwnd)
	uiCall("InvalidateRect", hwnd, 0, 0)
}

// Advanced actions stay in a native menu so the default setup needs one click.
func (s *dialogState) chooseOptions(hwnd uintptr) {
	menu := uiCall("CreatePopupMenu")
	if menu == 0 {
		return
	}
	defer uiCall("DestroyMenu", menu)

	components := uiCall("CreatePopupMenu")
	labels := i18n.ComponentLabels(s.locale["code"])
	for i, checked := range []bool{s.command.Components.OCR, s.command.Components.Plugins, s.command.Components.Proxy} {
		flags := uintptr(0)
		if checked {
			flags = 8
		}
		uiCall("AppendMenuW", components, flags, uintptr(100+i), uintptr(unsafe.Pointer(wide(labels[i+1]))))
	}
	uiCall("AppendMenuW", menu, 0x10, components, uintptr(unsafe.Pointer(wide(s.locale["configure_components"]))))
	uiCall("AppendMenuW", menu, 0x800, 0, 0)
	uiCall("AppendMenuW", menu, 0, 110, uintptr(unsafe.Pointer(wide(s.locale["verify"]))))
	languages := uiCall("CreatePopupMenu")
	for i, language := range s.languages {
		flags := uintptr(0)
		if language["code"] == s.locale["code"] {
			flags = 8
		}
		uiCall("AppendMenuW", languages, flags, uintptr(200+i), uintptr(unsafe.Pointer(wide(language["name"]))))
	}
	uiCall("AppendMenuW", menu, 0x10, languages, uintptr(unsafe.Pointer(wide(s.locale["name"]))))
	uiCall("AppendMenuW", menu, 0x800, 0, 0)
	uiCall("AppendMenuW", menu, 0, 120, uintptr(unsafe.Pointer(wide("GitHub"))))
	uiCall("AppendMenuW", menu, 0, 121, uintptr(unsafe.Pointer(wide("Telegram"))))

	cleanups := []func(){
		s.menuIcon(menu, 0, iconSettings),
		s.menuIcon(menu, 2, iconCheck),
		s.menuIcon(menu, 3, iconLanguage),
		s.brandMenuIcon(menu, 5, githubMark),
		s.brandMenuIcon(menu, 6, telegramMark),
	}
	defer func() {
		for _, cleanup := range cleanups {
			cleanup()
		}
	}()
	id := popupForControl(hwnd, idVerify, menu)
	switch id {
	case 100:
		s.command.Components.OCR = !s.command.Components.OCR
	case 101:
		s.command.Components.Plugins = !s.command.Components.Plugins
	case 102:
		s.command.Components.Proxy = !s.command.Components.Proxy
	case 110:
		s.start(hwnd, "verify")
	case 120:
		openProjectPage(hwnd, false)
	case 121:
		openProjectPage(hwnd, true)
	default:
		if id >= 200 && id < 200+uintptr(len(s.languages)) {
			s.locale = s.languages[id-200]
			s.refresh(hwnd)
		}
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
	if action == "repair" && (!s.sameRevision || s.revisionRoot != s.command.Root) {
		s.refreshStatus(hwnd)
		return
	}
	s.command.Repair = action == "repair"
	s.command.Verify = action == "verify"
	if action != "verify" {
		if core.WouldDowngrade(s.command.Root, s.archive) {
			if message(hwnd, s.locale["downgrade_title"], s.locale["downgrade_msg"], 0x34) != 6 {
				return
			}
		}
		if err := platform.EnsureClientClosed(s.command.Root); err != nil {
			message(hwnd, s.locale["error_title"], s.locale["client_running"]+"\n"+err.Error(), 0x30)
			return
		}
	}
	if action != "verify" {
		old_ver = ""
		if info, err := os.Stat(filepath.Join(s.command.Root, "oxDesktop.exe")); err == nil && info.Mode().IsRegular() {
			if version := s.installedVersion(s.command.Root); version != "\u2014" {
				old_ver = version
			}
		}
		s.newVersion = core.BundleVersion(s.archive)
		if s.newVersion != "" {
			s.newVersion = "v" + s.newVersion
		}
	}
	s.busy = true
	s.action = action
	s.showControls(hwnd, false)
	uiCall("InvalidateRect", hwnd, 0, 0)
	command, locale := s.command, s.locale["code"]
	go func() {
		s.completed <- core.Execute(context.Background(), s.archive, command, locale)
		uiCall("PostMessageW", hwnd, wmCompleted, 0, 0)
	}()
}

func verificationMessage(err error, locale i18n.Locale) string {
	var mismatch *payload.RevisionMismatch
	if !errors.As(err, &mismatch) {
		return err.Error()
	}
	if payload.DisplayBuildDate(mismatch.Installed.Date) == payload.DisplayBuildDate(mismatch.Installer.Date) {
		return locale["revision_different"]
	}
	key := "revision_unordered"
	if mismatch.Known && mismatch.Order > 0 {
		key = "revision_installed_newer"
	}
	if mismatch.Known && mismatch.Order < 0 {
		key = "revision_installer_newer"
	}
	return locale[key] + "\n\n" + locale["build_installed"] + ": " + payload.DisplayBuildDate(mismatch.Installed.Date) + "\n" + locale["build_installer"] + ": " + payload.DisplayBuildDate(mismatch.Installer.Date)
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
		// The primary button can be disabled while the revision is checked.
		// Focus an enabled control so the dialog manager does not select the path.
		focusID := idInstall
		if s.revisionPending {
			focusID = idVerify
		}
		uiCall("SetFocus", uiCall("GetDlgItem", hwnd, uintptr(focusID)))
		uiCall("SendDlgItemMessageW", hwnd, idFolder, 0x00b1, 0, 0)
		return 0
	case wmCommand:
		id, notification := int(wp&0xffff), wp>>16
		switch {
		case id == idFolder && notification == 0x0300:
			s.refreshStatus(hwnd)
		case id == idOCR:
			if s.finished {
				s.launch = !s.launch
				uiCall("InvalidateRect", uiCall("GetDlgItem", hwnd, idOCR), 0, 1)
			}
		case id == idBrowse:
			if folder := browseFolder(hwnd); folder != "" {
				setText(hwnd, idFolder, folder)
			}
		case id == idVerify:
			s.chooseOptions(hwnd)
		case id == idInstall:
			if s.finished {
				if s.launch {
					if err := process.Launch(s.command.Root); err != nil {
						message(hwnd, "oxDesktop", err.Error(), 0x10)
					}
				}
				s.result = 0
				uiCall("EndDialog", hwnd, 0)
			} else {
				s.start(hwnd, s.primaryAction)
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
	case wmRevisionReady:
		s.applyRevision(hwnd)
		return 1
	case wmTimer:
		if wp == 2 {
			s.checkRevision(hwnd)
			return 1
		}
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
			s.redrawNow(hwnd)
			message(hwnd, s.locale["error_title"], verificationMessage(err, s.locale), 0x10)
		} else if s.action == "verify" {
			s.showControls(hwnd, true)
			s.redrawNow(hwnd)
			message(hwnd, s.locale["verify"], s.locale["verify_ok"], 0x40)
		} else {
			s.finished, s.launch = true, true
			s.showFinished(hwnd)
			s.showControls(hwnd, true)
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

func RunUI(archive *zip.Reader, c core.Command) int {
	runtime.LockOSThread()
	defer runtime.UnlockOSThread()
	state := &dialogState{archive: archive, command: c, languages: i18n.Languages(), locale: i18n.GetLocale(i18n.SystemLocale()), result: 1, completed: make(chan error, 1), hover: make(map[int]float64)}
	state.revisionResults = make(chan revisionResult, 32)
	state.loadBundleRevision()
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
	return message(0, "oxDesktop", "Remove oxDesktop?\n"+filepath.Base(core.ExecutableRoot()), 0x24) == 6
}
