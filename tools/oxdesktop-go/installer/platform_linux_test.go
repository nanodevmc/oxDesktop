package installer

import (
	"os"
	"path/filepath"
	"testing"
)

func TestLinuxIntegrationPreservesForeignFiles(t *testing.T) {
	t.Setenv("XDG_DATA_HOME", t.TempDir())
	root := filepath.Join(t.TempDir(), "client with spaces")
	if err := Integrate(root, "1.0", "en"); err != nil {
		t.Fatal(err)
	}
	desktop := filepath.Join(dataHome(), "applications", "oxDesktop.desktop")
	if data, err := os.ReadFile(desktop); err != nil || string(data) != string(desktopEntry(root)) {
		t.Fatal("invalid desktop entry", err)
	}
	if err := os.WriteFile(desktop, []byte("user changes"), 0644); err != nil {
		t.Fatal(err)
	}
	if err := RemoveIntegration(root); err != nil {
		t.Fatal(err)
	}
	if data, err := os.ReadFile(desktop); err != nil || string(data) != "user changes" {
		t.Fatal("user entry removed", err)
	}
}
