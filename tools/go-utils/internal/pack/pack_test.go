package pack

import (
	"archive/zip"
	"os"
	"path/filepath"
	"testing"
)

func TestPackLinuxPayload(t *testing.T) {
	source := t.TempDir()
	for _, name := range []string{"oxDesktop.AppImage", "modules/infos/version.txt", "modules/infos/git-revision.txt"} {
		path := filepath.Join(source, filepath.FromSlash(name))
		if err := os.MkdirAll(filepath.Dir(path), 0755); err != nil {
			t.Fatal(err)
		}
		if err := os.WriteFile(path, []byte(name), 0755); err != nil {
			t.Fatal(err)
		}
	}
	output := filepath.Join(t.TempDir(), "client.zip")
	if err := Pack(source, output); err != nil {
		t.Fatal(err)
	}
	archive, err := zip.OpenReader(output)
	if err != nil {
		t.Fatal(err)
	}
	defer archive.Close()
	if len(archive.File) != 3 {
		t.Fatalf("got %d entries", len(archive.File))
	}
	for _, file := range archive.File {
		if file.Name == "oxDesktop.AppImage" && file.Method != zip.Store {
			t.Fatal("AppImage should be stored without recompression")
		}
	}
}

func TestPackRejectsIncompletePayload(t *testing.T) {
	output := filepath.Join(t.TempDir(), "client.zip")
	if err := Pack(t.TempDir(), output); err == nil {
		t.Fatal("accepted empty payload")
	}
	if _, err := os.Stat(output); !os.IsNotExist(err) {
		t.Fatal("created incomplete archive")
	}
}

func TestPackWindowsIncludesComponentFilesWithoutFixedNames(t *testing.T) {
	source := t.TempDir()
	for _, name := range []string{
		"oxDesktop.exe", "uninstall.exe", "modules/infos/changelog.txt", "modules/infos/version.txt",
		"modules/infos/git-revision.txt", "python/new-runtime/module.py", "ocr/models/new-model.bin",
	} {
		path := filepath.Join(source, filepath.FromSlash(name))
		if err := os.MkdirAll(filepath.Dir(path), 0755); err != nil {
			t.Fatal(err)
		}
		if err := os.WriteFile(path, []byte(name), 0644); err != nil {
			t.Fatal(err)
		}
	}
	output := filepath.Join(t.TempDir(), "client.zip")
	if err := Pack(source, output); err != nil {
		t.Fatal(err)
	}
	archive, err := zip.OpenReader(output)
	if err != nil {
		t.Fatal(err)
	}
	defer archive.Close()
	for _, name := range []string{"python/new-runtime/module.py", "ocr/models/new-model.bin"} {
		if _, err := archive.Open(name); err != nil {
			t.Errorf("missing component %s: %v", name, err)
		}
	}
}

func TestPackRejectsRootMetadata(t *testing.T) {
	source := t.TempDir()
	for _, name := range []string{"oxDesktop.AppImage", "modules/infos/version.txt", "modules/infos/git-revision.txt", "version.txt"} {
		path := filepath.Join(source, filepath.FromSlash(name))
		if err := os.MkdirAll(filepath.Dir(path), 0755); err != nil {
			t.Fatal(err)
		}
		if err := os.WriteFile(path, []byte(name), 0644); err != nil {
			t.Fatal(err)
		}
	}
	output := filepath.Join(t.TempDir(), "client.zip")
	if err := Pack(source, output); err == nil {
		t.Fatal("accepted duplicate root metadata")
	}
	if _, err := os.Stat(output); !os.IsNotExist(err) {
		t.Fatal("left incomplete archive")
	}
}

func TestPackPreservesDestinationOnFailure(t *testing.T) {
	source := t.TempDir()
	for _, name := range []string{"oxDesktop.AppImage", "modules/infos/version.txt", "modules/infos/git-revision.txt", "version.txt"} {
		path := filepath.Join(source, filepath.FromSlash(name))
		if err := os.MkdirAll(filepath.Dir(path), 0755); err != nil {
			t.Fatal(err)
		}
		if err := os.WriteFile(path, []byte(name), 0644); err != nil {
			t.Fatal(err)
		}
	}
	output := filepath.Join(t.TempDir(), "client.zip")
	if err := os.WriteFile(output, []byte("previous"), 0644); err != nil {
		t.Fatal(err)
	}
	if err := Pack(source, output); err == nil {
		t.Fatal("accepted invalid payload")
	}
	data, err := os.ReadFile(output)
	if err != nil || string(data) != "previous" {
		t.Fatal("previous archive was lost")
	}
	if err := os.Remove(filepath.Join(source, "version.txt")); err != nil {
		t.Fatal(err)
	}
	inside := filepath.Join(source, "client.zip")
	if err := Pack(source, inside); err == nil {
		t.Fatal("accepted destination inside source")
	}
	if _, err := os.Stat(inside); !os.IsNotExist(err) {
		t.Fatal("created archive inside source")
	}
}
