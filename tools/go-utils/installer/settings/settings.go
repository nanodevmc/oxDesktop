package settings

import (
	_ "embed"
	"encoding/json"
	"fmt"
)

//go:embed defaults.json
var data []byte

type Config struct {
	MinimumDiskReserveBytes uint64 `json:"minimum_disk_reserve_bytes"`
	DiskReserveDivisor      uint64 `json:"disk_reserve_divisor"`
	DownloadAttempts        int    `json:"download_attempts"`
	DownloadTimeoutSeconds  int    `json:"download_timeout_seconds"`
	TLSTimeoutSeconds       int    `json:"tls_timeout_seconds"`
	OCRDownloadLimitBytes   int64  `json:"ocr_download_limit_bytes"`
	VerificationWorkers     int    `json:"verification_workers"`
	VerificationBufferBytes int    `json:"verification_buffer_bytes"`
}

func Load() Config {
	var c Config
	if err := json.Unmarshal(data, &c); err != nil {
		panic(fmt.Errorf("invalid installer defaults: %w", err))
	}
	if c.DiskReserveDivisor == 0 || c.DownloadAttempts <= 0 || c.VerificationWorkers <= 0 || c.VerificationBufferBytes <= 0 {
		panic("invalid installer limits")
	}
	return c
}
