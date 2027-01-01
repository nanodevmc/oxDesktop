package platform

import (
	"path/filepath"
	"golang.org/x/sys/windows"
	"golang.org/x/sys/windows/registry"
)

func associatePackages(root string, remove bool) error {
	const classes = `Software\Classes\`
	const id = "oxDesktop.Package"
	const command = id + `\shell\open\command`
	defer windows.NewLazySystemDLL("shell32.dll").NewProc("SHChangeNotify").Call(0x08000000, 0, 0, 0)
	change := func(path, name, value string, preserve bool) error {
		if remove {
			key, err := registry.OpenKey(registry.CURRENT_USER, classes + path, registry.QUERY_VALUE|registry.SET_VALUE)
			if err == registry.ErrNotExist { return nil }
			if err != nil {
				return err
			}
			defer key.Close()
			if current, _, err := key.GetStringValue(name); err == nil && current == value {
				return key.DeleteValue(name)
			}
			return nil
		}
		key, _, err := registry.CreateKey(registry.CURRENT_USER, classes + path, registry.QUERY_VALUE|registry.SET_VALUE)
		if err != nil {
			return err
		}
		defer key.Close()
		if preserve {
			if current, _, err := key.GetStringValue(name); err == nil && current != "" {
				return nil
			}
		}
		return key.SetStringValue(name, value)
	}
	if err := change(command, "", `"` + filepath.Join(root, "oxDesktop.exe") + `" -- "%1"`, false); err != nil {
		return err
	}
	for _, ext := range []string{".icons", ".icon", ".plugin", ".elyx", ".eaf", ".py", ".zip"} {
		if err := change(ext + `\OpenWithProgids`, id, "", false); err != nil {
			return err
		}
		if ext != ".py" && ext != ".zip" {
			if err := change(ext, "", id, true); err != nil {
				return err
			}
		}
	}
	if remove {
		for _, path := range []string{command, id + `\shell\open`, id + `\shell`, id} {
			_ = registry.DeleteKey(registry.CURRENT_USER, classes + path)
		}
	}
	return nil
}
