package proxy

import (
	"fmt"
	"os"
	"sync"
	"time"
)

type Logger struct {
	file string
	mu   sync.Mutex
}

func NewLogger(file string) *Logger { return &Logger{file: file} }

func (l *Logger) write(level, message string) {
	line := fmt.Sprintf("%s  %-5s oxWsProxy: %s\n", time.Now().UTC().Format("15:04:05"), level, message)
	l.mu.Lock()
	defer l.mu.Unlock()
	out := os.Stdout
	if level == "WARN" {
		out = os.Stderr
	}
	fmt.Fprint(out, line)
	if l.file != "" {
		if file, err := os.OpenFile(l.file, os.O_CREATE|os.O_APPEND|os.O_WRONLY, 0600); err == nil {
			_, _ = file.WriteString(line)
			_ = file.Close()
		}
	}
}

func (l *Logger) Info(format string, args ...any) { l.write("INFO", fmt.Sprintf(format, args...)) }
func (l *Logger) Warn(format string, args ...any) { l.write("WARN", fmt.Sprintf(format, args...)) }
