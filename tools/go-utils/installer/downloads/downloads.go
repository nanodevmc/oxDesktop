package downloads

import (
	"context"
	"errors"
	"fmt"
	"io"
	"net"
	"net/http"
	"time"

	"github.com/nanodevmc/oxDesktop/tools/go-utils/installer/settings"
)

type retryableHTTPError struct {
	url    string
	status int
}

func (e *retryableHTTPError) Error() string {
	return fmt.Sprintf("download %s: HTTP %d", e.url, e.status)
}

func FetchComponent(ctx context.Context, url string, limit int64) ([]byte, error) {
	transport := http.DefaultTransport.(*http.Transport).Clone()
	transport.TLSHandshakeTimeout = time.Duration(settings.Defaults.TLSTimeoutSeconds) * time.Second
	defer transport.CloseIdleConnections()
	client := &http.Client{Transport: transport, Timeout: time.Duration(settings.Defaults.DownloadTimeoutSeconds) * time.Second}
	var last error
	for attempt := 0; attempt < settings.Defaults.DownloadAttempts; attempt++ {
		data, err := fetchComponentOnce(ctx, client, url, limit)
		if err == nil {
			return data, nil
		}
		last = err
		var networkError net.Error
		var responseError *retryableHTTPError
		if !errors.As(err, &networkError) && !errors.As(err, &responseError) {
			return nil, err
		}
		if attempt+1 < settings.Defaults.DownloadAttempts {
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
		switch resp.StatusCode {
		case http.StatusTooManyRequests, http.StatusInternalServerError, http.StatusBadGateway, http.StatusServiceUnavailable, http.StatusGatewayTimeout:
			return nil, &retryableHTTPError{url: url, status: resp.StatusCode}
		}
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
