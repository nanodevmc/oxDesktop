package installer

import (
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"runtime"
	"strings"
)

func Uninstall(root string) error {
	root, err := installRoot(root, false)
	if err != nil {
		return err
	}
	if err := EnsureClientClosed(root); err != nil {
		return err
	}
	manifest, err := installedInfoPath(root, manifestName)
	if err != nil {
		return err
	}
	data, err := os.ReadFile(manifest)
	if err != nil {
		return fmt.Errorf("cannot read installation manifest: %w", err)
	}
	names := strings.Split(strings.TrimSpace(string(data)), "\n")
	client := "oxDesktop.AppImage"
	if runtime.GOOS == "windows" {
		client = "oxDesktop.exe"
	}
	found := false
	for _, name := range names {
		if name == client {
			found = true
		}
		if name != componentsName && name != legacyComponentsName && !safeRelative(name) {
			return fmt.Errorf("invalid manifest entry: %q", name)
		}
		if _, err := checkedPath(root, name); err != nil {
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
		target, err := checkedPath(root, name)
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
	if err := os.Remove(manifest); err != nil && !errors.Is(err, os.ErrNotExist) {
		return err
	}
	if err := RemoveIntegration(root); err != nil {
		return err
	}
	for _, dir := range dirs {
		os.Remove(dir)
	}
	if runtime.GOOS == "windows" {
		return removeUninstallerAfterExit(root)
	}
	os.Remove(root)
	return nil
}
