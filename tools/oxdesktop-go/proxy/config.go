package proxy

import (
	"encoding/hex"
	"fmt"
	"strconv"
	"strings"
)

type Config struct {
	Port      uint16
	Secret    []byte
	ParentPID uint32
	LogFile   string
}

func ParseConfig(args []string) (Config, error) {
	config := Config{Port: 1443}
	for len(args) > 0 {
		key := args[0]
		if len(args) < 2 {
			return Config{}, fmt.Errorf("missing value for %s", key)
		}
		value := args[1]
		args = args[2:]
		switch key {
		case "--port":
			port, err := strconv.ParseUint(value, 10, 16)
			if err != nil || port == 0 {
				return Config{}, fmt.Errorf("--port must be an integer from 1 to 65535")
			}
			config.Port = uint16(port)
		case "--secret":
			secret, err := hex.DecodeString(value)
			if err != nil || len(secret) != 16 {
				return Config{}, fmt.Errorf("--secret must be 32 hexadecimal characters")
			}
			config.Secret = secret
		case "--parent-pid":
			pid, err := strconv.ParseUint(value, 10, 32)
			if err != nil || pid == 0 {
				return Config{}, fmt.Errorf("--parent-pid must be a positive integer")
			}
			config.ParentPID = uint32(pid)
		case "--log-file":
			if strings.TrimSpace(value) == "" {
				return Config{}, fmt.Errorf("--log-file cannot be empty")
			}
			config.LogFile = value
		default:
			return Config{}, fmt.Errorf("unknown argument: %s", key)
		}
	}
	if len(config.Secret) == 0 {
		return Config{}, fmt.Errorf("missing required --secret")
	}
	return config, nil
}
