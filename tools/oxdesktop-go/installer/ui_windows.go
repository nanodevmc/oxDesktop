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
	"strings"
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
		{101, 10, 9, 260, 14, 0x82, 0x50000000},
		{102, 10, 27, 260, 23, 0x82, 0x50000000},
		{115, 10, 49, 260, 12, 0x82, 0x50000000},
		{103, 10, 61, 65, 12, 0x82, 0x50000000},
		{104, 10, 74, 207, 15, 0x81, 0x50810080},
		{105, 220, 73, 50, 17, 0x80, 0x50010000},
		{106, 10, 96, 100, 12, 0x82, 0x50000000},
		{107, 116, 94, 154, 90, 0x85, 0x50210003},
		{108, 10, 118, 258, 12, 0x82, 0x50000000},
		{109, 10, 131, 258, 13, 0x80, 0x50010003},
		{110, 10, 145, 258, 13, 0x80, 0x50010003},
		{111, 10, 159, 258, 13, 0x80, 0x50010003},
		{112, 10, 184, 58, 18, 0x80, 0x50010000},
		{113, 72, 184, 55, 18, 0x80, 0x50010000},
		{114, 132, 184, 65, 18, 0x80, 0x50010001},
		{2, 205, 184, 65, 18, 0x80, 0x50010000},
	}
	put(uint32(0x80C800C0))
	put(uint32(0))
	put(uint16(len(items)))
	for _, v := range []int16{0, 0, 280, 214} {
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
}

var activeDialog *dialogState

func (s *dialogState) refresh(hwnd uintptr) {
	l := s.locale
	labels := ComponentLabels(l["code"])
	setText(hwnd, 101, "oxDesktop")
	setText(hwnd, 102, l["slogan"]+"\n"+l["new_version"]+BundleVersion(s.archive))
	setText(hwnd, 103, l["folder"])
	setText(hwnd, 105, l["browse"])
	setText(hwnd, 106, labels[4])
	setText(hwnd, 108, labels[0])
	for i := 0; i < 3; i++ {
		setText(hwnd, 109+i, labels[1+i])
	}
	setText(hwnd, 112, l["verify"])
	setText(hwnd, 113, l["repair"])
	setText(hwnd, 114, l["install"])
	setText(hwnd, 2, l["cancel"])
	s.refreshStatus(hwnd)
}

func (s *dialogState) refreshStatus(hwnd uintptr) {
	root := getText(hwnd, 104)
	status := s.locale["folder_empty"]
	if data, err := os.ReadFile(filepath.Join(root, "version.txt")); err == nil {
		header, _, _ := strings.Cut(string(data), "\n")
		if version, ok := VersionFromHeader(header); ok {
			status = s.locale["current"] + version
		}
	}
	setText(hwnd, 115, status)
}

func (s *dialogState) start(hwnd uintptr, action string) {
	if s.busy {
		return
	}
	s.command.Root = getText(hwnd, 104)
	for i := 0; i < 3; i++ {
		s.command.Components[i] = '0'
		if uiCall("SendDlgItemMessageW", hwnd, uintptr(109+i), 0x00F0, 0, 0) == 1 {
			s.command.Components[i] = '1'
		}
	}
	s.command.Verify = action == "verify"
	if action != "verify" {
		if data, err := os.ReadFile(filepath.Join(s.command.Root, "version.txt")); err == nil {
			header, _, _ := strings.Cut(string(data), "\n")
			if version, ok := VersionFromHeader(header); ok && IsDowngrade(version, BundleVersion(s.archive)) {
				if message(hwnd, s.locale["downgrade_title"], s.locale["downgrade_msg"], 0x34) != 6 {
					return
				}
			}
		}
		if err := EnsureClientClosed(s.command.Root); err != nil {
			message(hwnd, s.locale["error_title"], s.locale["client_running"]+"\n"+err.Error(), 0x30)
			return
		}
	}
	s.busy = true
	s.action = action
	for _, id := range []uintptr{104, 105, 107, 109, 110, 111, 112, 113, 114, 2} {
		uiCall("EnableWindow", uiCall("GetDlgItem", hwnd, id), 0)
	}
	command, locale := s.command, s.locale["code"]
	go func() {
		s.completed <- Execute(context.Background(), s.archive, command, locale)
		uiCall("PostMessageW", hwnd, 0x8001, 0, 0)
	}()
}

func dialogProc(hwnd, msg, wp, lp uintptr) uintptr {
	s := activeDialog
	if s == nil {
		return 0
	}
	switch msg {
	case 0x0110:
		module, _, _ := windows.NewLazySystemDLL("kernel32.dll").NewProc("GetModuleHandleW").Call(0)
		icon := uiCall("LoadIconW", module, 1)
		if icon != 0 {
			uiCall("SendMessageW", hwnd, 0x0080, 0, icon)
			uiCall("SendMessageW", hwnd, 0x0080, 1, icon)
		}
		for _, l := range s.languages {
			uiCall("SendDlgItemMessageW", hwnd, 107, 0x0143, 0, uintptr(unsafe.Pointer(wide(l["name"]))))
			if l["code"] == s.locale["code"] {
				uiCall("SendDlgItemMessageW", hwnd, 107, 0x014E, uintptr(indexLocale(s.languages, l["code"])), 0)
			}
		}
		setText(hwnd, 104, s.command.Root)
		for i, flag := range s.command.Components {
			if flag == '1' {
				uiCall("SendDlgItemMessageW", hwnd, uintptr(109+i), 0x00F1, 1, 0)
			}
		}
		s.refresh(hwnd)
		return 1
	case 0x0111:
		id, notification := int(wp&0xffff), wp>>16
		switch {
		case id == 104 && notification == 0x0300:
			s.refreshStatus(hwnd)
		case id == 107 && notification == 1:
			index := int(int32(uiCall("SendDlgItemMessageW", hwnd, 107, 0x0147, 0, 0)))
			if index >= 0 && index < len(s.languages) {
				s.locale = s.languages[index]
				s.refresh(hwnd)
			}
		case id == 105:
			if folder := browseFolder(hwnd); folder != "" {
				setText(hwnd, 104, folder)
			}
		case id == 112:
			s.start(hwnd, "verify")
		case id == 113:
			s.start(hwnd, "repair")
		case id == 114:
			s.start(hwnd, "install")
		case id == 2 && !s.busy:
			uiCall("EndDialog", hwnd, 1)
		}
		return 1
	case 0x8001:
		err := <-s.completed
		s.busy = false
		for _, id := range []uintptr{104, 105, 107, 109, 110, 111, 112, 113, 114, 2} {
			uiCall("EnableWindow", uiCall("GetDlgItem", hwnd, id), 1)
		}
		if err != nil {
			message(hwnd, s.locale["error_title"], err.Error(), 0x10)
		} else if s.action == "verify" {
			message(hwnd, s.locale["verify"], s.locale["verify_ok"], 0x40)
		} else {
			if message(hwnd, s.locale["title_finished"], s.locale["installed_sub"]+"\n\n"+s.locale["launch_now"]+"?", 0x24) == 6 {
				if err := Launch(s.command.Root); err != nil {
					message(hwnd, "oxDesktop", err.Error(), 0x10)
				}
			}
			s.result = 0
			uiCall("EndDialog", hwnd, 0)
		}
		return 1
	case 0x0010:
		if !s.busy {
			uiCall("EndDialog", hwnd, 1)
		}
		return 1
	}
	return 0
}

func indexLocale(languages []Locale, code string) int {
	for i, l := range languages {
		if l["code"] == code {
			return i
		}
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
	state := &dialogState{archive: archive, command: c, languages: Languages(), locale: GetLocale(SystemLocale()), result: 1, completed: make(chan error, 1)}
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
