package main

import (
	"encoding/json"
	"os"
	"path/filepath"
	"testing"
	"time"
)

func TestAttentionDefaultsAndPersistence(t *testing.T) {
	path := filepath.Join(t.TempDir(), "attention.json")
	c := loadAttentionConfig(path)
	if !c.Enabled || c.BlinkCount != 5 || c.BlinkIntervalSeconds != 1 || c.SteadySeconds != 60 || c.RegionFlashSeconds != 5 {
		t.Fatal("wrong reminder defaults")
	}
	c = attentionConfig{false, 2, 3, 120, 5}
	raw, _ := json.Marshal(c)
	os.WriteFile(path, raw, 0600)
	if loadAttentionConfig(path) != c {
		t.Fatal("saved settings were not restored")
	}
	if c.pattern().Interval != 2*time.Second || c.pattern().Steady != 120*time.Second || c.pattern().Blinks != 3 || c.pattern().Enabled {
		t.Fatal("wrong time units")
	}
	for _, bad := range []attentionConfig{{true, 1, 5, 60, -1}, {true, 1, 5, 60, 31}, {true, 0, 5, 60, 5}, {true, 11, 5, 60, 5}, {true, 1, -1, 60, 5}, {true, 1, 11, 60, 5}, {true, 1, 5, 0, 5}, {true, 1, 5, 601, 5}} {
		if bad.valid() {
			t.Fatal("unsafe settings accepted")
		}
	}
	os.WriteFile(path, []byte(`{"enabled":false,"blinkIntervalSeconds":2,"blinkCount":3,"steadySeconds":120}`), 0600)
	if legacy := loadAttentionConfig(path); legacy.RegionFlashSeconds != 5 || legacy.BlinkIntervalSeconds != 2 || legacy.Enabled {
		t.Fatal("legacy preferences did not retain settings and default to a five-second region flash")
	}
	os.WriteFile(path, []byte(`{"enabled":true,"blinkCount":999}`), 0600)
	if loadAttentionConfig(path) != defaultAttentionConfig() {
		t.Fatal("invalid file did not fall back")
	}
}
