package core

import (
	"archive/zip"
	"bytes"
	"fmt"
	"os"
	"path/filepath"
	"runtime"
	"testing"

	"github.com/nanodevmc/oxDesktop/tools/go-utils/installer/fs"
	"github.com/nanodevmc/oxDesktop/tools/go-utils/installer/revision"
)

func TestWouldDowngradeSameVersionByCommit(t *testing.T) {
	root := t.TempDir()
	image := "oxDesktop.exe"
	if runtime.GOOS == "linux" {
		image = "oxDesktop.AppImage"
	}
	if err := os.WriteFile(filepath.Join(root, "version.txt"), []byte("7.5.4.1"), 0600); err != nil {
		t.Fatal(err)
	}
	archive := testArchive(t, [][2]string{
		{fs.VersionName, "7.5.4.1"}, {fs.RevisionName, "123456789abc\n2026-12-18T12:00:00Z\n"},
	})
	for _, tc := range []struct {
		date string
		want bool
	}{
		{"2026-12-19T12:00:00Z", true}, {"2026-12-17T12:00:00Z", false},
	} {
		record := fmt.Sprintf("%sabcdef123456|%s]", revision.RevisionPrefix, tc.date)
		if err := os.WriteFile(filepath.Join(root, image), []byte(record), 0600); err != nil {
			t.Fatal(err)
		}
		if got := WouldDowngrade(root, archive); got != tc.want {
			t.Errorf("%s: got %t", tc.date, got)
		}
	}
}

func testArchive(t *testing.T, files [][2]string) *zip.Reader {
	t.Helper()
	var data bytes.Buffer
	writer := zip.NewWriter(&data)
	for _, file := range files {
		entry, err := writer.Create(file[0])
		if err != nil {
			t.Fatal(err)
		}
		if _, err := entry.Write([]byte(file[1])); err != nil {
			t.Fatal(err)
		}
	}
	if err := writer.Close(); err != nil {
		t.Fatal(err)
	}
	archive, err := zip.NewReader(bytes.NewReader(data.Bytes()), int64(data.Len()))
	if err != nil {
		t.Fatal(err)
	}
	return archive
}
