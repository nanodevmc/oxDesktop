package installer

import (
	"archive/zip"
	"bytes"
	"context"
	"crypto/ed25519"
	"crypto/sha256"
	"encoding/base64"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net"
	"net/http"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"time"
)

const sdkRelease = "https://github.com/nanodevmc/oxDesktop/releases/download/sdk-latest/"
const sdkPublicKey = "Z/EWT98x81V8naaqJgCTFuY8yZrLwspd1Nhc+z0AnzA="
const sdkCompatibility = infoDir + "sdk-compatibility.json"
const downloadedManifest = infoDir + "downloaded-components.json"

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

func fetchComponent(ctx context.Context, url string, limit int64) ([]byte, error) {
	transport := http.DefaultTransport.(*http.Transport).Clone()
	transport.TLSHandshakeTimeout = 45 * time.Second
	defer transport.CloseIdleConnections()
	client := &http.Client{Transport: transport, Timeout: 3 * time.Minute}
	var last error
	for attempt := 0; attempt < 3; attempt++ {
		data, err := fetchComponentOnce(ctx, client, url, limit)
		if err == nil {
			return data, nil
		}
		last = err
		var networkError net.Error
		if !errors.As(err, &networkError) {
			return nil, err
		}
		if attempt != 2 {
			select {
			case <-ctx.Done():
				return nil, ctx.Err()
			case <-time.After(time.Duration(attempt+1) * time.Second):
			}
		}
	}
	return nil, last
}

func fetchComponentOnce(ctx context.Context, client *http.Client, url string, limit int64) ([]byte, error) {
	req, err := http.NewRequestWithContext(ctx, http.MethodGet, url, nil)
	if err != nil {
		return nil, err
	}
	req.Header.Set("User-Agent", "oxDesktop-Installer")
	resp, err := client.Do(req)
	if err != nil {
		return nil, err
	}
	defer resp.Body.Close()
	if resp.StatusCode != http.StatusOK {
		return nil, fmt.Errorf("download %s: HTTP %d", url, resp.StatusCode)
	}
	data, err := io.ReadAll(io.LimitReader(resp.Body, limit+1))
	if err != nil {
		return nil, err
	}
	if int64(len(data)) > limit {
		return nil, fmt.Errorf("download exceeds limit: %s", url)
	}
	return data, nil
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
		if !safeRelative(name) || err != nil || len(decoded) != 32 {
			return m, fmt.Errorf("invalid SDK file %q", name)
		}
	}
	return m, nil
}

func sdkFiles(ctx context.Context, supported compatibility) (map[string][]byte, error) {
	manifest, err := fetchComponent(ctx, sdkRelease+"oxdesktop-sdk.json", 65536)
	if err != nil {
		return nil, err
	}
	key, _ := base64.StdEncoding.DecodeString(sdkPublicKey)
	m, err := verifySDK(manifest, key, supported)
	if err != nil {
		return nil, err
	}
	data, err := fetchComponent(ctx, sdkRelease+"oxdesktop-sdk.zip", 16<<20)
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

type ocrDownload struct{ name, url, sha string }

var ocrDownloads = []ocrDownload{
	{"7zr.exe", "https://www.7-zip.org/a/7zr.exe", "256feca8e274e5da655e2a284fabafd9f554365eb164862089dacd4e8276d282"},
	{"rapid.7z", "https://github.com/RapidAI/RapidOcrOnnx/releases/download/1.2.3/windows-bin-vs2022-mt.7z", "f7c768b842aa950586ef93b7230c1dcba4397adce7911e95fd87536d7c340ded"},
	{"models/det.onnx", "https://huggingface.co/monkt/paddleocr-onnx/resolve/main/detection/v3/det.onnx", "ee40e80071ba3a320d4efda75f3e22047a7d049e9bf7bcaaf9daea23fc21b935"},
	{"models/cls.onnx", "https://huggingface.co/monkt/paddleocr-onnx/resolve/main/preprocessing/textline-orientation/PP-LCNet_x1_0_textline_ori.onnx", "34ec07c0bcd591da2ae6651924a1d8fb85f7ca60ac9a58ac417ecf12a5fc1e1a"},
	{"models/cyr_rec.onnx", "https://huggingface.co/PaddlePaddle/cyrillic_PP-OCRv5_mobile_rec_onnx/resolve/main/inference.onnx", "5371ee1ddaa7983cc62d0818d99e982b6804638c85e4f960d59a574094e172e5"},
	{"models/latin_rec.onnx", "https://huggingface.co/PaddlePaddle/latin_PP-OCRv5_mobile_rec_onnx/resolve/main/inference.onnx", "7888113072263cb471b93f66dd5e2ad70548dc526fa1ace760d0d973dd121498"},
	{"cyr.yml", "https://huggingface.co/PaddlePaddle/cyrillic_PP-OCRv5_mobile_rec_onnx/resolve/main/inference.yml", "5c76cc91fa98410178a09f498db10050d0ec1634a660053d3005ab7be581f501"},
	{"latin.yml", "https://huggingface.co/PaddlePaddle/latin_PP-OCRv5_mobile_rec_onnx/resolve/main/inference.yml", "0bbe984570f597af3638e50bdf2e8276f3ab26a61966096538b3b0d1849f5c84"},
}

func extractKeys(data []byte) ([]byte, error) {
	var keys []string
	active := false
	for _, line := range strings.Split(strings.ReplaceAll(string(data), "\r\n", "\n"), "\n") {
		if strings.TrimSpace(line) == "character_dict:" {
			active = true
			continue
		}
		if !active {
			continue
		}
		if !strings.HasPrefix(line, "  - ") {
			break
		}
		value := line[4:]
		if len(value) >= 2 && value[0] == '\'' && value[len(value)-1] == '\'' {
			value = strings.ReplaceAll(value[1:len(value)-1], "''", "'")
		} else if len(value) >= 2 && value[0] == '"' && value[len(value)-1] == '"' {
			value = value[1 : len(value)-1]
		}
		keys = append(keys, value)
	}
	if len(keys) == 0 {
		return nil, fmt.Errorf("empty OCR character dictionary")
	}
	return []byte(strings.Join(keys, "\n") + "\n"), nil
}

func ocrFiles(ctx context.Context) (map[string][]byte, error) {
	work, err := os.MkdirTemp("", "ox-ocr-")
	if err != nil {
		return nil, err
	}
	defer os.RemoveAll(work)
	files := make(map[string][]byte)
	for _, item := range ocrDownloads {
		b, err := fetchComponent(ctx, item.url, 64<<20)
		if err != nil {
			return nil, err
		}
		if digest(b) != item.sha {
			return nil, fmt.Errorf("OCR checksum mismatch: %s", item.name)
		}
		switch item.name {
		case "7zr.exe", "rapid.7z":
			if err := os.WriteFile(filepath.Join(work, item.name), b, 0600); err != nil {
				return nil, err
			}
		case "cyr.yml", "latin.yml":
			keys, err := extractKeys(b)
			if err != nil {
				return nil, err
			}
			files["ocr/models/"+strings.TrimSuffix(item.name, ".yml")+"_keys.txt"] = keys
		default:
			files["ocr/"+item.name] = b
		}
	}
	cmd := exec.CommandContext(ctx, filepath.Join(work, "7zr.exe"), "x", "-so", filepath.Join(work, "rapid.7z"), "windows-bin-vs2022-mt/win-BIN-CPU-x64/RapidOcrOnnx.exe")
	binary, err := cmd.Output()
	if err != nil || len(binary) < 1000000 {
		return nil, fmt.Errorf("extract OCR runtime: %v", err)
	}
	files["ocr/RapidOcrOnnx.exe"] = binary
	return files, nil
}

func componentArchive(ctx context.Context, files []*zip.File, components Components) ([]*zip.File, map[string]string, error) {
	var data []byte
	for _, f := range files {
		if f.Name == sdkCompatibility {
			r, err := f.Open()
			if err != nil {
				return nil, nil, err
			}
			data, err = io.ReadAll(io.LimitReader(r, 65537))
			r.Close()
			if err != nil {
				return nil, nil, err
			}
			break
		}
	}
	if data == nil {
		return files, nil, nil
	}
	var supported compatibility
	if err := json.Unmarshal(data, &supported); err != nil {
		return nil, nil, err
	}
	extra := make(map[string][]byte)
	if components[1] == '1' {
		var err error
		extra, err = sdkFiles(ctx, supported)
		if err != nil {
			return nil, nil, fmt.Errorf("download SDK: %w", err)
		}
	}
	if components[0] == '1' {
		ocr, err := ocrFiles(ctx)
		if err != nil {
			return nil, nil, fmt.Errorf("download OCR: %w", err)
		}
		for name, b := range ocr {
			extra[name] = b
		}
	}
	var buf bytes.Buffer
	writer := zip.NewWriter(&buf)
	hashes := make(map[string]string, len(extra))
	for name, b := range extra {
		out, err := writer.Create(name)
		if err != nil {
			return nil, nil, err
		}
		if _, err = out.Write(b); err != nil {
			return nil, nil, err
		}
		hashes[name] = digest(b)
	}
	if err := writer.Close(); err != nil {
		return nil, nil, err
	}
	archive, err := zip.NewReader(bytes.NewReader(buf.Bytes()), int64(buf.Len()))
	if err != nil {
		return nil, nil, err
	}
	return append(files, archive.File...), hashes, nil
}

func verifyDownloaded(root string, files []*zip.File, components Components) error {
	marked := false
	for _, f := range files {
		if f.Name == sdkCompatibility {
			marked = true
			break
		}
	}
	if !marked {
		return nil
	}
	name, err := checkedPath(root, downloadedManifest)
	if err != nil {
		return err
	}
	data, err := os.ReadFile(name)
	if err != nil {
		return fmt.Errorf("read downloaded components: %w", err)
	}
	var hashes map[string]string
	if err = json.Unmarshal(data, &hashes); err != nil || hashes == nil || len(hashes) > 300 {
		return fmt.Errorf("invalid downloaded components manifest")
	}
	if _, ok := hashes["python/extera/extera_host.py"]; components[1] == '1' && !ok {
		return fmt.Errorf("missing SDK host")
	}
	if _, ok := hashes["ocr/RapidOcrOnnx.exe"]; components[0] == '1' && !ok {
		return fmt.Errorf("missing OCR runtime")
	}
	for name, expected := range hashes {
		if !safeRelative(name) || !(strings.HasPrefix(name, "python/extera/") || strings.HasPrefix(name, "ocr/")) {
			return fmt.Errorf("invalid downloaded component path %q", name)
		}
		target, err := checkedPath(root, name)
		if err != nil {
			return err
		}
		file, err := os.Open(target)
		if err != nil {
			return fmt.Errorf("verify %s: %w", name, err)
		}
		hash := sha256.New()
		_, err = io.Copy(hash, file)
		file.Close()
		if err != nil || hex.EncodeToString(hash.Sum(nil)) != expected {
			return fmt.Errorf("downloaded component differs: %s", name)
		}
	}
	return nil
}
