package platform

import (
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"runtime"
	"strings"

	"github.com/nanodevmc/oxDesktop/tools/go-utils/installer/fs"
	"github.com/nanodevmc/oxDesktop/tools/go-utils/installer/process"
)

func Uninstall(root string) error {
	root, err := fs.InstallRoot(root, false)
	if err != nil {
		return err
	}
	if err := EnsureClientClosed(root); err != nil {
		return err
	}
	unlock, err := fs.AcquireInstallationLock(root)
	if err != nil {
		return err
	}
	defer unlock()
	manifest, err := fs.InstalledInfoPath(root, fs.ManifestName)
	if err != nil {
		return err
	}
	data, err := os.ReadFile(manifest)
	if err != nil {
		return fmt.Errorf("cannot read installation manifest: %w", err)
	}
	names := strings.Split(strings.TrimSpace(string(data)), "\n")
	for i := range names {
		names[i] = strings.TrimSuffix(names[i], "\r")
	}
	client := "oxDesktop.AppImage"
	if runtime.GOOS == "windows" {
		client = "oxDesktop.exe"
	}
	found := false
	for _, name := range names {
		if name == client {
			found = true
		}
		if name != fs.ComponentsName && name != fs.LegacyComponentsName && !fs.SafeRelative(name) {
			return fmt.Errorf("invalid manifest entry: %q", name)
		}
		if _, err := fs.CheckedPath(root, name); err != nil {
			return err
		}
	}
	if !found {
		return fmt.Errorf("manifest does not identify an oxDesktop installation")
	}
	var dirs []string
	for _, name := range names {
		if name == "uninstall.exe" && runtime.GOOS == "windows" {
			continue
		}
		target, err := fs.CheckedPath(root, name)
		if err != nil {
			return err
		}
		if err := os.Remove(target); err != nil && !errors.Is(err, os.ErrNotExist) {
			return err
		}
		for dir := filepath.Dir(target); dir != root && dir != filepath.Dir(dir); dir = filepath.Dir(dir) {
			dirs = append(dirs, dir)
		}
	}
	if err := RemoveIntegration(root); err != nil {
		return err
	}
	if err := os.Remove(manifest); err != nil && !errors.Is(err, os.ErrNotExist) {
		return err
	}
	for _, dir := range dirs {
		os.Remove(dir)
	}
	if runtime.GOOS == "windows" {
		return process.RemoveUninstallerAfterExit(root)
	}
	os.Remove(root)
	return nil
}
