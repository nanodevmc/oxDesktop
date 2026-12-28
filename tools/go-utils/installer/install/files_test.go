package install

import (
	"archive/zip"
	"bytes"
	"context"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"github.com/nanodevmc/oxDesktop/tools/go-utils/installer/components"
	"github.com/nanodevmc/oxDesktop/tools/go-utils/installer/fs"
	"github.com/nanodevmc/oxDesktop/tools/go-utils/installer/payload"
	"github.com/nanodevmc/oxDesktop/tools/go-utils/installer/revision"
)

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

func windowsFixture() [][2]string {
	revisionText := "123456789abc\n2026-12-18T12:00:00Z\n"
	return [][2]string{
		{"oxDesktop.exe", fmt.Sprintf("client%s123456789abc|2026-12-18T12:00:00Z]", revision.RevisionPrefix)},
		{"uninstall.exe", "uninstaller"}, {fs.VersionName, "7.5.3"},
		{fs.ChangelogName, "changes"}, {fs.RevisionName, revisionText},
		{"ocr/model.bin", "model"}, {"python/runtime.bin", "runtime"},
	}
}

func TestInstallVerifyRepairPreservesUserData(t *testing.T) {
	root := filepath.Join(t.TempDir(), "client")
	all, _ := components.ParseComponents("ocr,plugins,proxy")
	options := payload.Options{Root: root, Components: all, Platform: "windows"}
	archive := testArchive(t, windowsFixture())
	if err := Install(context.Background(), archive, options); err != nil {
		t.Fatal(err)
	}
	if err := payload.Verify(archive, options); err != nil {
		t.Fatal(err)
	}
	if err := os.MkdirAll(filepath.Join(root, "tdata"), 0755); err != nil {
		t.Fatal(err)
	}
	profile := filepath.Join(root, "tdata", "profile")
	if err := os.WriteFile(profile, []byte("keep"), 0600); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(root, filepath.FromSlash(fs.VersionName)), []byte("broken"), 0600); err != nil {
		t.Fatal(err)
	}
	if err := payload.Verify(archive, options); err == nil {
		t.Fatal("corruption accepted")
	}
	options.Components, _ = components.ParseComponents("none")
	if err := Install(context.Background(), archive, options); err != nil {
		t.Fatal(err)
	}
	if err := payload.Verify(archive, options); err != nil {
		t.Fatal(err)
	}
	if _, err := os.Stat(filepath.Join(root, "ocr", "model.bin")); !os.IsNotExist(err) {
		t.Fatal("owned OCR file was not removed")
	}
	if data, err := os.ReadFile(profile); err != nil || string(data) != "keep" {
		t.Fatal("profile changed")
	}
}

func TestInstallRejectsUnsafePayload(t *testing.T) {
	for _, name := range []string{"../escape", "/absolute", "tdata/key", "a\\b", "a:stream", "a/../b", "CON.txt", "x. /file"} {
		files := append(windowsFixture(), [2]string{name, "bad"})
		options := payload.Options{Root: filepath.Join(t.TempDir(), "client"), Components: components.Components{OCR: true, Plugins: true, Proxy: true}, Platform: "windows"}
		if err := Install(context.Background(), testArchive(t, files), options); err == nil {
			t.Errorf("accepted %q", name)
		}
	}
}

func TestInstallRollsBackOnConflict(t *testing.T) {
	root := t.TempDir()
	if err := os.WriteFile(filepath.Join(root, "oxDesktop.exe"), []byte("old"), 0600); err != nil {
		t.Fatal(err)
	}
	if err := os.Mkdir(filepath.Join(root, "uninstall.exe"), 0755); err != nil {
		t.Fatal(err)
	}
	options := payload.Options{Root: root, Components: components.Components{OCR: true, Plugins: true, Proxy: true}, Platform: "windows"}
	if err := Install(context.Background(), testArchive(t, windowsFixture()), options); err == nil {
		t.Fatal("expected conflict")
	}
	data, err := os.ReadFile(filepath.Join(root, "oxDesktop.exe"))
	if err != nil || string(data) != "old" {
		t.Fatalf("rollback failed: %q %v", data, err)
	}
}

func TestVerifyDistinguishesOtherCommit(t *testing.T) {
	root := t.TempDir()
	options := payload.Options{Root: root, Components: components.Components{OCR: true, Plugins: true, Proxy: true}, Platform: "windows"}
	archive := testArchive(t, windowsFixture())
	if err := Install(context.Background(), archive, options); err != nil {
		t.Fatal(err)
	}
	other := revision.RevisionPrefix + "abcdef123456|2027-01-01T00:00:00Z]"
	if err := os.WriteFile(filepath.Join(root, "oxDesktop.exe"), []byte(other), 0600); err != nil {
		t.Fatal(err)
	}
	var mismatch *payload.RevisionMismatch
	if err := payload.Verify(archive, options); !errors.As(err, &mismatch) {
		t.Fatalf("unexpected result: %v", err)
	}
}

func TestVerifyManyFilesAndDetectCorruption(t *testing.T) {
	files := windowsFixture()
	for i := 0; i < 32; i++ {
		files = append(files, [2]string{fmt.Sprintf("data/%02d.bin", i), strings.Repeat(fmt.Sprint(i), 40000)})
	}
	options := payload.Options{Root: t.TempDir(), Components: components.Components{OCR: true, Plugins: true, Proxy: true}, Platform: "windows"}
	archive := testArchive(t, files)
	if err := Install(context.Background(), archive, options); err != nil {
		t.Fatal(err)
	}
	if err := payload.Verify(archive, options); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(options.Root, "data", "17.bin"), []byte("damaged"), 0600); err != nil {
		t.Fatal(err)
	}
	if err := payload.Verify(archive, options); err == nil || !strings.Contains(err.Error(), "data/17.bin") {
		t.Fatalf("expected corruption report, got %v", err)
	}
}

func TestInstallMigratesLegacyMetadata(t *testing.T) {
	root := t.TempDir()
	legacy := map[string]string{
		"oxDesktop.exe": "old client", "version.txt": "7.5.1", "changelog.txt": "old changes",
		"git-revision.txt": "old revision", fs.LegacyComponentsName: "111",
		fs.LegacyManifestName: "oxDesktop.exe\nversion.txt\nchangelog.txt\ngit-revision.txt\nox-components.ini\nocr/model.bin",
	}
	for name, data := range legacy {
		if err := os.WriteFile(filepath.Join(root, name), []byte(data), 0600); err != nil {
			t.Fatal(err)
		}
	}
	if err := os.Mkdir(filepath.Join(root, "ocr"), 0755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(root, "ocr", "model.bin"), []byte("old"), 0600); err != nil {
		t.Fatal(err)
	}
	options := payload.Options{Root: root, Components: components.Components{OCR: false, Plugins: true, Proxy: true}, Platform: "windows"}
	archive := testArchive(t, windowsFixture())
	if err := Install(context.Background(), archive, options); err != nil {
		t.Fatal(err)
	}
	for _, name := range []string{"version.txt", "changelog.txt", "git-revision.txt", fs.LegacyComponentsName, fs.LegacyManifestName, "ocr/model.bin"} {
		if _, err := os.Stat(filepath.Join(root, filepath.FromSlash(name))); !os.IsNotExist(err) {
			t.Errorf("legacy file remains: %s (%v)", name, err)
		}
	}
	if got := components.LoadComponents(root); got != options.Components {
		t.Fatalf("components: %v", got)
	}
	if err := payload.Verify(archive, options); err != nil {
		t.Fatal(err)
	}
}

func TestFailedMigrationRestoresLegacyMetadata(t *testing.T) {
	root := t.TempDir()
	for name, data := range map[string]string{
		"oxDesktop.exe": "old client", "version.txt": "7.5.1",
		fs.LegacyManifestName: "oxDesktop.exe\nversion.txt\nox-components.ini", fs.LegacyComponentsName: "111",
	} {
		if err := os.WriteFile(filepath.Join(root, name), []byte(data), 0600); err != nil {
			t.Fatal(err)
		}
	}
	if err := os.Mkdir(filepath.Join(root, "uninstall.exe"), 0755); err != nil {
		t.Fatal(err)
	}
	options := payload.Options{Root: root, Components: components.Components{OCR: true, Plugins: true, Proxy: true}, Platform: "windows"}
	if err := Install(context.Background(), testArchive(t, windowsFixture()), options); err == nil {
		t.Fatal("expected installation conflict")
	}
	for name, want := range map[string]string{"oxDesktop.exe": "old client", "version.txt": "7.5.1", fs.LegacyComponentsName: "111", fs.LegacyManifestName: "oxDesktop.exe\nversion.txt\nox-components.ini"} {
		data, err := os.ReadFile(filepath.Join(root, name))
		if err != nil || string(data) != want {
			t.Errorf("%s: %q, %v", name, data, err)
		}
	}
}

func TestInstallCleansDuplicateLegacyMetadata(t *testing.T) {
	root := t.TempDir()
	options := payload.Options{Root: root, Components: components.Components{OCR: true, Plugins: true, Proxy: true}, Platform: "windows"}
	archive := testArchive(t, windowsFixture())
	if err := Install(context.Background(), archive, options); err != nil {
		t.Fatal(err)
	}
	for name, data := range map[string]string{
		"version.txt": "7.5.1", "changelog.txt": "old", "git-revision.txt": "old",
		fs.LegacyComponentsName: "111", fs.LegacyManifestName: "oxDesktop.exe\r\nversion.txt\r\nchangelog.txt\r\ngit-revision.txt\r\nox-components.ini\r\n",
		"personal.txt": "keep",
	} {
		if err := os.WriteFile(filepath.Join(root, name), []byte(data), 0600); err != nil {
			t.Fatal(err)
		}
	}
	if err := Install(context.Background(), archive, options); err != nil {
		t.Fatal(err)
	}
	for _, name := range []string{"version.txt", "changelog.txt", "git-revision.txt", fs.LegacyComponentsName, fs.LegacyManifestName} {
		if _, err := os.Stat(filepath.Join(root, name)); !os.IsNotExist(err) {
			t.Errorf("legacy file remains: %s (%v)", name, err)
		}
	}
	if data, err := os.ReadFile(filepath.Join(root, "personal.txt")); err != nil || string(data) != "keep" {
		t.Fatalf("personal file changed: %q, %v", data, err)
	}
	if err := payload.Verify(archive, options); err != nil {
		t.Fatal(err)
	}
}

func TestPayloadRejectsRootMetadata(t *testing.T) {
	for _, name := range []string{"version.txt", "changelog.txt", "git-revision.txt", "install_manifest.txt", "ox-components.ini"} {
		t.Run(name, func(t *testing.T) {
			files := append(windowsFixture(), [2]string{name, "duplicate"})
			options := payload.Options{Root: t.TempDir(), Components: components.Components{OCR: true, Plugins: true, Proxy: true}, Platform: "windows"}
			if err := Install(context.Background(), testArchive(t, files), options); err == nil {
				t.Fatal("accepted root metadata")
			}
		})
	}
}
