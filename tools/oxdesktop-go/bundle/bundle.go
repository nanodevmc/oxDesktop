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
	file, err := files.Open("payload/client.zip")
	if err != nil {
		return nil, fmt.Errorf("installer payload is not bundled: %w", err)
	}
	reader, ok := file.(io.ReaderAt)
	if !ok {
		file.Close()
		return nil, fmt.Errorf("embedded payload is not seekable")
	}
	info, err := fs.Stat(files, "payload/client.zip")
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
