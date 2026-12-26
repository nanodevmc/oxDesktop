package installer

import (
	"archive/zip"
	"context"
	"fmt"
	"os"
	"path/filepath"
)

// Install prepares a complete replacement before changing installed files.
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
	if err := checkDiskSpace(root, files); err != nil {
		return err
	}
	unlock, err := lockInstallation(root)
	if err != nil {
		return err
	}
	defer unlock()

	work, err := os.MkdirTemp(root, ".ox-install-")
	if err != nil {
		return err
	}
	keepBackup := false
	defer func() {
		if !keepBackup {
			os.RemoveAll(work)
		}
	}()

	stage := filepath.Join(work, "stage")
	names, err := stagePayload(ctx, root, stage, files, options.Components, downloaded)
	if err != nil {
		return err
	}
	keepBackup, err = commitInstallation(ctx, root, stage, work, names, options, downloaded)
	return err
}

func checkDiskSpace(root string, files []*zip.File) error {
	var size uint64
	for _, file := range files {
		if ^uint64(0)-size < file.UncompressedSize64 {
			return fmt.Errorf("payload size overflow")
		}
		size += file.UncompressedSize64
	}
	reserve := max(defaults.MinimumDiskReserveBytes, size/defaults.DiskReserveDivisor)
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
	return nil
}

func lockInstallation(root string) (func(), error) {
	path := filepath.Join(root, ".ox-install-lock")
	file, err := os.OpenFile(path, os.O_CREATE|os.O_EXCL|os.O_WRONLY, 0600)
	if err != nil {
		return nil, fmt.Errorf("installation is already locked: %w", err)
	}
	if err := file.Close(); err != nil {
		os.Remove(path)
		return nil, err
	}
	return func() { os.Remove(path) }, nil
}
