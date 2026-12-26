package installer

import (
	"archive/zip"
	"context"
	"encoding/json"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"strings"
)

func stagePayload(ctx context.Context, root, stage string, files []*zip.File, components Components, downloaded map[string]string) ([]string, error) {
	names := make([]string, 0, len(files)+2)
	for _, file := range files {
		if err := ctx.Err(); err != nil {
			return nil, err
		}
		if _, err := checkedPath(root, file.Name); err != nil {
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
	if err := os.MkdirAll(filepath.Join(stage, filepath.FromSlash(infoDir)), 0755); err != nil {
		return nil, err
	}
	if err := os.WriteFile(filepath.Join(stage, filepath.FromSlash(componentsName)), components.encode(), 0600); err != nil {
		return nil, err
	}
	names = append(names, componentsName)
	if downloaded != nil {
		data, err := json.Marshal(downloaded)
		if err != nil {
			return nil, err
		}
		if err := os.WriteFile(filepath.Join(stage, filepath.FromSlash(downloadedManifest)), data, 0600); err != nil {
			return nil, err
		}
		names = append(names, downloadedManifest)
	}
	if err := os.WriteFile(filepath.Join(stage, filepath.FromSlash(manifestName)), []byte(strings.Join(names, "\n")), 0600); err != nil {
		return nil, err
	}
	names = append(names, manifestName)
	return names, nil
}
