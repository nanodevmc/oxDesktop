package platform

import (
	"bytes"
	_ "embed"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
)

//go:embed assets/delta_avatar.png
var desktopIcon []byte

func SystemLocaleCode() string {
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
	return []byte("[Desktop Entry]\nVersion=1.0\nType=Application\nName=oxDesktop\nComment=Fast and Secure Telegram Client\nExec=\"" + exe + "\" -- %u\nIcon=oxDesktop\nTerminal=false\nCategories=Network;InstantMessaging;Chat;\nMimeType=x-scheme-handler/tg;application/x-oxdesktop-plugin;application/x-oxdesktop-icon-pack;\nKeywords=tg;telegram;chat;oxdesktop;\n")
}

func integrationFiles(root string) map[string][]byte {
	data := dataHome()
	files := map[string][]byte{
		filepath.Join(data, "mime", "packages", "oxDesktop.xml"): []byte(`<mime-info xmlns="http://www.freedesktop.org/standards/shared-mime-info">
<mime-type type="application/x-oxdesktop-plugin"><comment>oxDesktop plugin package</comment>
<glob pattern="*.plugin"/><glob pattern="*.plugin.zip" weight="90"/>
<glob pattern="*.elyx"/><glob pattern="*.elyx.zip" weight="90"/>
<glob pattern="*.eaf"/><glob pattern="*.eaf.zip" weight="90"/>
</mime-type>
<mime-type type="application/x-oxdesktop-icon-pack"><comment>oxDesktop icon pack</comment>
<glob pattern="*.icons"/><glob pattern="*.icons.zip" weight="90"/>
<glob pattern="*.icon"/><glob pattern="*.icon.zip" weight="90"/>
</mime-type></mime-info>`),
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

func refreshPackageTypes(registerDefaults bool) {
	_ = exec.Command("update-mime-database", filepath.Join(dataHome(), "mime")).Run()
	_ = exec.Command("update-desktop-database", filepath.Join(dataHome(), "applications")).Run()
	if !registerDefaults {
		return
	}
	if _, err := exec.LookPath("xdg-mime"); err != nil {
		return
	}
	for _, mime := range []string{
		"application/x-oxdesktop-plugin",
		"application/x-oxdesktop-icon-pack",
	} {
		current, err := exec.Command("xdg-mime", "query", "default", mime).Output()
		if err == nil && len(bytes.TrimSpace(current)) == 0 {
			_ = exec.Command("xdg-mime", "default", "oxDesktop.desktop", mime).Run()
		}
	}
}

func removeDefaultMimeHandlers() {
	if _, err := exec.LookPath("xdg-mime"); err != nil {
		return
	}
	config, err := os.UserConfigDir()
	if err != nil {
		return
	}
	path := filepath.Join(config, "mimeapps.list")
	data, err := os.ReadFile(path)
	if err != nil {
		return
	}
	for _, mime := range []string{
		"application/x-oxdesktop-plugin",
		"application/x-oxdesktop-icon-pack",
	} {
		data = removeMimeDefault(data, mime)
	}
	_ = os.WriteFile(path, data, 0644)
}

func removeMimeDefault(data []byte, mime string) []byte {
	lines := strings.Split(string(data), "\n")
	section := ""
	kept := make([]string, 0, len(lines))
	for _, line := range lines {
		trimmed := strings.TrimSpace(line)
		if strings.HasPrefix(trimmed, "[") && strings.HasSuffix(trimmed, "]") {
			section = trimmed
		}
		key, value, ok := strings.Cut(trimmed, "=")
		if ok && section == "[Default Applications]" && key == mime {
			apps := strings.Split(value, ";")
			keptApps := apps[:0]
			for _, app := range apps {
				if app != "oxDesktop.desktop" {
					keptApps = append(keptApps, app)
				}
			}
			if len(keptApps) == 0 || len(keptApps) == 1 && keptApps[0] == "" {
				continue
			}
			line = key + "=" + strings.Join(keptApps, ";")
		}
		kept = append(kept, line)
	}
	return []byte(strings.Join(kept, "\n"))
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
	refreshPackageTypes(true)
	return nil
}

func RemoveIntegration(root string) error {
	desktop := filepath.Join(dataHome(), "applications", "oxDesktop.desktop")
	desktopRemoved := false
	for name, content := range integrationFiles(root) {
		if data, err := os.ReadFile(name); err == nil && bytes.Equal(data, content) {
			if err := os.Remove(name); err != nil {
				return err
			}
			if name == desktop {
				desktopRemoved = true
			}
		}
	}
	if desktopRemoved {
		removeDefaultMimeHandlers()
	}
	refreshPackageTypes(false)
	return nil
}
