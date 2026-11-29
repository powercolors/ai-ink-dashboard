package main

import (
	"encoding/json"
	"os"
	"path/filepath"
	"time"
)

type attentionConfig struct {
	Enabled              bool `json:"enabled"`
	BlinkIntervalSeconds int  `json:"blinkIntervalSeconds"`
	BlinkCount           int  `json:"blinkCount"`
	SteadySeconds        int  `json:"steadySeconds"`
	RegionFlashSeconds   int  `json:"regionFlashSeconds"`
}

func defaultAttentionConfig() attentionConfig { return attentionConfig{true, 1, 5, 60, 5} }
func (c attentionConfig) valid() bool {
	return c.BlinkIntervalSeconds >= 1 && c.BlinkIntervalSeconds <= 10 && c.BlinkCount >= 0 && c.BlinkCount <= 10 && c.SteadySeconds >= 1 && c.SteadySeconds <= 600 && c.RegionFlashSeconds >= 0 && c.RegionFlashSeconds <= 30
}
func loadAttentionConfig(path string) attentionConfig {
	raw, e := os.ReadFile(path)
	if e != nil {
		return defaultAttentionConfig()
	}
	c := defaultAttentionConfig() // Existing four-field preferences retain their values.
	if json.Unmarshal(raw, &c) != nil || !c.valid() {
		return defaultAttentionConfig()
	}
	return c
}
func savedAttentionConfig() attentionConfig {
	return loadAttentionConfig(filepath.Join(root, "attention.json"))
}

type alertPattern struct {
	Enabled  bool
	Interval time.Duration
	Blinks   int
	Steady   time.Duration
}

func (c attentionConfig) pattern() alertPattern {
	return alertPattern{c.Enabled, time.Duration(c.BlinkIntervalSeconds) * time.Second, c.BlinkCount, time.Duration(c.SteadySeconds) * time.Second}
}
