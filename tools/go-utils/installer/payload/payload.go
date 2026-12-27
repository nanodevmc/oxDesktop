package payload

import (
	"archive/zip"
	"fmt"
	"os"
	"runtime"
	"strings"

	"github.com/nanodevmc/oxDesktop/tools/go-utils/installer/components"
	"github.com/nanodevmc/oxDesktop/tools/go-utils/installer/fs"
)

type Options struct {
	Root       string
	Components components.Components
	Platform   string
}

func PayloadEntries(archive *zip.Reader, options Options) ([]*zip.File, error) {
	platform := options.Platform
	if platform == "" {
		platform = runtime.GOOS
	}
	seen := make(map[string]bool)
	var files []*zip.File
	for _, file := range archive.File {
		name := strings.TrimSuffix(file.Name, "/")
		if !fs.SafeRelative(name) || file.Mode()&os.ModeSymlink != 0 {
			return nil, fmt.Errorf("invalid payload path: %q", file.Name)
		}
		if file.FileInfo().IsDir() {
			continue
		}
		if fs.LegacyInfoName(name) {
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
	required := []string{"oxDesktop.AppImage", fs.VersionName, fs.RevisionName}
	if platform == "windows" {
		required = []string{"oxDesktop.exe", "uninstall.exe", fs.VersionName, fs.ChangelogName, fs.RevisionName}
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
