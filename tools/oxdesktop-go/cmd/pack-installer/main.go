package main

import (
	"archive/zip"
	"fmt"
	"io"
	"io/fs"
	"os"
	"path/filepath"
)

func pack(source, destination string) error {
	required := []string{"version.txt", "git-revision.txt"}
	if _, err := os.Stat(filepath.Join(source, "oxDesktop.exe")); err == nil {
		required = append(required, "oxDesktop.exe", "uninstall.exe", "changelog.txt",
			"oxWsProxy.exe", "python/python311.dll", "python/python.manifest", "python/python311.zip",
			"python/extera/extera_host.py", "ocr/RapidOcrOnnx.exe", "ocr/models/det.onnx",
			"ocr/models/cls.onnx", "ocr/models/cyr_rec.onnx", "ocr/models/latin_rec.onnx",
			"ocr/models/cyr_keys.txt", "ocr/models/latin_keys.txt")
	} else {
		required = append(required, "oxDesktop.AppImage")
	}
	for _, name := range required {
		info, err := os.Stat(filepath.Join(source, filepath.FromSlash(name)))
		if err != nil || !info.Mode().IsRegular() || info.Size() == 0 {
			return fmt.Errorf("missing or empty payload file: %s", name)
		}
	}
	out, err := os.Create(destination)
	if err != nil {
		return err
	}
	archive := zip.NewWriter(out)
	err = filepath.WalkDir(source, func(path string, entry fs.DirEntry, walkErr error) error {
		if walkErr != nil {
			return walkErr
		}
		if entry.IsDir() {
			return nil
		}
		if !entry.Type().IsRegular() {
			return fmt.Errorf("non-regular payload file: %s", path)
		}
		relative, err := filepath.Rel(source, path)
		if err != nil {
			return err
		}
		info, err := entry.Info()
		if err != nil {
			return err
		}
		header, err := zip.FileInfoHeader(info)
		if err != nil {
			return err
		}
		header.Name = filepath.ToSlash(relative)
		header.Method = zip.Deflate
		if filepath.Ext(path) == ".AppImage" || filepath.Ext(path) == ".zip" {
			header.Method = zip.Store
		}
		writer, err := archive.CreateHeader(header)
		if err != nil {
			return err
		}
		file, err := os.Open(path)
		if err != nil {
			return err
		}
		defer file.Close()
		_, err = io.Copy(writer, file)
		return err
	})
	if err == nil {
		err = archive.Close()
	}
	closeErr := out.Close()
	if err == nil {
		err = closeErr
	}
	if err != nil {
		os.Remove(destination)
	}
	return err
}

func main() {
	if len(os.Args) != 3 {
		fmt.Fprintln(os.Stderr, "usage: pack-installer SOURCE DESTINATION")
		os.Exit(2)
	}
	if err := pack(os.Args[1], os.Args[2]); err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
}
