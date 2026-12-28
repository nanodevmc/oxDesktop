package components

import (
	"archive/zip"
	"bytes"
	"context"
	"crypto/ed25519"
	"crypto/sha256"
	"encoding/base64"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"io"
	"os"

	"github.com/nanodevmc/oxDesktop/tools/go-utils/installer/downloads"
	"github.com/nanodevmc/oxDesktop/tools/go-utils/installer/fs"
)

const sdkRelease = "https://github.com/nanodevmc/oxDesktop/releases/download/sdk-latest/"
const sdkPublicKey = "Z/EWT98x81V8naaqJgCTFuY8yZrLwspd1Nhc+z0AnzA="
const sdkCompatibility = fs.InfoDir + "sdk-compatibility.json"
const DownloadedManifest = fs.InfoDir + "downloaded-components.json"

type sdkManifest struct {
	Schema       int               `json:"schema"`
	Version      string            `json:"version"`
	Runtime      int               `json:"runtime_api"`
	SHA          string            `json:"sha256"`
	Files        map[string]string `json:"files"`
	Native       []string          `json:"native_api"`
	Capabilities map[string]int    `json:"capabilities"`
	Signature    string            `json:"signature,omitempty"`
}

type compatibility struct {
	Runtime      int            `json:"runtime_api"`
	Native       []string       `json:"native_api"`
	Capabilities map[string]int `json:"capabilities"`
}

func digest(data []byte) string {
	sum := sha256.Sum256(data)
	return hex.EncodeToString(sum[:])
}

func verifySDK(data []byte, key ed25519.PublicKey, supported compatibility) (sdkManifest, error) {
	var m sdkManifest
	if err := json.Unmarshal(data, &m); err != nil {
		return m, err
	}
	var raw map[string]json.RawMessage
	if err := json.Unmarshal(data, &raw); err != nil {
		return m, err
	}
	sig, err := base64.StdEncoding.DecodeString(m.Signature)
	if err != nil {
		return m, fmt.Errorf("invalid SDK signature")
	}
	delete(raw, "signature")
	var unsigned any
	plain, err := json.Marshal(raw)
	if err != nil {
		return m, err
	}
	if err = json.Unmarshal(plain, &unsigned); err != nil {
		return m, err
	}
	var canonical bytes.Buffer
	enc := json.NewEncoder(&canonical)
	enc.SetEscapeHTML(false)
	if err = enc.Encode(unsigned); err != nil {
		return m, err
	}
	if !ed25519.Verify(key, bytes.TrimSpace(canonical.Bytes()), sig) {
		return m, fmt.Errorf("invalid SDK signature")
	}
	if m.Schema != 2 || m.Runtime != supported.Runtime || len(m.Files) == 0 || len(m.Files) > 256 {
		return m, fmt.Errorf("SDK runtime is incompatible with this client")
	}
	allowed := make(map[string]bool, len(supported.Native))
	for _, name := range supported.Native {
		allowed[name] = true
	}
	for _, name := range m.Native {
		if !allowed[name] {
			return m, fmt.Errorf("SDK requires unavailable API %s", name)
		}
	}
	for name, v := range m.Capabilities {
		if v < 1 || supported.Capabilities[name] < v {
			return m, fmt.Errorf("SDK requires unavailable capability %s", name)
		}
	}
	for name, hash := range m.Files {
		decoded, err := hex.DecodeString(hash)
		if !fs.SafeRelative(name) || err != nil || len(decoded) != 32 {
			return m, fmt.Errorf("invalid SDK file %q", name)
		}
	}
	return m, nil
}

func sdkFiles(ctx context.Context, supported compatibility) (map[string][]byte, error) {
	manifest, err := downloads.FetchComponent(ctx, sdkRelease+"oxdesktop-sdk.json", 65536)
	if err != nil {
		return nil, err
	}
	key, _ := base64.StdEncoding.DecodeString(sdkPublicKey)
	m, err := verifySDK(manifest, key, supported)
	if err != nil {
		return nil, err
	}
	data, err := downloads.FetchComponent(ctx, sdkRelease+"oxdesktop-sdk.zip", 16<<20)
	if err != nil {
		return nil, err
	}
	if digest(data) != m.SHA {
		return nil, fmt.Errorf("SDK archive checksum mismatch")
	}
	archive, err := zip.NewReader(bytes.NewReader(data), int64(len(data)))
	if err != nil {
		return nil, err
	}
	if len(archive.File) != len(m.Files) {
		return nil, fmt.Errorf("unexpected SDK archive entries")
	}
	files := make(map[string][]byte)
	var total uint64
	for _, f := range archive.File {
		expected, ok := m.Files[f.Name]
		if !ok || f.Mode()&os.ModeSymlink != 0 || f.UncompressedSize64 > 4<<20 || files["python/extera/"+f.Name] != nil {
			return nil, fmt.Errorf("invalid SDK archive entry %q", f.Name)
		}
		total += f.UncompressedSize64
		if total > 64<<20 {
			return nil, fmt.Errorf("SDK archive is too large")
		}
		r, err := f.Open()
		if err != nil {
			return nil, err
		}
		b, err := io.ReadAll(io.LimitReader(r, (4<<20)+1))
		r.Close()
		if err != nil {
			return nil, err
		}
		if digest(b) != expected || uint64(len(b)) != f.UncompressedSize64 {
			return nil, fmt.Errorf("SDK file checksum mismatch: %s", f.Name)
		}
		if b == nil {
			b = []byte{}
		}
		files["python/extera/"+f.Name] = b
	}
	return files, nil
}
