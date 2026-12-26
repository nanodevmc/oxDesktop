package pack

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

func Pack(source, destination string) error {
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
	src, err := filepath.Abs(source)
	if err != nil {
		return err
	}
	src, err = filepath.EvalSymlinks(src)
	if err != nil {
		return err
	}
	destDir, err := filepath.Abs(filepath.Dir(destination))
	if err != nil {
		return err
	}
	destDir, err = filepath.EvalSymlinks(destDir)
	if err != nil {
		return err
	}
	rel, err := filepath.Rel(src, filepath.Join(destDir, filepath.Base(destination)))
	if err == nil && rel != ".." && !strings.HasPrefix(rel, ".."+string(filepath.Separator)) {
		return fmt.Errorf("destination must be outside source")
	}
	out, err := os.CreateTemp(destDir, ".ox-pack-*")
	if err != nil {
		return err
	}
	temp := out.Name()
	archive := zip.NewWriter(out)
	archive.RegisterCompressor(zip.Deflate, func(out io.Writer) (io.WriteCloser, error) {
		return flate.NewWriter(out, flate.BestCompression)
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
	if err == nil {
		err = os.Rename(temp, destination)
	}
	if err != nil {
		os.Remove(temp)
	}
	return err
}
