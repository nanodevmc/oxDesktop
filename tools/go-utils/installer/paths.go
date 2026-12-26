package installer

import (
	"errors"
	"fmt"
	"os"
	"path"
	"path/filepath"
	"strings"
)

const infoDir = "modules/infos/"
const manifestName = infoDir + "install_manifest.txt"
const componentsName = infoDir + "ox-components.ini"
const versionName = infoDir + "version.txt"
const revisionName = infoDir + "git-revision.txt"
const changelogName = infoDir + "changelog.txt"
const legacyManifestName = "install_manifest.txt"
const legacyComponentsName = "ox-components.ini"

func legacyInfoName(name string) bool {
	switch strings.ToLower(name) {
	case "version.txt", "changelog.txt", "git-revision.txt", legacyManifestName, legacyComponentsName:
		return true
	}
	return false
}

func safeRelative(name string) bool {
	if name == "" || strings.ContainsAny(name, "\\:\x00\r\n") || path.IsAbs(name) || path.Clean(name) != name {
		return false
	}
	parts := strings.Split(name, "/")
	first := strings.ToLower(parts[0])
	if first == "." || first == ".." || first == "tdata" || first == "profiles" || first == "old_logs" ||
		first == legacyManifestName || first == legacyComponentsName || strings.HasPrefix(first, ".ox-install-") ||
		strings.EqualFold(name, manifestName) || strings.EqualFold(name, componentsName) {
		return false
	}
	for _, part := range parts {
		if part == "." || part == ".." || strings.HasSuffix(part, ".") || strings.HasSuffix(part, " ") {
			return false
		}
		base := strings.ToUpper(strings.SplitN(part, ".", 2)[0])
		if base == "CON" || base == "PRN" || base == "AUX" || base == "NUL" ||
			(len(base) == 4 && (strings.HasPrefix(base, "COM") || strings.HasPrefix(base, "LPT")) && base[3] >= '1' && base[3] <= '9') {
			return false
		}
	}
	return true
}

func checkedPath(root, relative string) (string, error) {
	target := filepath.Join(root, filepath.FromSlash(relative))
	rel, err := filepath.Rel(root, target)
	if err != nil || rel == ".." || strings.HasPrefix(rel, ".."+string(filepath.Separator)) {
		return "", fmt.Errorf("path outside installation: %s", relative)
	}
	for current := target; current != root; current = filepath.Dir(current) {
		info, err := os.Lstat(current)
		if err == nil && info.Mode()&os.ModeSymlink != 0 {
			return "", fmt.Errorf("symbolic link in installation: %s", current)
		}
		if err != nil && !errors.Is(err, os.ErrNotExist) {
			return "", err
		}
		if filepath.Dir(current) == current {
			return "", fmt.Errorf("invalid installation path")
		}
	}
	return target, nil
}

func installedInfoPath(root, name string) (string, error) {
	for _, candidate := range []string{name, path.Base(name)} {
		target, err := checkedPath(root, candidate)
		if err != nil {
			return "", err
		}
		if _, err := os.Lstat(target); err == nil {
			return target, nil
		} else if !errors.Is(err, os.ErrNotExist) {
			return "", err
		}
	}
	return checkedPath(root, name)
}

func installRoot(root string, create bool) (string, error) {
	absolute, err := filepath.Abs(root)
	if err != nil || root == "" {
		return "", fmt.Errorf("invalid installation directory")
	}
	if filepath.Dir(absolute) == absolute {
		return "", fmt.Errorf("cannot install into a filesystem root")
	}
	if info, err := os.Lstat(absolute); err == nil && info.Mode()&os.ModeSymlink != 0 {
		return "", fmt.Errorf("installation directory is a symbolic link")
	}
	if create {
		if err := os.MkdirAll(absolute, 0755); err != nil {
			return "", err
		}
	}
	resolved, err := filepath.EvalSymlinks(absolute)
	if err != nil {
		return "", err
	}
	for _, key := range []string{"HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "SystemRoot"} {
		if protected := os.Getenv(key); protected != "" {
			if p, err := filepath.EvalSymlinks(protected); err == nil && strings.EqualFold(resolved, p) {
				return "", fmt.Errorf("refusing protected directory: %s", resolved)
			}
		}
	}
	return resolved, nil
}
