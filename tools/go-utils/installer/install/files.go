package install

import (
	"archive/zip"
	"context"
	"fmt"
	"os"
	"path/filepath"

	"github.com/nanodevmc/oxDesktop/tools/go-utils/installer/components"
	"github.com/nanodevmc/oxDesktop/tools/go-utils/installer/fs"
	"github.com/nanodevmc/oxDesktop/tools/go-utils/installer/payload"
	"github.com/nanodevmc/oxDesktop/tools/go-utils/installer/process"
	"github.com/nanodevmc/oxDesktop/tools/go-utils/installer/settings"
)

// Install prepares a complete replacement before changing installed files.
func Install(ctx context.Context, archive *zip.Reader, options payload.Options) error {
	files, err := payload.PayloadEntries(archive, options)
	if err != nil {
		return err
	}
	files, downloaded, err := components.ComponentArchive(ctx, files, options.Components)
	if err != nil {
		return err
	}
	root, err := fs.InstallRoot(options.Root, true)
	if err != nil {
		return err
	}
	if err := checkDiskSpace(root, files); err != nil {
		return err
	}
	unlock, err := LockInstallation(root)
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
	reserve := max(settings.Defaults.MinimumDiskReserveBytes, size/settings.Defaults.DiskReserveDivisor)
	if ^uint64(0)-size < reserve {
		return fmt.Errorf("required space overflow")
	}
	available, err := process.AvailableSpace(root)
	if err != nil {
		return fmt.Errorf("check free space: %w", err)
	}
	if available < size+reserve {
		return fmt.Errorf("not enough free space: required %d bytes, available %d", size+reserve, available)
	}
	return nil
}

func LockInstallation(root string) (func(), error) {
	return fs.AcquireInstallationLock(root)
}
