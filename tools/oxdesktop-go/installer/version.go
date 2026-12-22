package installer

import (
	"strconv"
	"strings"
)

func VersionFromHeader(header string) (string, bool) {
	header = strings.TrimSpace(strings.TrimPrefix(header, "\ufeff"))
	header = strings.TrimSpace(strings.TrimPrefix(header, "oxDesktop"))
	fields := strings.Fields(header)
	if len(fields) == 0 {
		return "", false
	}
	token, _, _ := strings.Cut(fields[0], "(")
	token = strings.TrimPrefix(strings.TrimPrefix(token, "v"), "V")
	numeric := strings.FieldsFunc(token, func(r rune) bool { return r == '-' || r == '_' })
	if len(numeric) == 0 || !strings.Contains(numeric[0], ".") {
		return "", false
	}
	for _, part := range strings.Split(numeric[0], ".") {
		if part == "" {
			return "", false
		}
		if _, err := strconv.ParseUint(part, 10, 64); err != nil {
			return "", false
		}
	}
	return token, true
}

func compareVersions(a, b string) int {
	parts := func(v string) []uint64 {
		v = strings.TrimSpace(strings.TrimPrefix(strings.TrimSpace(v), "oxDesktop"))
		v = strings.TrimPrefix(strings.TrimPrefix(v, "v"), "V")
		if index := strings.IndexAny(v, "-_ ("); index >= 0 {
			v = v[:index]
		}
		var result []uint64
		for _, part := range strings.Split(v, ".") {
			if n, err := strconv.ParseUint(part, 10, 64); err == nil {
				result = append(result, n)
			}
		}
		return result
	}
	x, y := parts(a), parts(b)
	for i := 0; i < len(x) || i < len(y); i++ {
		var left, right uint64
		if i < len(x) {
			left = x[i]
		}
		if i < len(y) {
			right = y[i]
		}
		if left > right {
			return 1
		}
		if left < right {
			return -1
		}
	}
	return 0
}

func IsDowngrade(installed, target string) bool {
	order := compareVersions(installed, target)
	if order > 0 {
		return true
	}
	lower := strings.ToLower(installed)
	for _, marker := range []string{"beta", "dev", "alpha", "preview", "rc"} {
		if strings.Contains(lower, marker) {
			return order >= 0
		}
	}
	return false
}
