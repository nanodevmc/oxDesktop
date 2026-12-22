package installer

import (
	"fmt"
	"os"
	"path/filepath"
	"runtime"
	"testing"
)

func TestWouldDowngradeSameVersionByCommit(t *testing.T) {
	root := t.TempDir()
	image := "oxDesktop.exe"
	if runtime.GOOS == "linux" {
		image = "oxDesktop.AppImage"
	}
	if err := os.WriteFile(filepath.Join(root, "version.txt"), []byte("7.5.3.1"), 0600); err != nil {
		t.Fatal(err)
	}
	archive := testArchive(t, [][2]string{
		{"version.txt", "7.5.3.1"}, {"git-revision.txt", "123456789abc\n2026-12-18T12:00:00Z\n"},
	})
	for _, tc := range []struct {
		date string
		want bool
	}{
		{"2026-12-19T12:00:00Z", true}, {"2026-12-17T12:00:00Z", false},
	} {
		record := fmt.Sprintf("%sabcdef123456|%s]", revisionPrefix, tc.date)
		if err := os.WriteFile(filepath.Join(root, image), []byte(record), 0600); err != nil {
			t.Fatal(err)
		}
		if got := WouldDowngrade(root, archive); got != tc.want {
			t.Errorf("%s: got %t", tc.date, got)
		}
	}
}
