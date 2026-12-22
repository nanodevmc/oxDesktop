package proxy

import (
	"bytes"
	"testing"
)

func TestParseConfig(t *testing.T) {
	config, err := ParseConfig([]string{"--port", "1443", "--secret", "00112233445566778899aabbccddeeff", "--parent-pid", "42", "--log-file", "proxy.log"})
	if err != nil {
		t.Fatal(err)
	}
	if config.Port != 1443 || config.ParentPID != 42 || config.LogFile != "proxy.log" ||
		!bytes.Equal(config.Secret, []byte{0, 0x11, 0x22, 0x33, 0x44, 0x55, 0x66, 0x77, 0x88, 0x99, 0xaa, 0xbb, 0xcc, 0xdd, 0xee, 0xff}) {
		t.Fatalf("unexpected config: %+v", config)
	}
}

func TestParseConfigRejectsInvalidInput(t *testing.T) {
	for _, args := range [][]string{
		nil, {"--secret"}, {"--secret", "zz"}, {"--secret", "0011"},
		{"--port", "0"}, {"--port", "65536"}, {"--port", "-1"},
		{"--parent-pid", "0"}, {"--parent-pid", "4294967296"},
		{"--log-file", "  "}, {"--unknown", "value"},
	} {
		if _, err := ParseConfig(args); err == nil {
			t.Errorf("accepted %q", args)
		}
	}
}
