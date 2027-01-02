package platform

import (
	"archive/zip"
	"bytes"
	"context"
	"os"
	"os/exec"
	"path/filepath"
	"testing"

	"github.com/nanodevmc/oxDesktop/tools/go-utils/installer/components"
	"github.com/nanodevmc/oxDesktop/tools/go-utils/installer/fs"
	"github.com/nanodevmc/oxDesktop/tools/go-utils/installer/install"
	"github.com/nanodevmc/oxDesktop/tools/go-utils/installer/payload"
)

func TestLinuxIntegrationPreservesForeignFiles(t *testing.T) {
	t.Setenv("XDG_DATA_HOME", t.TempDir())
	config := t.TempDir()
	t.Setenv("XDG_CONFIG_HOME", config)
	t.Setenv("HOME", t.TempDir())
	root := filepath.Join(t.TempDir(), "client with spaces")
	if err := Integrate(root, "1.0", "en"); err != nil {
		t.Fatal(err)
	}
	desktop := filepath.Join(dataHome(), "applications", "oxDesktop.desktop")
	if data, err := os.ReadFile(desktop); err != nil || string(data) != string(desktopEntry(root)) {
		t.Fatal("invalid desktop entry", err)
	}
	entry, err := os.ReadFile(desktop)
	if err != nil {
		t.Fatal("read desktop entry:", err)
	}
	for _, expected := range []string{
		"application/x-oxdesktop-plugin",
		"application/x-oxdesktop-icon-pack",
	} {
		if !bytes.Contains(entry, []byte(expected)) {
			t.Errorf("desktop entry does not register %s", expected)
		}
	}
	if bytes.Contains(entry, []byte("text/x-python")) {
		t.Fatal("desktop entry must not capture every Python source file")
	}
	mime := filepath.Join(dataHome(), "mime", "packages", "oxDesktop.xml")
	mimeData, err := os.ReadFile(mime)
	if err != nil {
		t.Fatal("read MIME registration:", err)
	}
	for _, expected := range []string{
		"<glob pattern=\"*.plugin\"",
		"<glob pattern=\"*.elyx\"",
		"<glob pattern=\"*.eaf\"",
		"<glob pattern=\"*.icons\"",
		"<glob pattern=\"*.icon\"",
	} {
		if !bytes.Contains(mimeData, []byte(expected)) {
			t.Errorf("MIME registration does not contain %s", expected)
		}
	}
	if _, err := exec.LookPath("xdg-mime"); err == nil {
		for _, mime := range []string{
			"application/x-oxdesktop-plugin",
			"application/x-oxdesktop-icon-pack",
		} {
			if value, err := exec.Command("xdg-mime", "query", "default", mime).Output(); err != nil ||
				string(bytes.TrimSpace(value)) != "oxDesktop.desktop" {
				t.Errorf("default handler for %s is %q (error %v)", mime, value, err)
			}
		}
	}
	if err := os.WriteFile(
		filepath.Join(config, "mimeapps.list"),
		[]byte("[Default Applications]\n"+
			"application/x-oxdesktop-plugin=oxDesktop.desktop\n"+
			"application/x-oxdesktop-icon-pack=oxDesktop.desktop\n"),
		0644,
	); err != nil {
		t.Fatal("write explicit default handlers:", err)
	}
	if err := os.WriteFile(desktop, []byte("user changes"), 0644); err != nil {
		t.Fatal(err)
	}
	if err := RemoveIntegration(root); err != nil {
		t.Fatal(err)
	}
	if _, err := exec.LookPath("xdg-mime"); err == nil {
		mimeApps, _ := os.ReadFile(filepath.Join(config, "mimeapps.list"))
		for _, mime := range []string{
			"application/x-oxdesktop-plugin",
			"application/x-oxdesktop-icon-pack",
		} {
			if !bytes.Contains(mimeApps, []byte(mime+"=oxDesktop.desktop")) {
				t.Errorf("user-managed desktop entry lost stored default handler for %s", mime)
			}
		}
	}
	if data, err := os.ReadFile(desktop); err != nil || string(data) != "user changes" {
		t.Fatal("user entry removed", err)
	}
}

func TestLinuxIntegrationRemovesOwnedDefaultHandlers(t *testing.T) {
	t.Setenv("XDG_DATA_HOME", t.TempDir())
	config := t.TempDir()
	t.Setenv("XDG_CONFIG_HOME", config)
	t.Setenv("HOME", t.TempDir())
	if _, err := exec.LookPath("xdg-mime"); err != nil {
		t.Skip("xdg-mime is unavailable")
	}
	root := filepath.Join(t.TempDir(), "client")
	if err := Integrate(root, "1.0", "en"); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(
		filepath.Join(config, "mimeapps.list"),
		[]byte("[Default Applications]\n"+
			"application/x-oxdesktop-plugin=oxDesktop.desktop\n"+
			"application/x-oxdesktop-icon-pack=oxDesktop.desktop\n"),
		0644,
	); err != nil {
		t.Fatal("write explicit default handlers:", err)
	}
	if err := RemoveIntegration(root); err != nil {
		t.Fatal(err)
	}
	mimeApps, _ := os.ReadFile(filepath.Join(config, "mimeapps.list"))
	for _, mime := range []string{
		"application/x-oxdesktop-plugin",
		"application/x-oxdesktop-icon-pack",
	} {
		if bytes.Contains(mimeApps, []byte(mime+"=oxDesktop.desktop")) {
			t.Errorf("removed integration left stale default handler for %s", mime)
		}
	}
}

func TestLinuxUninstallKeepsUnmanagedData(t *testing.T) {
	t.Setenv("HOME", t.TempDir())
	t.Setenv("XDG_DATA_HOME", t.TempDir())
	root := filepath.Join(t.TempDir(), "client")
	archive := testArchive(t, [][2]string{
		{"oxDesktop.AppImage", "image"}, {fs.VersionName, "7.5.3"}, {fs.RevisionName, "revision"},
	})
	if err := install.Install(context.Background(), archive, payload.Options{Root: root, Components: components.Components{OCR: true, Plugins: true, Proxy: true}}); err != nil {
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
