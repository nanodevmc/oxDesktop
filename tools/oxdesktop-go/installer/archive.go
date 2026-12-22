package installer

import (
	"archive/zip"
	"fmt"
	"io"
)

func ReadPayloadFile(archive *zip.Reader, name string) ([]byte, error) {
	file, err := archive.Open(name)
	if err != nil {
		return nil, err
	}
	defer file.Close()
	data, err := io.ReadAll(io.LimitReader(file, 1024*1024+1))
	if err == nil && len(data) > 1024*1024 {
		return nil, fmt.Errorf("metadata file too large: %s", name)
	}
	return data, err
}
