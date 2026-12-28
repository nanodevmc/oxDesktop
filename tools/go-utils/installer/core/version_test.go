package core

import (
	"fmt"
	"os"
	"path/filepath"
	"testing"
	"time"

	"github.com/nanodevmc/oxDesktop/tools/go-utils/installer/components"
	"github.com/nanodevmc/oxDesktop/tools/go-utils/installer/revision"
)

func TestVersionParsing(t *testing.T) {
	for input, want := range map[string]string{
		"7.5.1.1 (14.12.2026)":        "7.5.1.1",
		"\ufeffoxDesktop v7.5.1-beta": "7.5.1-beta",
		"v7.5.1(14.12.2026)":          "7.5.1",
	} {
		if got, ok := VersionFromHeader(input); !ok || got != want {
			t.Errorf("%q => %q, %v", input, got, ok)
		}
	}
	for _, input := range []string{"", "Ru:", "7.5.invalid", "7..5"} {
		if _, ok := VersionFromHeader(input); ok {
			t.Errorf("accepted %q", input)
		}
	}
}

func TestDowngrade(t *testing.T) {
	for _, test := range []struct {
		installed, target string
		want              bool
	}{
		{"7.5.1", "7.4.6", true}, {"7.4.6", "7.5.0", false},
		{"7.5.0-beta", "7.5.0", true}, {"7.5.0-beta", "7.5.1", false},
		{"7.5.0", "7.5.0.0", false}, {"7.5.1", "7.5.0.9", true},
	} {
		if got := IsDowngrade(test.installed, test.target); got != test.want {
			t.Errorf("%+v => %v", test, got)
		}
	}
}

func TestRevisionRecords(t *testing.T) {
	date := "2026-12-18T12:00:00Z"
	a, ok := revision.ParseRevision("123456789abc", date)
	if !ok {
		t.Fatal("valid revision rejected")
	}
	for _, hash := range []string{"", "000000000000", "ABCDEF123456", "zzzzzzzzzzzz"} {
		if _, ok := revision.ParseRevision(hash, date); ok {
			t.Errorf("accepted %q", hash)
		}
	}
	b := a
	b.Hash = "abcdef123456"
	if _, known := revision.CompareRevisions(a, b); known {
		t.Fatal("equal dates cannot order different hashes")
	}
	b.Date = b.Date.Add(time.Second)
	if order, known := revision.CompareRevisions(a, b); !known || order != -1 {
		t.Fatal("wrong ordering")
	}
	record := fmt.Sprintf("%s%s|%s]", revision.RevisionPrefix, a.Hash, date)
	path := filepath.Join(t.TempDir(), "client")
	if err := os.WriteFile(path, append(make([]byte, 65530), []byte(record)...), 0600); err != nil {
		t.Fatal(err)
	}
	for _, image := range []bool{false, true} {
		if got, ok := revision.ReadExecutableRevision(path, image); !ok || got.Hash != a.Hash {
			t.Fatalf("image=%v: %+v %v", image, got, ok)
		}
	}
}

func TestComponents(t *testing.T) {
	c, err := components.ParseComponents("ocr,proxy")
	if err != nil || c != (components.Components{OCR: true, Plugins: false, Proxy: true}) {
		t.Fatal(c, err)
	}
	if _, err := components.ParseComponents("ocr,unknown"); err == nil {
		t.Fatal("accepted unknown component")
	}
	c, _ = components.ParseComponents("none")
	if c.Includes("ocr/models/model") || !c.Includes("oxDesktop.exe") {
		t.Fatal("incorrect selection")
	}
}
