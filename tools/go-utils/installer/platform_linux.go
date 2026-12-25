package installer

import (
	"bytes"
	_ "embed"
	"fmt"
	"os"
	"path/filepath"
	"strings"
)

//go:embed assets/delta_avatar.png
var desktopIcon []byte

func systemLocaleCode() string {
	for _, key := range []string{"LC_ALL", "LC_MESSAGES", "LANG"} {
		if value := os.Getenv(key); value != "" {
			return strings.ToLower(strings.SplitN(value, "_", 2)[0])
		}
	}
	return "en"
}

func DefaultRoot() string {
	return filepath.Join(dataHome(), "oxDesktop")
}

func EnsureClientClosed(root string) error {
	entries, err := os.ReadDir("/proc")
	if err != nil {
		return err
	}
	for _, entry := range entries {
		if !entry.IsDir() || entry.Name()[0] < '0' || entry.Name()[0] > '9' {
			continue
		}
		exe, err := os.Readlink(filepath.Join("/proc", entry.Name(), "exe"))
		if err != nil {
			continue
		}
		exe = strings.TrimSuffix(exe, " (deleted)")
		if exe == filepath.Join(root, "oxDesktop.AppImage") || exe == filepath.Join(root, ".oxDesktop-bin") {
			return fmt.Errorf("close oxDesktop before continuing")
		}
	}
	return nil
}

func dataHome() string {
	if dir := os.Getenv("XDG_DATA_HOME"); filepath.IsAbs(dir) {
		return dir
	}
	home, _ := os.UserHomeDir()
	return filepath.Join(home, ".local", "share")
}

func desktopEntry(root string) []byte {
	exe := filepath.Join(root, "oxDesktop.AppImage")
	exe = strings.NewReplacer(`\`, `\\`, `"`, `\"`, "`", "\\`", "$", `\$`, "%", "%%").Replace(exe)
	return []byte("[Desktop Entry]\nVersion=1.0\nType=Application\nName=oxDesktop\nComment=Fast and Secure Telegram Client\nExec=\"" + exe + "\" -- %u\nIcon=oxDesktop\nTerminal=false\nCategories=Network;InstantMessaging;Chat;\nMimeType=x-scheme-handler/tg;\nKeywords=tg;telegram;chat;oxdesktop;\n")
}

func integrationFiles(root string) map[string][]byte {
	data := dataHome()
	files := map[string][]byte{
		filepath.Join(data, "applications", "oxDesktop.desktop"):                    desktopEntry(root),
		filepath.Join(data, "icons", "hicolor", "256x256", "apps", "oxDesktop.png"): desktopIcon,
		filepath.Join(data, "pixmaps", "oxDesktop.png"):                             desktopIcon,
	}
	if home, err := os.UserHomeDir(); err == nil {
		desktop := filepath.Join(home, "Desktop")
		if info, err := os.Stat(desktop); err == nil && info.IsDir() {
			files[filepath.Join(desktop, "oxDesktop.desktop")] = desktopEntry(root)
		}
	}
	return files
}

func Integrate(root, version, language string) error {
	for name, content := range integrationFiles(root) {
		if err := os.MkdirAll(filepath.Dir(name), 0755); err != nil {
			return err
		}
		if err := os.WriteFile(name, content, 0644); err != nil {
			return err
		}
	}
	return nil
}

func RemoveIntegration(root string) error {
	for name, content := range integrationFiles(root) {
		if data, err := os.ReadFile(name); err == nil && bytes.Equal(data, content) {
			if err := os.Remove(name); err != nil {
				return err
			}
		}
	}
	return nil
}
