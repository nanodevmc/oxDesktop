package main

import (
	"archive/zip"
	"compress/flate"
	"fmt"
	"io"
	"io/fs"
	"os"
	"path/filepath"
	"strings"
)

func pack(source, destination string) error {
	required := []string{"modules/infos/version.txt", "modules/infos/git-revision.txt"}
	if _, err := os.Stat(filepath.Join(source, "oxDesktop.exe")); err == nil {
		required = append(required, "oxDesktop.exe", "uninstall.exe", "modules/infos/changelog.txt")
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
	archive.RegisterCompressor(zip.Deflate, func(out io.Writer) (io.WriteCloser, error) {
		return flate.NewWriter(out, flate.DefaultCompression)
	})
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
		switch strings.ToLower(filepath.ToSlash(relative)) {
		case "version.txt", "changelog.txt", "git-revision.txt", "install_manifest.txt", "ox-components.ini":
			return fmt.Errorf("legacy metadata in payload root: %s", relative)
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
		_, err = io.Copy(writer, file)
		closeErr := file.Close()
		if err != nil {
			return err
		}
		return closeErr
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
