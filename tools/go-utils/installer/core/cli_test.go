package core

import (
	"os"
	"path/filepath"
	"testing"

	"github.com/nanodevmc/oxDesktop/tools/go-utils/installer/components"
	"github.com/nanodevmc/oxDesktop/tools/go-utils/installer/fs"
	"github.com/nanodevmc/oxDesktop/tools/go-utils/installer/platform"
)

func TestParseCommand(t *testing.T) {
	root := t.TempDir()
	c, err := ParseCommand([]string{"/SILENT", "/DIR=" + root, "/COMPONENTS=ocr,proxy", "/WAITPID=123"}, "unused")
	if err != nil || c.Root != root || c.Components != (components.Components{OCR: true, Plugins: false, Proxy: true}) || !c.Silent || c.WaitPID != 123 {
		t.Fatalf("command=%+v error=%v", c, err)
	}
	for _, args := range [][]string{{"--verify", "--repair"}, {"--components=unknown"}, {"--components=none", "--components=ocr"}, {"/WAITPID=0"}, {"--uninstall", "--verify"}, {"--prefix="}} {
		if _, err := ParseCommand(args, root); err == nil {
			t.Errorf("accepted %v", args)
		}
	}
	if err := os.MkdirAll(filepath.Join(root, filepath.FromSlash(fs.InfoDir)), 0755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(root, filepath.FromSlash(fs.ComponentsName)), []byte("010"), 0600); err != nil {
		t.Fatal(err)
	}
	c, err = ParseCommand([]string{"--verify"}, root)
	if err != nil || c.Components != (components.Components{OCR: false, Plugins: true, Proxy: false}) {
		t.Fatalf("%+v %v", c, err)
	}
}

func TestClientUpdaterArguments(t *testing.T) {
	c, err := ParseCommand([]string{
		"/SILENT", "/DIR=" + t.TempDir(), "/WAITPID=123",
		"/SUPPRESSMSGBOXES", "/NORESTART", "/CLOSEAPPLICATIONS", "/RESTARTAPPLICATIONS", "/SP-",
	}, "unused")
	if err != nil || !c.Silent || !c.Restart || c.WaitPID != 123 {
		t.Fatalf("updater arguments rejected: %+v %v", c, err)
	}
}

func TestUninstallRejectsUnsafeManifest(t *testing.T) {
	root := t.TempDir()
	manifest := filepath.Join(root, fs.ManifestName)
	if err := os.MkdirAll(filepath.Dir(manifest), 0755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(manifest, []byte("../outside\ntdata/profile"), 0600); err != nil {
		t.Fatal(err)
	}
	if err := platform.Uninstall(root); err == nil {
		t.Fatal("unsafe manifest accepted")
	}
	if _, err := os.Stat(manifest); err != nil {
		t.Fatal("manifest was removed", err)
	}
}
