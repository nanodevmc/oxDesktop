package components

import (
	"context"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"strings"

	"github.com/nanodevmc/oxDesktop/tools/go-utils/installer/downloads"
	"github.com/nanodevmc/oxDesktop/tools/go-utils/installer/process"
	"github.com/nanodevmc/oxDesktop/tools/go-utils/installer/settings"
)

type ocrDownload struct{ name, url, sha string }

var ocrDownloads = []ocrDownload{
	{"7zr.exe", "https://www.7-zip.org/a/7zr.exe", "256feca8e274e5da655e2a284fabafd9f554365eb164862089dacd4e8276d282"},
	{"rapid.7z", "https://github.com/RapidAI/RapidOcrOnnx/releases/download/1.2.3/windows-bin-vs2022-mt.7z", "f7c768b842aa950586ef93b7230c1dcba4397adce7911e95fd87536d7c340ded"},
	{"models/det.onnx", "https://huggingface.co/monkt/paddleocr-onnx/resolve/main/detection/v3/det.onnx", "ee40e80071ba3a320d4efda75f3e22047a7d049e9bf7bcaaf9daea23fc21b935"},
	{"models/cls.onnx", "https://huggingface.co/monkt/paddleocr-onnx/resolve/main/preprocessing/textline-orientation/PP-LCNet_x1_0_textline_ori.onnx", "34ec07c0bcd591da2ae6651924a1d8fb85f7ca60ac9a58ac417ecf12a5fc1e1a"},
	{"models/cyr_rec.onnx", "https://huggingface.co/PaddlePaddle/cyrillic_PP-OCRv5_mobile_rec_onnx/resolve/main/inference.onnx", "5371ee1ddaa7983cc62d0818d99e982b6804638c85e4f960d59a574094e172e5"},
	{"models/latin_rec.onnx", "https://huggingface.co/PaddlePaddle/latin_PP-OCRv5_mobile_rec_onnx/resolve/main/inference.onnx", "7888113072263cb471b93f66dd5e2ad70548dc526fa1ace760d0d973dd121498"},
	{"cyr.yml", "https://huggingface.co/PaddlePaddle/cyrillic_PP-OCRv5_mobile_rec_onnx/resolve/main/inference.yml", "5c76cc91fa98410178a09f498db10050d0ec1634a660053d3005ab7be581f501"},
	{"latin.yml", "https://huggingface.co/PaddlePaddle/latin_PP-OCRv5_mobile_rec_onnx/resolve/main/inference.yml", "0bbe984570f597af3638e50bdf2e8276f3ab26a61966096538b3b0d1849f5c84"},
}

func extractKeys(data []byte) ([]byte, error) {
	var keys []string
	active := false
	for _, line := range strings.Split(strings.ReplaceAll(string(data), "\r\n", "\n"), "\n") {
		if strings.TrimSpace(line) == "character_dict:" {
			active = true
			continue
		}
		if !active {
			continue
		}
		if !strings.HasPrefix(line, "  - ") {
			break
		}
		value := line[4:]
		if len(value) >= 2 && value[0] == '\'' && value[len(value)-1] == '\'' {
			value = strings.ReplaceAll(value[1:len(value)-1], "''", "'")
		} else if len(value) >= 2 && value[0] == '"' && value[len(value)-1] == '"' {
			value = value[1 : len(value)-1]
		}
		keys = append(keys, value)
	}
	if len(keys) == 0 {
		return nil, fmt.Errorf("empty OCR character dictionary")
	}
	return []byte(strings.Join(keys, "\n") + "\n"), nil
}

func ocrFiles(ctx context.Context) (map[string][]byte, error) {
	work, err := os.MkdirTemp("", "ox-ocr-")
	if err != nil {
		return nil, err
	}
	defer os.RemoveAll(work)
	files := make(map[string][]byte)
	for _, item := range ocrDownloads {
		b, err := downloads.FetchComponent(ctx, item.url, settings.Defaults.OCRDownloadLimitBytes)
		if err != nil {
			return nil, err
		}
		if digest(b) != item.sha {
			return nil, fmt.Errorf("OCR checksum mismatch: %s", item.name)
		}
		switch item.name {
		case "7zr.exe", "rapid.7z":
			if err := os.WriteFile(filepath.Join(work, item.name), b, 0600); err != nil {
				return nil, err
			}
		case "cyr.yml", "latin.yml":
			keys, err := extractKeys(b)
			if err != nil {
				return nil, err
			}
			files["ocr/models/"+strings.TrimSuffix(item.name, ".yml")+"_keys.txt"] = keys
		default:
			files["ocr/"+item.name] = b
		}
	}
	cmd := exec.CommandContext(ctx, filepath.Join(work, "7zr.exe"), "x", "-so", filepath.Join(work, "rapid.7z"), "windows-bin-vs2022-mt/win-BIN-CPU-x64/RapidOcrOnnx.exe")
	process.HideConsole(cmd)
	binary, err := cmd.Output()
	if err != nil || len(binary) < 1000000 {
		return nil, fmt.Errorf("extract OCR runtime: %v", err)
	}
	files["ocr/RapidOcrOnnx.exe"] = binary
	return files, nil
}
