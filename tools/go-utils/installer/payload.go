package installer

import (
	"archive/zip"
	"fmt"
	"os"
	"runtime"
	"strings"
)

type Options struct {
	Root       string
	Components Components
	Platform   string
}

func payloadEntries(archive *zip.Reader, options Options) ([]*zip.File, error) {
	platform := options.Platform
	if platform == "" {
		platform = runtime.GOOS
	}
	seen := make(map[string]bool)
	var files []*zip.File
	for _, file := range archive.File {
		name := strings.TrimSuffix(file.Name, "/")
		if !safeRelative(name) || file.Mode()&os.ModeSymlink != 0 {
			return nil, fmt.Errorf("invalid payload path: %q", file.Name)
		}
		if file.FileInfo().IsDir() {
			continue
		}
		if legacyInfoName(name) {
			return nil, fmt.Errorf("legacy metadata in payload root: %s", name)
		}
		key := name
		if platform == "windows" {
			key = strings.ToLower(key)
		}
		if seen[key] {
			return nil, fmt.Errorf("duplicate payload path: %s", name)
		}
		seen[key] = true
		if options.Components.Includes(name) {
			files = append(files, file)
		}
	}
	required := []string{"oxDesktop.AppImage", versionName, revisionName}
	if platform == "windows" {
		required = []string{"oxDesktop.exe", "uninstall.exe", versionName, changelogName, revisionName}
	} else if platform != "linux" {
		return nil, fmt.Errorf("unsupported platform: %s", platform)
	}
	for _, name := range required {
		found := false
		for _, file := range files {
			if file.Name == name {
				found = true
				break
			}
		}
		if !found {
			return nil, fmt.Errorf("missing required payload file: %s", name)
		}
	}
	return files, nil
}
