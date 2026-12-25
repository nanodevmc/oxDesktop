package bundle

import (
	"archive/zip"
	"embed"
	"fmt"
	"io"
	"io/fs"
)

//go:embed payload/*
var files embed.FS

func Open() (*zip.Reader, error) {
	pl := "payload/client.zip"
	file, err := files.Open(pl)
	if err != nil {
		return nil, fmt.Errorf("installer payload is not bundled: %w", err)
	}
	reader, ok := file.(io.ReaderAt)
	if !ok {
		file.Close()
		return nil, fmt.Errorf("embedded payload is not seekable")
	}
	info, err := fs.Stat(files, pl)
	if err != nil {
		file.Close()
		return nil, err
	}
	archive, err := zip.NewReader(reader, info.Size())
	if err != nil {
		file.Close()
		return nil, err
	}
	return archive, nil
}
