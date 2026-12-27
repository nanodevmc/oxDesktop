package components

import (
	"fmt"
	"os"
	"path/filepath"
	"strings"

	"github.com/nanodevmc/oxDesktop/tools/go-utils/installer/fs"
)

// Components contains the optional features selected by the user.
type Components struct {
	OCR     bool
	Plugins bool
	Proxy   bool
}

func ParseComponents(list string) (Components, error) {
	var c Components
	if list == "none" {
		return c, nil
	}
	for _, name := range strings.Split(list, ",") {
		switch name {
		case "ocr":
			c.OCR = true
		case "plugins":
			c.Plugins = true
		case "proxy":
			c.Proxy = true
		default:
			return Components{}, fmt.Errorf("unknown component %q", name)
		}
	}
	return c, nil
}

// encode preserves the format used by older installations.
func (c Components) Encode() []byte {
	flag := func(enabled bool) byte {
		if enabled {
			return '1'
		}
		return '0'
	}
	return []byte{flag(c.OCR), flag(c.Plugins), flag(c.Proxy)}
}

func LoadComponents(root string) Components {
	all := Components{OCR: true, Plugins: true, Proxy: true}
	path, err := fs.InstalledInfoPath(root, fs.ComponentsName)
	if err != nil {
		return all
	}
	data, err := os.ReadFile(path)
	if err != nil || len(data) != 3 || strings.Trim(string(data), "01") != "" {
		return all
	}
	return Components{OCR: data[0] == '1', Plugins: data[1] == '1', Proxy: data[2] == '1'}
}

func (c Components) Includes(path string) bool {
	first := strings.Split(filepath.ToSlash(path), "/")[0]
	return c.OCR || !strings.EqualFold(first, "ocr")
}
