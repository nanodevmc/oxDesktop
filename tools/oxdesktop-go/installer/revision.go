package installer

import (
	"bytes"
	"io"
	"os"
	"strings"
	"time"
)

const revisionPrefix = "OXDESKTOP_GIT_REVISION_V1["
const revisionLength = len(revisionPrefix) + 12 + 1 + 20 + 1

type Revision struct {
	Hash string
	Date time.Time
}

func ParseRevision(hash, date string) (Revision, bool) {
	if len(hash) != 12 || hash == "000000000000" {
		return Revision{}, false
	}
	for _, c := range hash {
		if !(c >= '0' && c <= '9' || c >= 'a' && c <= 'f') {
			return Revision{}, false
		}
	}
	parsed, err := time.Parse("2006-01-02T15:04:05Z", date)
	if err != nil {
		return Revision{}, false
	}
	return Revision{hash, parsed}, true
}

func ParseRevisionFile(data []byte) (Revision, bool) {
	lines := strings.Split(strings.TrimSpace(string(data)), "\n")
	if len(lines) < 2 {
		return Revision{}, false
	}
	return ParseRevision(strings.TrimSpace(lines[0]), strings.TrimSpace(lines[1]))
}

func parseRecord(data []byte) (Revision, bool) {
	if len(data) != revisionLength || !bytes.HasPrefix(data, []byte(revisionPrefix)) ||
		data[len(revisionPrefix)+12] != '|' || data[len(data)-1] != ']' {
		return Revision{}, false
	}
	start := len(revisionPrefix)
	return ParseRevision(string(data[start:start+12]), string(data[start+13:len(data)-1]))
}

func ReadExecutableRevision(path string, appImage bool) (Revision, bool) {
	file, err := os.Open(path)
	if err != nil {
		return Revision{}, false
	}
	defer file.Close()
	if appImage {
		if _, err := file.Seek(-int64(revisionLength), io.SeekEnd); err != nil {
			return Revision{}, false
		}
		var record [revisionLength]byte
		if _, err := io.ReadFull(file, record[:]); err != nil {
			return Revision{}, false
		}
		return parseRecord(record[:])
	}
	buffer := make([]byte, 65536+revisionLength-1)
	carry := 0
	for {
		n, err := file.Read(buffer[carry:])
		data := buffer[:carry+n]
		for offset := 0; offset+revisionLength <= len(data); {
			i := bytes.Index(data[offset:], []byte(revisionPrefix))
			if i < 0 {
				break
			}
			i += offset
			if i+revisionLength > len(data) {
				break
			}
			if revision, ok := parseRecord(data[i : i+revisionLength]); ok {
				return revision, true
			}
			offset = i + 1
		}
		if err != nil {
			return Revision{}, false
		}
		carry = min(len(data), revisionLength-1)
		copy(buffer[:carry], data[len(data)-carry:])
	}
}

func CompareRevisions(a, b Revision) (int, bool) {
	if a.Hash == b.Hash {
		return 0, true
	}
	if a.Date.Equal(b.Date) {
		return 0, false
	}
	if a.Date.Before(b.Date) {
		return -1, true
	}
	return 1, true
}
