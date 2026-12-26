package installer

import (
	"bytes"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"strings"
	"syscall"
	"unsafe"

	"golang.org/x/sys/windows"
	"golang.org/x/sys/windows/registry"
)

const uninstallKey = `Software\Microsoft\Windows\CurrentVersion\Uninstall\oxDesktop`

func systemLocaleCode() string {
	id, _, _ := windows.NewLazySystemDLL("kernel32.dll").NewProc("GetUserDefaultUILanguage").Call()
	switch id & 0x3ff {
	case 0x19:
		return "ru"
	case 0x22:
		return "uk"
	case 0x23:
		return "be"
	case 0x0a:
		return "es"
	}
	return "en"
}

func DefaultRoot() string {
	if key, err := registry.OpenKey(registry.CURRENT_USER, uninstallKey, registry.QUERY_VALUE); err == nil {
		defer key.Close()
		if root, _, err := key.GetStringValue("InstallLocation"); err == nil && root != "" {
			return root
		}
	}
	return filepath.Join(os.Getenv("APPDATA"), "oxDesktop")
}

func EnsureClientClosed(root string) error {
	absolute, err := filepath.Abs(root)
	if err != nil {
		return err
	}
	if resolved, err := filepath.EvalSymlinks(absolute); err == nil {
		absolute = resolved
	}
	target := filepath.Join(absolute, "oxDesktop.exe")
	snapshot, err := windows.CreateToolhelp32Snapshot(windows.TH32CS_SNAPPROCESS, 0)
	if err != nil {
		return err
	}
	defer windows.CloseHandle(snapshot)
	entry := windows.ProcessEntry32{Size: uint32(unsafe.Sizeof(windows.ProcessEntry32{}))}
	err = windows.Process32First(snapshot, &entry)
	for err == nil {
		if strings.EqualFold(windows.UTF16ToString(entry.ExeFile[:]), "oxDesktop.exe") {
			process, openErr := windows.OpenProcess(
				windows.PROCESS_QUERY_LIMITED_INFORMATION, false, entry.ProcessID)
			if openErr == nil {
				var path [32768]uint16
				size := uint32(len(path))
				queryErr := windows.QueryFullProcessImageName(process, 0, &path[0], &size)
				windows.CloseHandle(process)
				if queryErr == nil && strings.EqualFold(
					filepath.Clean(windows.UTF16ToString(path[:size])), target) {
					return fmt.Errorf("close oxDesktop before continuing")
				}
			}
		}
		err = windows.Process32Next(snapshot, &entry)
	}
	if err != windows.ERROR_NO_MORE_FILES {
		return err
	}
	return nil
}

func Integrate(root, version, language string) error {
	key, _, err := registry.CreateKey(registry.CURRENT_USER, uninstallKey, registry.SET_VALUE)
	if err != nil {
		return err
	}
	values := map[string]string{
		"DisplayName": "oxDesktop", "DisplayVersion": version, "InstallLanguage": language,
		"Publisher": "NanoDev", "InstallLocation": root,
		"DisplayIcon":          filepath.Join(root, "oxDesktop.exe"),
		"UninstallString":      fmt.Sprintf("%q", filepath.Join(root, "uninstall.exe")),
		"QuietUninstallString": fmt.Sprintf("%q --silent", filepath.Join(root, "uninstall.exe")),
		"URLInfoAbout":         "https://github.com/nanodevmc/oxDesktop",
	}
	for name, value := range values {
		if err = key.SetStringValue(name, value); err != nil {
			key.Close()
			return err
		}
	}
	for _, name := range []string{"NoModify", "NoRepair"} {
		if err = key.SetDWordValue(name, 1); err != nil {
			key.Close()
			return err
		}
	}
	key.Close()
	locations := []*windows.KNOWNFOLDERID{windows.FOLDERID_Desktop, windows.FOLDERID_Programs}
	for _, location := range locations {
		dir, err := windows.KnownFolderPath(location, 0)
		if err != nil {
			return err
		}
		if location == windows.FOLDERID_Programs {
			dir = filepath.Join(dir, "oxDesktop")
			if err := os.MkdirAll(dir, 0755); err != nil {
				return err
			}
		}
		shortcut := filepath.Join(dir, "oxDesktop.lnk")
		if shortcutTargetsRoot(shortcut, root) {
			continue
		}
		if err := createShortcut(shortcut, filepath.Join(root, "oxDesktop.exe"), root); err != nil {
			return err
		}
	}
	exe, err := windows.UTF16PtrFromString(filepath.Join(root, "oxDesktop.exe"))
	if err == nil {
		windows.NewLazySystemDLL("shell32.dll").NewProc("SHChangeNotify").Call(0x2000, 5, uintptr(unsafe.Pointer(exe)), 0)
	}
	for _, name := range []string{"python311.dll", "vcruntime140.dll", "vcruntime140_1.dll"} {
		old := filepath.Join(root, name)
		info, err := os.Lstat(old)
		if err != nil || !info.Mode().IsRegular() {
			continue
		}
		previous, err := os.ReadFile(old)
		if err != nil {
			continue
		}
		current, err := os.ReadFile(filepath.Join(root, "python", name))
		if err == nil && bytes.Equal(previous, current) {
			os.Remove(old)
		}
	}
	return nil
}

type comObject struct{ vtable *[32]uintptr }

func comCall(object *comObject, index uintptr, args ...uintptr) error {
	method := object.vtable[index]
	result, _, _ := syscall.SyscallN(method, append([]uintptr{uintptr(unsafe.Pointer(object))}, args...)...)
	if int32(result) < 0 {
		return fmt.Errorf("COM error 0x%08x", uint32(result))
	}
	return nil
}

func createShortcut(name, target, root string) error {
	runtime.LockOSThread()
	defer runtime.UnlockOSThread()
	ole := windows.NewLazySystemDLL("ole32.dll")
	hr, _, _ := ole.NewProc("CoInitializeEx").Call(0, 2)
	if int32(hr) < 0 {
		return fmt.Errorf("COM initialization: 0x%08x", uint32(hr))
	}
	defer ole.NewProc("CoUninitialize").Call()
	cls, _ := windows.GUIDFromString("{00021401-0000-0000-C000-000000000046}")
	linkID, _ := windows.GUIDFromString("{000214F9-0000-0000-C000-000000000046}")
	persistID, _ := windows.GUIDFromString("{0000010B-0000-0000-C000-000000000046}")
	var link, persist *comObject
	hr, _, _ = ole.NewProc("CoCreateInstance").Call(uintptr(unsafe.Pointer(&cls)), 0, 1, uintptr(unsafe.Pointer(&linkID)), uintptr(unsafe.Pointer(&link)))
	if int32(hr) < 0 {
		return fmt.Errorf("create shortcut: 0x%08x", uint32(hr))
	}
	defer comCall(link, 2)
	targetW, err := windows.UTF16PtrFromString(target)
	if err != nil {
		return err
	}
	rootW, err := windows.UTF16PtrFromString(root)
	if err != nil {
		return err
	}
	nameW, err := windows.UTF16PtrFromString(name)
	if err != nil {
		return err
	}
	if err = comCall(link, 20, uintptr(unsafe.Pointer(targetW))); err != nil {
		return err
	}
	if err = comCall(link, 9, uintptr(unsafe.Pointer(rootW))); err != nil {
		return err
	}
	if err = comCall(link, 17, uintptr(unsafe.Pointer(targetW)), 0); err != nil {
		return err
	}
	if err = comCall(link, 0, uintptr(unsafe.Pointer(&persistID)), uintptr(unsafe.Pointer(&persist))); err != nil {
		return err
	}
	defer comCall(persist, 2)
	return comCall(persist, 6, uintptr(unsafe.Pointer(nameW)), 1)
}

func RemoveIntegration(root string) error {
	key, err := registry.OpenKey(registry.CURRENT_USER, uninstallKey, registry.QUERY_VALUE)
	if err != nil {
		return nil
	}
	location, _, _ := key.GetStringValue("InstallLocation")
	key.Close()
	if !strings.EqualFold(filepath.Clean(location), filepath.Clean(root)) {
		return nil
	}
	for _, location := range []*windows.KNOWNFOLDERID{windows.FOLDERID_Desktop, windows.FOLDERID_Programs} {
		if dir, err := windows.KnownFolderPath(location, 0); err == nil {
			if location == windows.FOLDERID_Programs {
				dir = filepath.Join(dir, "oxDesktop")
			}
			name := filepath.Join(dir, "oxDesktop.lnk")
			if shortcutTargetsRoot(name, root) {
				os.Remove(name)
			}
			if location == windows.FOLDERID_Programs {
				os.Remove(dir)
			}
		}
	}
	return registry.DeleteKey(registry.CURRENT_USER, uninstallKey)
}

func shortcutTargetsRoot(name, root string) bool {
	runtime.LockOSThread()
	defer runtime.UnlockOSThread()
	ole := windows.NewLazySystemDLL("ole32.dll")
	hr, _, _ := ole.NewProc("CoInitializeEx").Call(0, 2)
	if int32(hr) < 0 {
		return false
	}
	defer ole.NewProc("CoUninitialize").Call()
	cls, _ := windows.GUIDFromString("{00021401-0000-0000-C000-000000000046}")
	linkID, _ := windows.GUIDFromString("{000214F9-0000-0000-C000-000000000046}")
	persistID, _ := windows.GUIDFromString("{0000010B-0000-0000-C000-000000000046}")
	var link, persist *comObject
	hr, _, _ = ole.NewProc("CoCreateInstance").Call(uintptr(unsafe.Pointer(&cls)), 0, 1, uintptr(unsafe.Pointer(&linkID)), uintptr(unsafe.Pointer(&link)))
	if int32(hr) < 0 {
		return false
	}
	defer comCall(link, 2)
	if comCall(link, 0, uintptr(unsafe.Pointer(&persistID)), uintptr(unsafe.Pointer(&persist))) != nil {
		return false
	}
	defer comCall(persist, 2)
	nameW, err := windows.UTF16PtrFromString(name)
	if err != nil || comCall(persist, 5, uintptr(unsafe.Pointer(nameW)), 0) != nil {
		return false
	}
	var target [32768]uint16
	if comCall(link, 3, uintptr(unsafe.Pointer(&target[0])), uintptr(len(target)), 0, 4) != nil {
		return false
	}
	return strings.EqualFold(filepath.Clean(filepath.Dir(windows.UTF16ToString(target[:]))), filepath.Clean(root)) &&
		strings.EqualFold(filepath.Base(windows.UTF16ToString(target[:])), "oxDesktop.exe")
}
func removeUninstallerAfterExit(root string) error {
	quote := func(s string) string { return "'" + strings.ReplaceAll(s, "'", "''") + "'" }
	script := fmt.Sprintf(
		"Wait-Process -Id %d -ErrorAction SilentlyContinue; Remove-Item -LiteralPath %s -Force -ErrorAction SilentlyContinue; try { [IO.Directory]::Delete(%s) } catch {}",
		os.Getpid(), quote(filepath.Join(root, "uninstall.exe")), quote(root))
	cmd := exec.Command("powershell.exe", "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden", "-Command", script)
	hideConsole(cmd)
	return cmd.Start()
}
