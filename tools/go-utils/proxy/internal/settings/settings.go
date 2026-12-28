package settings

import (
	_ "embed"
	"encoding/json"
	"fmt"
	"time"
)

//go:embed defaults.json
var defaults []byte

type Route struct {
	WebsocketIPs []string `json:"websocket_ips"`
	TCPIPs       []string `json:"tcp_ips"`
	Hosts        []string `json:"hosts"`
	MediaHosts   []string `json:"media_hosts"`
}

type Config struct {
	Routes                map[uint16]Route `json:"routes"`
	EncodedDomains        []string         `json:"encoded_domains"`
	SNIHosts              []string         `json:"sni_hosts"`
	MaxConcurrentRoutes   int              `json:"max_concurrent_routes"`
	MaxRouteFailures      uint             `json:"max_route_failures"`
	HandshakeTimeoutMS    int              `json:"handshake_timeout_ms"`
	QueueTimeoutMS        int              `json:"queue_timeout_ms"`
	ConnectTimeoutMS      int              `json:"connect_timeout_ms"`
	WebsocketTimeoutMS    int              `json:"websocket_timeout_ms"`
	TCPTimeoutMS          int              `json:"tcp_timeout_ms"`
	TCPFallbackDelayMS    int              `json:"tcp_fallback_delay_ms"`
	PreferredRouteDelayMS int              `json:"preferred_route_delay_ms"`
	RouteStaggerMS        int              `json:"route_stagger_ms"`
	BlockedDurationMS     int              `json:"blocked_duration_ms"`
	UnresponsiveRouteMS   int              `json:"unresponsive_route_ms"`
	RelayBufferBytes      int              `json:"relay_buffer_bytes"`
	PingIntervalMS        int              `json:"ping_interval_ms"`
	PingTimeoutMS         int              `json:"ping_timeout_ms"`
	HalfCloseTimeoutMS    int              `json:"half_close_timeout_ms"`
}

func Load() Config {
	var config Config
	if err := json.Unmarshal(defaults, &config); err != nil {
		panic(fmt.Errorf("invalid proxy defaults: %w", err))
	}
	return config
}

func Milliseconds(value int) time.Duration { return time.Duration(value) * time.Millisecond }
