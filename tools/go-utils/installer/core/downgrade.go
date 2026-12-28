package core

import (
	"archive/zip"
	"os"
	"path/filepath"
	"runtime"
	"strings"

	"github.com/nanodevmc/oxDesktop/tools/go-utils/installer/fs"
	"github.com/nanodevmc/oxDesktop/tools/go-utils/installer/revision"
)

func WouldDowngrade(root string, archive *zip.Reader) bool {
	versionPath, err := fs.InstalledInfoPath(root, fs.VersionName)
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
	if CompareVersions(installed, target) != 0 {
		return false
	}
	image := "oxDesktop.exe"
	if runtime.GOOS == "linux" {
		image = "oxDesktop.AppImage"
	}
	current, ok := revision.ReadExecutableRevision(filepath.Join(root, image), runtime.GOOS == "linux")
	if !ok {
		return false
	}
	data, err = fs.ReadPayloadFile(archive, fs.RevisionName)
	if err != nil {
		return false
	}
	bundled, ok := revision.ParseRevisionFile(data)
	if !ok {
		return false
	}
	order, known := revision.CompareRevisions(current, bundled)
	return known && order > 0
}
