package installer

import (
	"archive/zip"
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"os"
	"path"
	"path/filepath"
	"runtime"
	"strings"
	"sync"
)

const infoDir = "modules/infos/"
const manifestName = infoDir + "install_manifest.txt"
const componentsName = infoDir + "ox-components.ini"
const versionName = infoDir + "version.txt"
const revisionName = infoDir + "git-revision.txt"
const changelogName = infoDir + "changelog.txt"
const legacyManifestName = "install_manifest.txt"
const legacyComponentsName = "ox-components.ini"

type Options struct {
	Root       string
	Components Components
	Platform   string
}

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

type change struct {
	target, backup     string
	existed, installed bool
}

func Install(ctx context.Context, archive *zip.Reader, options Options) error {
	files, err := payloadEntries(archive, options)
	if err != nil {
		return err
	}
	files, downloaded, err := componentArchive(ctx, files, options.Components)
	if err != nil {
		return err
	}
	root, err := installRoot(options.Root, true)
	if err != nil {
		return err
	}
	var size uint64
	for _, file := range files {
		if ^uint64(0)-size < file.UncompressedSize64 {
			return fmt.Errorf("payload size overflow")
		}
		size += file.UncompressedSize64
	}
	reserve := max(uint64(64*1024*1024), size/10)
	if ^uint64(0)-size < reserve {
		return fmt.Errorf("required space overflow")
	}
	available, err := availableSpace(root)
	if err != nil {
		return fmt.Errorf("check free space: %w", err)
	}
	if available < size+reserve {
		return fmt.Errorf("not enough free space: required %d bytes, available %d", size+reserve, available)
	}
	lock := filepath.Join(root, ".ox-install-lock")
	lockFile, err := os.OpenFile(lock, os.O_CREATE|os.O_EXCL|os.O_WRONLY, 0600)
	if err != nil {
		return fmt.Errorf("installation is already locked: %w", err)
	}
	lockFile.Close()
	defer os.Remove(lock)
	work, err := os.MkdirTemp(root, ".ox-install-")
	if err != nil {
		return err
	}
	keep := false
	defer func() {
		if !keep {
			os.RemoveAll(work)
		}
	}()
	stage, backup := filepath.Join(work, "stage"), filepath.Join(work, "backup")
	names := make([]string, 0, len(files)+2)
	for _, file := range files {
		if err := ctx.Err(); err != nil {
			return err
		}
		if _, err := checkedPath(root, file.Name); err != nil {
			return err
		}
		dest := filepath.Join(stage, filepath.FromSlash(file.Name))
		if err := os.MkdirAll(filepath.Dir(dest), 0755); err != nil {
			return err
		}
		src, err := file.Open()
		if err != nil {
			return err
		}
		mode := os.FileMode(0644)
		if file.Mode()&0111 != 0 || file.Name == "oxDesktop.AppImage" {
			mode = 0755
		}
		out, err := os.OpenFile(dest, os.O_CREATE|os.O_EXCL|os.O_WRONLY, mode)
		if err != nil {
			src.Close()
			return err
		}
		size, copyErr := io.Copy(out, src)
		closeErr := out.Close()
		src.Close()
		if copyErr != nil {
			return copyErr
		}
		if closeErr != nil {
			return closeErr
		}
		if uint64(size) != file.UncompressedSize64 {
			return fmt.Errorf("incorrect size: %s", file.Name)
		}
		names = append(names, file.Name)
	}
	if err := os.MkdirAll(filepath.Join(stage, filepath.FromSlash(infoDir)), 0755); err != nil {
		return err
	}
	if err := os.WriteFile(filepath.Join(stage, filepath.FromSlash(componentsName)), options.Components[:], 0600); err != nil {
		return err
	}
	names = append(names, componentsName)
	if downloaded != nil {
		data, err := json.Marshal(downloaded)
		if err != nil {
			return err
		}
		if err := os.WriteFile(filepath.Join(stage, filepath.FromSlash(downloadedManifest)), data, 0600); err != nil {
			return err
		}
		names = append(names, downloadedManifest)
	}
	if err := os.WriteFile(filepath.Join(stage, filepath.FromSlash(manifestName)), []byte(strings.Join(names, "\n")), 0600); err != nil {
		return err
	}
	names = append(names, manifestName)
	var changes []change
	rollback := func(cause error) error {
		var failures []string
		for i := len(changes) - 1; i >= 0; i-- {
			c := changes[i]
			if c.installed {
				if err := os.Remove(c.target); err != nil {
					failures = append(failures, err.Error())
				}
			}
			if c.existed {
				if err := os.Rename(c.backup, c.target); err != nil {
					failures = append(failures, err.Error())
				}
			}
		}
		if len(failures) != 0 {
			keep = true
			return fmt.Errorf("%w; rollback failed, backups in %s: %s", cause, work, strings.Join(failures, "; "))
		}
		return cause
	}
	if options.Components[0] != '1' || downloaded != nil {
		manifest, err := installedInfoPath(root, manifestName)
		if err != nil {
			return err
		}
		if previous, err := os.ReadFile(manifest); err == nil {
			for _, name := range strings.Split(string(previous), "\n") {
				removeOCR := options.Components[0] != '1' && strings.HasPrefix(name, "ocr/")
				_, retained := downloaded[name]
				removeSDK := downloaded != nil && strings.HasPrefix(name, "python/extera/") && !retained
				if (!removeOCR && !removeSDK) || !safeRelative(name) {
					continue
				}
				target, err := checkedPath(root, name)
				if err != nil {
					return rollback(err)
				}
				if _, err := os.Lstat(target); errors.Is(err, os.ErrNotExist) {
					continue
				} else if err != nil {
					return rollback(err)
				}
				saved := filepath.Join(backup, filepath.FromSlash(name))
				if err := os.MkdirAll(filepath.Dir(saved), 0755); err != nil {
					return rollback(err)
				}
				if err := os.Rename(target, saved); err != nil {
					return rollback(err)
				}
				changes = append(changes, change{target: target, backup: saved, existed: true})
			}
		} else if !errors.Is(err, os.ErrNotExist) {
			return err
		}
	}
	legacyManifest, err := checkedPath(root, legacyManifestName)
	if err != nil {
		return rollback(err)
	}
	if previous, err := os.ReadFile(legacyManifest); err == nil {
		entries := strings.Split(string(previous), "\n")
		for i := range entries {
			entries[i] = strings.TrimSpace(entries[i])
		}
		client := "oxDesktop.exe"
		if options.Platform == "linux" || options.Platform == "" && runtime.GOOS == "linux" {
			client = "oxDesktop.AppImage"
		}
		if containsName(entries, client) {
			for _, name := range []string{"version.txt", "changelog.txt", "git-revision.txt", legacyComponentsName, legacyManifestName} {
				if name != legacyManifestName && !containsName(entries, name) {
					continue
				}
				target, err := checkedPath(root, name)
				if err != nil {
					return rollback(err)
				}
				info, err := os.Lstat(target)
				if errors.Is(err, os.ErrNotExist) {
					continue
				} else if err != nil || !info.Mode().IsRegular() {
					return rollback(fmt.Errorf("invalid legacy metadata: %s", name))
				}
				saved := filepath.Join(backup, name)
				if err := os.MkdirAll(backup, 0755); err != nil {
					return rollback(err)
				}
				if err := os.Rename(target, saved); err != nil {
					return rollback(err)
				}
				changes = append(changes, change{target: target, backup: saved, existed: true})
			}
		}
	} else if !errors.Is(err, os.ErrNotExist) {
		return rollback(err)
	}
	for _, name := range names {
		if err := ctx.Err(); err != nil {
			return rollback(err)
		}
		target, err := checkedPath(root, name)
		if err != nil {
			return rollback(err)
		}
		saved := filepath.Join(backup, filepath.FromSlash(name))
		if err := os.MkdirAll(filepath.Dir(target), 0755); err != nil {
			return rollback(err)
		}
		c := change{target: target, backup: saved}
		if info, err := os.Lstat(target); err == nil {
			if !info.Mode().IsRegular() {
				return rollback(fmt.Errorf("not a regular file: %s", target))
			}
			if err := os.MkdirAll(filepath.Dir(saved), 0755); err != nil {
				return rollback(err)
			}
			if err := os.Rename(target, saved); err != nil {
				return rollback(err)
			}
			c.existed = true
		} else if !errors.Is(err, os.ErrNotExist) {
			return rollback(err)
		}
		changes = append(changes, c)
		if err := os.Rename(filepath.Join(stage, filepath.FromSlash(name)), target); err != nil {
			return rollback(err)
		}
		changes[len(changes)-1].installed = true
	}
	return nil
}

func containsName(names []string, name string) bool {
	for _, candidate := range names {
		if candidate == name {
			return true
		}
	}
	return false
}

func Verify(archive *zip.Reader, options Options) error {
	files, err := payloadEntries(archive, options)
	if err != nil {
		return err
	}
	root, err := installRoot(options.Root, false)
	if err != nil {
		return err
	}
	if err := verifyDownloaded(root, files, options.Components); err != nil {
		return err
	}
	image := "oxDesktop.exe"
	if options.Platform == "linux" || options.Platform == "" && runtime.GOOS == "linux" {
		image = "oxDesktop.AppImage"
	}
	if target, err := checkedPath(root, image); err == nil {
		installed, ok := ReadExecutableRevision(target, image == "oxDesktop.AppImage")
		data, err := ReadPayloadFile(archive, revisionName)
		bundled, valid := ParseRevisionFile(data)
		if err == nil && ok && valid && installed.Hash != bundled.Hash {
			order, known := CompareRevisions(installed, bundled)
			return fmt.Errorf("different commits (installed %s %s, installer %s %s; order %d, known %t)",
				installed.Hash, installed.Date, bundled.Hash, bundled.Date, order, known)
		}
	}
	results := make([]error, len(files))
	jobs := make(chan int)
	var workers sync.WaitGroup
	for i := 0; i < min(4, runtime.GOMAXPROCS(0), len(files)); i++ {
		workers.Add(1)
		go func() {
			defer workers.Done()
			a, b := make([]byte, 65536), make([]byte, 65536)
			for index := range jobs {
				results[index] = verifyFile(root, files[index], a, b)
			}
		}()
	}
	for i := range files {
		jobs <- i
	}
	close(jobs)
	workers.Wait()
	for _, err := range results {
		if err != nil {
			return err
		}
	}
	return nil
}

func verifyFile(root string, file *zip.File, a, b []byte) error {
	target, err := checkedPath(root, file.Name)
	if err != nil {
		return err
	}
	disk, err := os.Open(target)
	if err != nil {
		return fmt.Errorf("verify %s: %w", file.Name, err)
	}
	defer disk.Close()
	expected, err := file.Open()
	if err != nil {
		return err
	}
	defer expected.Close()
	for {
		n, e := io.ReadFull(expected, a)
		m, f := io.ReadFull(disk, b)
		if n != m || !bytes.Equal(a[:n], b[:m]) || (e != nil && e != io.ErrUnexpectedEOF && e != io.EOF) ||
			(f != nil && f != io.ErrUnexpectedEOF && f != io.EOF) {
			return fmt.Errorf("file missing, unreadable or different: %s", file.Name)
		}
		if e != nil {
			return nil
		}
	}
}
