package install

import (
	"archive/zip"
	"context"
	"encoding/json"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"strings"

	componentpkg "github.com/nanodevmc/oxDesktop/tools/go-utils/installer/components"
	"github.com/nanodevmc/oxDesktop/tools/go-utils/installer/fs"
)

func stagePayload(ctx context.Context, root, stage string, files []*zip.File, components componentpkg.Components, downloaded map[string]string) ([]string, error) {
	names := make([]string, 0, len(files)+2)
	for _, file := range files {
		if err := ctx.Err(); err != nil {
			return nil, err
		}
		if _, err := fs.CheckedPath(root, file.Name); err != nil {
			return nil, err
		}
		dest := filepath.Join(stage, filepath.FromSlash(file.Name))
		if err := os.MkdirAll(filepath.Dir(dest), 0755); err != nil {
			return nil, err
		}
		src, err := file.Open()
		if err != nil {
			return nil, err
		}
		mode := os.FileMode(0644)
		if file.Mode()&0111 != 0 || file.Name == "oxDesktop.AppImage" {
			mode = 0755
		}
		out, err := os.OpenFile(dest, os.O_CREATE|os.O_EXCL|os.O_WRONLY, mode)
		if err != nil {
			src.Close()
			return nil, err
		}
		size, copyErr := io.Copy(out, src)
		closeErr := out.Close()
		src.Close()
		if copyErr != nil {
			return nil, copyErr
		}
		if closeErr != nil {
			return nil, closeErr
		}
		if uint64(size) != file.UncompressedSize64 {
			return nil, fmt.Errorf("incorrect size: %s", file.Name)
		}
		names = append(names, file.Name)
	}
	if err := os.MkdirAll(filepath.Join(stage, filepath.FromSlash(fs.InfoDir)), 0755); err != nil {
		return nil, err
	}
	if err := os.WriteFile(filepath.Join(stage, filepath.FromSlash(fs.ComponentsName)), components.Encode(), 0600); err != nil {
		return nil, err
	}
	names = append(names, fs.ComponentsName)
	if downloaded != nil {
		data, err := json.Marshal(downloaded)
		if err != nil {
			return nil, err
		}
		if err := os.WriteFile(filepath.Join(stage, filepath.FromSlash(componentpkg.DownloadedManifest)), data, 0600); err != nil {
			return nil, err
		}
		names = append(names, componentpkg.DownloadedManifest)
	}
	if err := os.WriteFile(filepath.Join(stage, filepath.FromSlash(fs.ManifestName)), []byte(strings.Join(names, "\n")), 0600); err != nil {
		return nil, err
	}
	names = append(names, fs.ManifestName)
	return names, nil
}
