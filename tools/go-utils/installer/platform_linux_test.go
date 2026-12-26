package installer

import (
	"context"
	"os"
	"path/filepath"
	"testing"
)

func TestLinuxIntegrationPreservesForeignFiles(t *testing.T) {
	t.Setenv("XDG_DATA_HOME", t.TempDir())
	t.Setenv("HOME", t.TempDir())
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

func TestLinuxUninstallKeepsUnmanagedData(t *testing.T) {
	t.Setenv("HOME", t.TempDir())
	t.Setenv("XDG_DATA_HOME", t.TempDir())
	root := filepath.Join(t.TempDir(), "client")
	archive := testArchive(t, [][2]string{
		{"oxDesktop.AppImage", "image"}, {versionName, "7.5.3"}, {revisionName, "revision"},
	})
	if err := Install(context.Background(), archive, Options{Root: root, Components: Components{OCR: true, Plugins: true, Proxy: true}}); err != nil {
		t.Fatal(err)
	}
	profile := filepath.Join(root, "tdata", "profile")
	if err := os.MkdirAll(filepath.Dir(profile), 0755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(profile, []byte("keep"), 0600); err != nil {
		t.Fatal(err)
	}
	if err := Uninstall(root); err != nil {
		t.Fatal(err)
	}
	if _, err := os.Stat(filepath.Join(root, "oxDesktop.AppImage")); !os.IsNotExist(err) {
		t.Fatal("client still installed")
	}
	if data, err := os.ReadFile(profile); err != nil || string(data) != "keep" {
		t.Fatal("lost profile", err)
	}
}
