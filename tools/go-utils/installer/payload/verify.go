package payload

import (
	"archive/zip"
	"fmt"
	"hash/crc32"
	"io"
	"os"
	"runtime"
	"sync"
	"time"

	"github.com/nanodevmc/oxDesktop/tools/go-utils/installer/components"
	"github.com/nanodevmc/oxDesktop/tools/go-utils/installer/fs"
	"github.com/nanodevmc/oxDesktop/tools/go-utils/installer/revision"
	"github.com/nanodevmc/oxDesktop/tools/go-utils/installer/settings"
)

// RevisionMismatch describes a verification attempt against a different build.
type RevisionMismatch struct {
	Installed, Installer revision.Revision
	Order                int
	Known                bool
}

func (e *RevisionMismatch) Error() string {
	return fmt.Sprintf("Builds differ (installed: %s, installer: %s)", DisplayBuildDate(e.Installed.Date), DisplayBuildDate(e.Installer.Date))
}

func DisplayBuildDate(date time.Time) string {
	if date.IsZero() {
		return "—"
	}
	return date.Local().Format("02.01.2006")
}

func Verify(archive *zip.Reader, options Options) error {
	files, err := PayloadEntries(archive, options)
	if err != nil {
		return err
	}
	root, err := fs.InstallRoot(options.Root, false)
	if err != nil {
		return err
	}
	image := "oxDesktop.exe"
	if options.Platform == "linux" || options.Platform == "" && runtime.GOOS == "linux" {
		image = "oxDesktop.AppImage"
	}
	if target, err := fs.CheckedPath(root, image); err == nil {
		installed, ok := revision.ReadExecutableRevision(target, image == "oxDesktop.AppImage")
		data, err := fs.ReadPayloadFile(archive, fs.RevisionName)
		bundled, valid := revision.ParseRevisionFile(data)
		if err == nil && ok && valid && installed.Hash != bundled.Hash {
			order, known := revision.CompareRevisions(installed, bundled)
			return &RevisionMismatch{Installed: installed, Installer: bundled, Order: order, Known: known}
		}
	}
	if err := components.VerifyDownloaded(root, files, options.Components); err != nil {
		return err
	}
	results := make([]error, len(files))
	jobs := make(chan int)
	var workers sync.WaitGroup
	for i := 0; i < min(settings.Defaults.VerificationWorkers, runtime.GOMAXPROCS(0), len(files)); i++ {
		workers.Add(1)
		go func() {
			defer workers.Done()
			buffer := make([]byte, settings.Defaults.VerificationBufferBytes)
			for index := range jobs {
				results[index] = verifyFile(root, files[index], buffer)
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

// ZIP already contains the uncompressed size and CRC. Checking the installed
// file against them avoids decompressing the entire installer a second time.
func verifyFile(root string, file *zip.File, buffer []byte) error {
	target, err := fs.CheckedPath(root, file.Name)
	if err != nil {
		return err
	}
	disk, err := os.Open(target)
	if err != nil {
		return fmt.Errorf("verify %s: %w", file.Name, err)
	}
	defer disk.Close()
	info, err := disk.Stat()
	if err != nil || !info.Mode().IsRegular() || uint64(info.Size()) != file.UncompressedSize64 {
		return fmt.Errorf("file missing, unreadable or different: %s", file.Name)
	}
	hash := crc32.NewIEEE()
	if _, err := io.CopyBuffer(hash, disk, buffer); err != nil || hash.Sum32() != file.CRC32 {
		return fmt.Errorf("file missing, unreadable or different: %s", file.Name)
	}
	return nil
}
