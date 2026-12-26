package installer

import (
	"context"
	"errors"
	"fmt"
	"io"
	"net"
	"net/http"
	"time"
)

func fetchComponent(ctx context.Context, url string, limit int64) ([]byte, error) {
	transport := http.DefaultTransport.(*http.Transport).Clone()
	transport.TLSHandshakeTimeout = time.Duration(defaults.TLSTimeoutSeconds) * time.Second
	defer transport.CloseIdleConnections()
	client := &http.Client{Transport: transport, Timeout: time.Duration(defaults.DownloadTimeoutSeconds) * time.Second}
	var last error
	for attempt := 0; attempt < defaults.DownloadAttempts; attempt++ {
		data, err := fetchComponentOnce(ctx, client, url, limit)
		if err == nil {
			return data, nil
		}
		last = err
		var networkError net.Error
		if !errors.As(err, &networkError) {
			return nil, err
		}
		if attempt+1 < defaults.DownloadAttempts {
			select {
			case <-ctx.Done():
				return nil, ctx.Err()
			case <-time.After(time.Duration(attempt+1) * time.Second):
			}
		}
	}
	return nil, last
}

func fetchComponentOnce(ctx context.Context, client *http.Client, url string, limit int64) ([]byte, error) {
	req, err := http.NewRequestWithContext(ctx, http.MethodGet, url, nil)
	if err != nil {
		return nil, err
	}
	req.Header.Set("User-Agent", "oxDesktop-Installer")
	resp, err := client.Do(req)
	if err != nil {
		return nil, err
	}
	defer resp.Body.Close()
	if resp.StatusCode != http.StatusOK {
		return nil, fmt.Errorf("download %s: HTTP %d", url, resp.StatusCode)
	}
	data, err := io.ReadAll(io.LimitReader(resp.Body, limit+1))
	if err != nil {
		return nil, err
	}
	if int64(len(data)) > limit {
		return nil, fmt.Errorf("download exceeds limit: %s", url)
	}
	return data, nil
}
