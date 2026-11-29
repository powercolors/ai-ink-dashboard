package main

import (
	"testing"
	"time"
)

func TestUserClientConfiguration(t *testing.T) {
	c := Config{HTTPPort: 9797, DiscoveryPort: 9799, ActivePollSeconds: 15, IdlePollSeconds: 180, FrontlightMaxLevel: 12}
	if !c.valid() || c.httpPort() != 9797 || c.discoveryPort() != 9799 || c.frontlightMax() != 12 {
		t.Fatal("user configuration ignored")
	}
	b := Bridge{config: c}
	idle := []byte(`{"taskBoards":{"codex":{"available":true,"counts":{}},"zcode":{"available":true,"counts":{}}}}`)
	if b.pollInterval(idle) != 180*time.Second || b.pollInterval(nil) != 15*time.Second {
		t.Fatal("configured polling ignored")
	}
	c.HTTPPort = 70000
	if c.valid() {
		t.Fatal("invalid configured port accepted")
	}
	if !(Config{}).valid() {
		t.Fatal("legacy pairing compatibility lost")
	}
}
