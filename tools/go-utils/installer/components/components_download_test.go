package components

import (
	"archive/zip"
	"context"
	"crypto/ed25519"
	"encoding/base64"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"testing"

	"github.com/nanodevmc/oxDesktop/tools/go-utils/installer/downloads"
)

func TestSDKSignatureAndCompatibility(t *testing.T) {
	public, private, err := ed25519.GenerateKey(nil)
	if err != nil {
		t.Fatal(err)
	}
	m := sdkManifest{
		Schema: 2, Version: "0.1.15", Runtime: 1,
		SHA: digest([]byte("archive")), Files: map[string]string{"extera_host.py": digest([]byte("host"))},
		Native: []string{"send"}, Capabilities: map[string]int{"messages.send": 1},
	}
	unsigned, err := json.Marshal(m)
	if err != nil {
		t.Fatal(err)
	}
	var fields map[string]any
	if err := json.Unmarshal(unsigned, &fields); err != nil {
		t.Fatal(err)
	}
	unsigned, err = json.Marshal(fields)
	if err != nil {
		t.Fatal(err)
	}
	m.Signature = base64.StdEncoding.EncodeToString(ed25519.Sign(private, unsigned))
	data, err := json.Marshal(m)
	if err != nil {
		t.Fatal(err)
	}
	supported := compatibility{Runtime: 1, Native: []string{"send"}, Capabilities: map[string]int{"messages.send": 1}}
	if _, err := verifySDK(data, public, supported); err != nil {
		t.Fatal(err)
	}
	supported.Native = nil
	if _, err := verifySDK(data, public, supported); err == nil {
		t.Fatal("accepted unsupported native API")
	}
	m.Version = "0.1.16"
	data, err = json.Marshal(m)
	if err != nil {
		t.Fatal(err)
	}
	if _, err := verifySDK(data, public, supported); err == nil {
		t.Fatal("accepted modified manifest")
	}
}

func TestComponentDownloadAndKeys(t *testing.T) {
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		if _, err := w.Write([]byte("12345")); err != nil {
			t.Error(err)
		}
	}))
	defer server.Close()
	if _, err := downloads.FetchComponent(context.Background(), server.URL, 4); err == nil {
		t.Fatal("accepted oversized download")
	}
	keys, err := extractKeys([]byte("other: 1\ncharacter_dict:\n  - 'a'\n  - ''''\nnext: 1\n"))
	if err != nil || string(keys) != "a\n'\n" {
		t.Fatalf("keys %q: %v", keys, err)
	}
	if _, err := extractKeys([]byte("no dictionary")); err == nil {
		t.Fatal("accepted empty dictionary")
	}
}

func TestDownloadedFilesAreVerified(t *testing.T) {
	root := t.TempDir()
	name := "python/extera/extera_host.py"
	for path, data := range map[string][]byte{
		name:               []byte("host"),
		DownloadedManifest: []byte(`{"python/extera/extera_host.py":"` + digest([]byte("host")) + `"}`),
	} {
		target := filepath.Join(root, filepath.FromSlash(path))
		if err := os.MkdirAll(filepath.Dir(target), 0755); err != nil {
			t.Fatal(err)
		}
		if err := os.WriteFile(target, data, 0600); err != nil {
			t.Fatal(err)
		}
	}
	files := []*zip.File{{FileHeader: zip.FileHeader{Name: sdkCompatibility}}}
	if err := VerifyDownloaded(root, files, Components{OCR: false, Plugins: true, Proxy: false}); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(root, filepath.FromSlash(name)), []byte("changed"), 0600); err != nil {
		t.Fatal(err)
	}
	if err := VerifyDownloaded(root, files, Components{OCR: false, Plugins: true, Proxy: false}); err == nil {
		t.Fatal("accepted modified SDK")
	}
}

func TestOfficialComponentDownloads(t *testing.T) {
	if os.Getenv("OXDESKTOP_COMPONENT_NETWORK_TEST") != "1" {
		t.Skip("requires official release downloads")
	}
	data, err := os.ReadFile(os.Getenv("OXDESKTOP_SDK_COMPATIBILITY"))
	if err != nil {
		t.Fatal(err)
	}
	var supported compatibility
	if err := json.Unmarshal(data, &supported); err != nil {
		t.Fatal(err)
	}
	sdk, err := sdkFiles(context.Background(), supported)
	if err != nil {
		t.Fatal(err)
	}
	if len(sdk["python/extera/extera_host.py"]) == 0 {
		t.Fatal("SDK host missing")
	}
	if os.Getenv("OXDESKTOP_OCR_NETWORK_TEST") == "1" {
		ocr, err := ocrFiles(context.Background())
		if err != nil {
			t.Fatal(err)
		}
		for _, name := range []string{"ocr/RapidOcrOnnx.exe", "ocr/models/cyr_keys.txt", "ocr/models/latin_keys.txt"} {
			if len(ocr[name]) == 0 {
				t.Fatalf("missing %s", name)
			}
		}
	}
}
