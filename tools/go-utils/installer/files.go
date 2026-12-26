package installer

import (
	"archive/zip"
	"context"
	"fmt"
	"os"
	"path/filepath"
)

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
	names, err := stagePayload(ctx, root, stage, files, options.Components, downloaded)
	if err != nil {
		return err
	}
	return applyStaged(ctx, root, stage, backup, work, names, options, downloaded, &keep)
}
