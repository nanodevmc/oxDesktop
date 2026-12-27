package install

import (
	"context"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"runtime"
	"strings"

	"github.com/nanodevmc/oxDesktop/tools/go-utils/installer/fs"
	"github.com/nanodevmc/oxDesktop/tools/go-utils/installer/payload"
)

// A transaction moves existing files into a private backup before replacing
// them. Changes are undone in reverse order if any operation fails.
type fileTransaction struct {
	root, stage, backup, work string
	changes                   []fileChange
}

type fileChange struct {
	target, backup     string
	existed, installed bool
}

func (t *fileTransaction) moveAside(name string) (string, error) {
	target, err := fs.CheckedPath(t.root, name)
	if err != nil {
		return "", err
	}
	change := fileChange{target: target, backup: filepath.Join(t.backup, filepath.FromSlash(name))}
	info, err := os.Lstat(target)
	switch {
	case errors.Is(err, os.ErrNotExist):
	case err != nil:
		return "", err
	case !info.Mode().IsRegular():
		return "", fmt.Errorf("not a regular file: %s", target)
	default:
		if err := os.MkdirAll(filepath.Dir(change.backup), 0755); err != nil {
			return "", err
		}
		if err := os.Rename(target, change.backup); err != nil {
			return "", err
		}
		change.existed = true
	}
	t.changes = append(t.changes, change)
	return target, nil
}

func (t *fileTransaction) replace(name string) error {
	target, err := t.moveAside(name)
	if err != nil {
		return err
	}
	if err := os.MkdirAll(filepath.Dir(target), 0755); err != nil {
		return err
	}
	if err := os.Rename(filepath.Join(t.stage, filepath.FromSlash(name)), target); err != nil {
		return err
	}
	t.changes[len(t.changes)-1].installed = true
	return nil
}

func (t *fileTransaction) rollback() error {
	var failures []error
	for i := len(t.changes) - 1; i >= 0; i-- {
		change := t.changes[i]
		if change.installed {
			if err := os.Remove(change.target); err != nil {
				failures = append(failures, err)
			}
		}
		if change.existed {
			if err := os.Rename(change.backup, change.target); err != nil {
				failures = append(failures, err)
			}
		}
	}
	return errors.Join(failures...)
}

func (t *fileTransaction) removeObsolete(options payload.Options, downloaded map[string]string) error {
	if options.Components.OCR && downloaded == nil {
		return nil
	}
	manifest, err := fs.InstalledInfoPath(t.root, fs.ManifestName)
	if err != nil {
		return err
	}
	data, err := os.ReadFile(manifest)
	if errors.Is(err, os.ErrNotExist) {
		return nil
	}
	if err != nil {
		return err
	}
	for _, name := range strings.Split(string(data), "\n") {
		removeOCR := !options.Components.OCR && strings.HasPrefix(name, "ocr/")
		_, retained := downloaded[name]
		removeSDK := downloaded != nil && strings.HasPrefix(name, "python/extera/") && !retained
		if (!removeOCR && !removeSDK) || !fs.SafeRelative(name) {
			continue
		}
		if _, err := t.moveAside(name); err != nil {
			return err
		}
	}
	return nil
}

func (t *fileTransaction) migrateLegacy(options payload.Options) error {
	manifest, err := fs.CheckedPath(t.root, fs.LegacyManifestName)
	if err != nil {
		return err
	}
	data, err := os.ReadFile(manifest)
	if errors.Is(err, os.ErrNotExist) {
		return nil
	}
	if err != nil {
		return err
	}
	var entries []string
	for _, line := range strings.Split(string(data), "\n") {
		entries = append(entries, strings.TrimSpace(line))
	}
	client := "oxDesktop.exe"
	if options.Platform == "linux" || options.Platform == "" && runtime.GOOS == "linux" {
		client = "oxDesktop.AppImage"
	}
	if !containsName(entries, client) {
		return nil
	}
	for _, name := range []string{"version.txt", "changelog.txt", "git-revision.txt", fs.LegacyComponentsName, fs.LegacyManifestName} {
		if name != fs.LegacyManifestName && !containsName(entries, name) {
			continue
		}
		if _, err := t.moveAside(name); err != nil {
			return err
		}
	}
	return nil
}

// commitInstallation returns whether the backup must be kept for recovery.
func commitInstallation(ctx context.Context, root, stage, work string, names []string, options payload.Options, downloaded map[string]string) (bool, error) {
	t := &fileTransaction{root: root, stage: stage, backup: filepath.Join(work, "backup"), work: work}
	err := t.apply(ctx, names, options, downloaded)
	if err == nil {
		return false, nil
	}
	if rollbackErr := t.rollback(); rollbackErr != nil {
		return true, fmt.Errorf("%w; rollback failed, backups in %s: %v", err, work, rollbackErr)
	}
	return false, err
}

func (t *fileTransaction) apply(ctx context.Context, names []string, options payload.Options, downloaded map[string]string) error {
	if err := t.removeObsolete(options, downloaded); err != nil {
		return err
	}
	if err := t.migrateLegacy(options); err != nil {
		return err
	}
	for _, name := range names {
		if err := ctx.Err(); err != nil {
			return err
		}
		if err := t.replace(name); err != nil {
			return err
		}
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
