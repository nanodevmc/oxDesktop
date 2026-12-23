package installer

import (
	"fmt"
	"os"
	"path/filepath"
	"strings"
)

type Components [3]byte

func ParseComponents(list string) (Components, error) {
	flags := Components{'0', '0', '0'}
	if list == "none" {
		return flags, nil
	}
	for _, name := range strings.Split(list, ",") {
		switch name {
		case "ocr":
			flags[0] = '1'
		case "plugins":
			flags[1] = '1'
		case "proxy":
			flags[2] = '1'
		default:
			return Components{}, fmt.Errorf("unknown component %q", name)
		}
	}
	return flags, nil
}

func LoadComponents(root string) Components {
	path, err := installedInfoPath(root, componentsName)
	if err != nil {
		return Components{'1', '1', '1'}
	}
	data, err := os.ReadFile(path)
	if err == nil && len(data) == 3 && strings.Trim(string(data), "01") == "" {
		return Components{data[0], data[1], data[2]}
	}
	return Components{'1', '1', '1'}
}

func (c Components) Includes(path string) bool {
	first := strings.Split(filepath.ToSlash(path), "/")[0]
	return c[0] == '1' || !strings.EqualFold(first, "ocr")
}
