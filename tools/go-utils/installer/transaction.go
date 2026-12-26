package installer

import (
	"context"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"runtime"
	"strings"
)

type change struct {
	target, backup     string
	existed, installed bool
}

func applyStaged(ctx context.Context, root, stage, backup, work string, names []string, options Options, downloaded map[string]string, keep *bool) error {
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
			*keep = true
			return fmt.Errorf("%w; rollback failed, backups in %s: %s", cause, work, strings.Join(failures, "; "))
		}
		return cause
	}
	if !options.Components.OCR || downloaded != nil {
		manifest, err := installedInfoPath(root, manifestName)
		if err != nil {
			return err
		}
		if previous, err := os.ReadFile(manifest); err == nil {
			for _, name := range strings.Split(string(previous), "\n") {
				removeOCR := !options.Components.OCR && strings.HasPrefix(name, "ocr/")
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
