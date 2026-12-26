package installer

import (
	"archive/zip"
	"bytes"
	"fmt"
	"io"
	"os"
	"runtime"
	"sync"
	"time"
)

// RevisionMismatch describes a verification attempt against a different build.
type RevisionMismatch struct {
	Installed, Installer Revision
	Order                int
	Known                bool
}

func (e *RevisionMismatch) Error() string {
	return fmt.Sprintf("Builds differ (installed: %s, installer: %s)", displayBuildDate(e.Installed.Date), displayBuildDate(e.Installer.Date))
}

func displayBuildDate(date time.Time) string {
	if date.IsZero() {
		return "—"
	}
	return date.Local().Format("02.01.2006")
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
			return &RevisionMismatch{Installed: installed, Installer: bundled, Order: order, Known: known}
		}
	}
	results := make([]error, len(files))
	jobs := make(chan int)
	var workers sync.WaitGroup
	for i := 0; i < min(defaults.VerificationWorkers, runtime.GOMAXPROCS(0), len(files)); i++ {
		workers.Add(1)
		go func() {
			defer workers.Done()
			a, b := make([]byte, defaults.VerificationBufferBytes), make([]byte, defaults.VerificationBufferBytes)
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
