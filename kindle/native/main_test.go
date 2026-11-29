package main

import (
	"crypto/hmac"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"net/http/httptest"
	"strings"
	"testing"
	"time"
)

func TestAdaptiveNetworkInterval(t *testing.T) {
	idle := []byte(`{"taskBoards":{"codex":{"available":true,"counts":{}},"zcode":{"available":true,"counts":{}}}}`)
	if quotaPollInterval(idle) != 120*time.Second {
		t.Fatal("idle network polling too frequent")
	}
	active := []byte(`{"taskBoards":{"codex":{"available":true,"counts":{"running":1}},"zcode":{"available":true,"counts":{}}}}`)
	if quotaPollInterval(active) != 20*time.Second || quotaPollInterval(nil) != 20*time.Second {
		t.Fatal("active or unknown state lost responsiveness")
	}
	b := Bridge{fetchStatus: "discovery unavailable"}
	var previous time.Duration
	for i := 0; i < 8; i++ {
		d := b.nextDelay()
		if d < previous || d > 300*time.Second {
			t.Fatal("invalid offline backoff")
		}
		previous = d
	}
	b.fetchStatus = "snapshot received"
	b.data = idle
	if b.nextDelay() != 120*time.Second || b.failedPolls != 0 {
		t.Fatal("backoff did not reset")
	}
}

func TestDiscoveryAuthentication(t *testing.T) {
	key := []byte(strings.Repeat("k", 32))
	nonce := strings.Repeat("a", 32)
	mac := hmac.New(sha256.New, key)
	fmt.Fprintf(mac, "%s\n%s\n%d", protocol, nonce, 8787)
	r := Reply{protocol, nonce, 8787, hex.EncodeToString(mac.Sum(nil))}
	raw, _ := json.Marshal(r)
	if port, e := verify(raw, nonce, key); e != nil || port != 8787 {
		t.Fatal("paired response rejected")
	}
	for _, change := range []func(*Reply){func(r *Reply) { r.Port++ }, func(r *Reply) { r.Nonce = strings.Repeat("b", 32) }, func(r *Reply) { r.Signature = strings.Repeat("0", 64) }} {
		broken := r
		change(&broken)
		raw, _ = json.Marshal(broken)
		if _, e := verify(raw, nonce, key); e == nil {
			t.Fatal("tampered discovery accepted")
		}
	}
}

func TestBridgeAccessAndOfflineClock(t *testing.T) {
	b := Bridge{token: "random", data: []byte(`{"serverTime":1000,"windows":[],"resets":{}}`), receivedAt: time.Now().Add(-90 * time.Second)}
	for _, tc := range []struct {
		method, path string
		want         int
	}{{"GET", "/api", 404}, {"GET", "/random/close", 405}, {"POST", "/random/unknown", 404}, {"POST", "/random/orientation?value=sh", 400}, {"GET", "/random/api", 200}} {
		w := httptest.NewRecorder()
		b.handler(w, httptest.NewRequest(tc.method, tc.path, nil))
		if w.Code != tc.want {
			t.Fatalf("%s got %d", tc.path, w.Code)
		}
		if tc.path == "/random/api" {
			if w.Header().Get("Access-Control-Allow-Origin") != "*" {
				t.Fatal("file-origin UI cannot read bridge response")
			}
			var v map[string]interface{}
			json.Unmarshal(w.Body.Bytes(), &v)
			if v["stale"] != true || v["error"] != true || v["serverTime"].(float64) < 1090 {
				t.Fatal("offline cache appeared fresh or froze countdown")
			}
		}
	}
}

func TestFontBounds(t *testing.T) {
	for _, v := range []int{-10, 0, 79, 81, 161, 200} {
		if validFontScale(v) {
			t.Fatal("invalid font scale accepted")
		}
	}
	for _, v := range []int{80, 100, 160} {
		if !validFontScale(v) {
			t.Fatal("valid font scale rejected")
		}
	}
}

func TestIdleSnapshotRemainsFreshBetweenNetworkPolls(t *testing.T) {
	b := Bridge{token: "idle", receivedAt: time.Now().Add(-90 * time.Second), data: []byte(`{"serverTime":1000,"windows":[],"resets":{},"taskBoards":{"codex":{"available":true,"counts":{}},"zcode":{"available":true,"counts":{}}}}`)}
	w := httptest.NewRecorder()
	b.handler(w, httptest.NewRequest("GET", "/idle/api", nil))
	var v map[string]interface{}
	json.Unmarshal(w.Body.Bytes(), &v)
	if w.Code != 200 || v["stale"] == true || v["error"] == true {
		t.Fatal("intentional idle polling interval appeared offline")
	}
}

func TestManualHostIsLocalIPv4Only(t *testing.T) {
	for _, v := range []string{"", "10.0.0.8", "10.0.0.5", "172.16.1.2"} {
		if !validServerHost(v) {
			t.Fatal("local host rejected")
		}
	}
	for _, v := range []string{"127.0.0.1", "8.8.8.8", "https://example.com", "192.168.1.2:8787", "localhost", "; reboot"} {
		if validServerHost(v) {
			t.Fatal("invalid host accepted")
		}
	}
}
