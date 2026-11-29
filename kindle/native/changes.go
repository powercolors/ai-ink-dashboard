package main

import (
	"crypto/sha256"
	"encoding/json"
	"math"
	"sort"
)

// Compare only displayed business data. Query times, countdowns, transport
// errors and temporarily unavailable sections never count as new data.
type changeDetector struct{ previous map[string][32]byte }

func object(v interface{}) map[string]interface{} { m, _ := v.(map[string]interface{}); return m }
func validNumber(v interface{}) (float64, bool) {
	n, ok := v.(float64)
	return n, ok && !math.IsNaN(n) && !math.IsInf(n, 0)
}
func minuteTime(v interface{}) interface{} {
	n, ok := validNumber(v)
	if !ok || n <= 0 {
		return nil
	}
	return int64(n / 60)
}
func expiryMinutes(v interface{}) []int64 {
	items, _ := v.([]interface{})
	out := make([]int64, 0, len(items))
	for _, item := range items {
		if n, ok := validNumber(item); ok && n > 0 {
			out = append(out, int64(n/60))
		}
	}
	sort.Slice(out, func(i, j int) bool { return out[i] < out[j] })
	return out
}
func weeklyDisplay(v interface{}) []interface{} {
	items, _ := v.([]interface{})
	out := []interface{}{}
	for _, item := range items {
		w := object(item)
		if w["windowDurationMins"] != float64(10080) && w["label"] != "每周额度" {
			continue
		}
		remaining, ok := validNumber(w["remaining"])
		if !ok || remaining < 0 || remaining > 100 {
			continue
		}
		out = append(out, map[string]interface{}{"remaining": remaining, "resetsAt": minuteTime(w["resetsAt"])})
	}
	return out
}
func (d *changeDetector) observe(raw []byte) bool {
	var root map[string]interface{}
	if json.Unmarshal(raw, &root) != nil {
		return false
	}
	sections := map[string]interface{}{}
	boards := object(root["taskBoards"])
	for _, name := range []string{"codex", "zcode"} {
		b := object(boards[name])
		if b["available"] != true {
			continue
		}
		tasks := []interface{}{}
		items, _ := b["tasks"].([]interface{})
		for _, item := range items {
			t := object(item)
			item := map[string]interface{}{"title": t["title"], "status": t["status"]}
			if t["status"] == "running" && t["durationApproximate"] != true {
				item["startedAt"] = t["startedAt"]
			}
			if t["status"] == "completed" || t["status"] == "failed" || t["status"] == "interrupted" {
				item["finishedAt"] = t["finishedAt"]
			}
			tasks = append(tasks, item)
		}
		sections[name+"Tasks"] = map[string]interface{}{"tasks": tasks, "counts": b["counts"], "total": b["total"]}
	}
	if stamp, ok := validNumber(root["updatedAt"]); ok && stamp > 0 && root["error"] != true && root["stale"] != true {
		sections["codexQuota"] = weeklyDisplay(root["windows"])
		r := object(root["resets"])
		if n, ok := validNumber(r["available"]); ok && n >= 0 {
			sections["codexResets"] = map[string]interface{}{"available": n, "expiries": expiryMinutes(r["expiries"])}
		}
	}
	q := object(root["zcodeQuota"])
	if q["available"] == true && q["error"] == nil {
		sections["zcodeQuota"] = weeklyDisplay(q["windows"])
	}
	r := object(root["zcodeResets"])
	if r["available"] == true {
		groups := []interface{}{}
		items, _ := r["groups"].([]interface{})
		for _, item := range items {
			g := object(item)
			groups = append(groups, map[string]interface{}{"label": g["label"], "available": g["available"], "expiries": expiryMinutes(g["expiries"])})
		}
		sections["zcodeResets"] = groups
	}
	if d.previous == nil {
		d.previous = map[string][32]byte{}
	}
	changed := false
	for name, value := range sections {
		canonical, e := json.Marshal(value)
		if e != nil {
			continue
		}
		sum := sha256.Sum256(canonical)
		if old, seen := d.previous[name]; seen && old != sum {
			changed = true
		}
		d.previous[name] = sum
	}
	return changed
}
