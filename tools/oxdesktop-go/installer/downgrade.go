package installer

import (
	"archive/zip"
	"os"
	"path/filepath"
	"runtime"
	"strings"
)

func WouldDowngrade(root string, archive *zip.Reader) bool {
	versionPath, err := installedInfoPath(root, versionName)
	if err != nil {
		return false
	}
	data, err := os.ReadFile(versionPath)
	if err != nil {
		return false
	}
	header, _, _ := strings.Cut(string(data), "\n")
	installed, ok := VersionFromHeader(header)
	if !ok {
		return false
	}
	target := BundleVersion(archive)
	if IsDowngrade(installed, target) {
		return true
	}
	if compareVersions(installed, target) != 0 {
		return false
	}
	image := "oxDesktop.exe"
	if runtime.GOOS == "linux" {
		image = "oxDesktop.AppImage"
	}
	current, ok := ReadExecutableRevision(filepath.Join(root, image), runtime.GOOS == "linux")
	if !ok {
		return false
	}
	data, err = ReadPayloadFile(archive, revisionName)
	if err != nil {
		return false
	}
	bundled, ok := ParseRevisionFile(data)
	if !ok {
		return false
	}
	order, known := CompareRevisions(current, bundled)
	return known && order > 0
}
