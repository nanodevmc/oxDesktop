package components

import (
	"archive/zip"
	"bytes"
	"context"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"io"
	"os"
	"strings"

	"github.com/nanodevmc/oxDesktop/tools/go-utils/installer/fs"
)

func ComponentArchive(ctx context.Context, files []*zip.File, components Components) ([]*zip.File, map[string]string, error) {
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
	if components.Plugins {
		var err error
		extra, err = sdkFiles(ctx, supported)
		if err != nil {
			return nil, nil, fmt.Errorf("download SDK: %w", err)
		}
	}
	if components.OCR {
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

func VerifyDownloaded(root string, files []*zip.File, components Components) error {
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
	name, err := fs.CheckedPath(root, DownloadedManifest)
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
	if _, ok := hashes["python/extera/extera_host.py"]; components.Plugins && !ok {
		return fmt.Errorf("missing SDK host")
	}
	if _, ok := hashes["ocr/RapidOcrOnnx.exe"]; components.OCR && !ok {
		return fmt.Errorf("missing OCR runtime")
	}
	for name, expected := range hashes {
		if !fs.SafeRelative(name) || !(strings.HasPrefix(name, "python/extera/") || strings.HasPrefix(name, "ocr/")) {
			return fmt.Errorf("invalid downloaded component path %q", name)
		}
		if strings.HasPrefix(name, "ocr/") && !components.OCR || strings.HasPrefix(name, "python/extera/") && !components.Plugins {
			continue
		}
		target, err := fs.CheckedPath(root, name)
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
