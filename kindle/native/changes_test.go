package main

import (
	"encoding/json"
	"testing"
)

func alertFixture() map[string]interface{} {
	return map[string]interface{}{
		"serverTime": float64(1000), "updatedAt": float64(1000), "error": false, "stale": false,
		"windows":     []interface{}{map[string]interface{}{"label": "每周额度", "windowDurationMins": float64(10080), "remaining": float64(52), "resetsAt": float64(36000)}},
		"resets":      map[string]interface{}{"available": float64(3), "expiries": []interface{}{float64(36000), float64(72000)}},
		"taskBoards":  map[string]interface{}{"checkedAt": float64(1000), "codex": map[string]interface{}{"available": true, "checkedAt": float64(1000), "total": float64(1), "counts": map[string]interface{}{"running": float64(1)}, "tasks": []interface{}{map[string]interface{}{"title": "Build dashboard", "status": "running", "updatedAt": float64(1000)}}}},
		"zcodeQuota":  map[string]interface{}{"available": true, "error": nil, "updatedAt": float64(1000), "windows": []interface{}{map[string]interface{}{"windowDurationMins": float64(300), "remaining": float64(80)}, map[string]interface{}{"windowDurationMins": float64(10080), "remaining": float64(99), "resetsAt": float64(72000)}}},
		"zcodeResets": map[string]interface{}{"available": true, "updatedAt": float64(1000), "groups": []interface{}{map[string]interface{}{"label": "每周重置卡", "available": float64(2), "expiries": []interface{}{float64(72000)}}}},
	}
}
func observeValue(d *changeDetector, v map[string]interface{}) bool {
	raw, _ := json.Marshal(v)
	return d.observe(raw)
}
func TestQueryTimesAndCountdownMetadataDoNotAlert(t *testing.T) {
	v := alertFixture()
	var d changeDetector
	if observeValue(&d, v) {
		t.Fatal("initial load alerted")
	}
	v["serverTime"] = float64(1060)
	v["updatedAt"] = float64(1060)
	b := object(v["taskBoards"])
	b["checkedAt"] = float64(1060)
	codex := object(b["codex"])
	codex["checkedAt"] = float64(1060)
	object(codex["tasks"].([]interface{})[0])["updatedAt"] = float64(1060)
	object(v["zcodeQuota"])["updatedAt"] = float64(1060)
	object(v["zcodeResets"])["updatedAt"] = float64(1060)
	object(v["windows"].([]interface{})[0])["resetsAt"] = float64(36001)
	object(object(v["zcodeQuota"])["windows"].([]interface{})[0])["remaining"] = float64(79)
	object(v["resets"])["expiries"] = []interface{}{float64(72000), float64(36000)}
	if observeValue(&d, v) {
		t.Fatal("timestamp, hidden 5-hour quota or expiry order caused an alert")
	}
}
func TestDisplayedBusinessChangesAlert(t *testing.T) {
	for _, change := range []func(map[string]interface{}){
		func(v map[string]interface{}) { object(v["windows"].([]interface{})[0])["remaining"] = float64(0) },
		func(v map[string]interface{}) {
			b := object(object(v["taskBoards"])["codex"])
			object(b["tasks"].([]interface{})[0])["status"] = "completed"
		},
		func(v map[string]interface{}) {
			b := object(object(v["taskBoards"])["codex"])
			object(b["tasks"].([]interface{})[0])["title"] = "New task"
		},
		func(v map[string]interface{}) { object(v["resets"])["available"] = float64(2) },
		func(v map[string]interface{}) {
			object(object(v["zcodeQuota"])["windows"].([]interface{})[1])["remaining"] = float64(98)
		},
		func(v map[string]interface{}) {
			object(object(v["zcodeResets"])["groups"].([]interface{})[0])["available"] = float64(1)
		},
	} {
		v := alertFixture()
		var d changeDetector
		observeValue(&d, v)
		change(v)
		if !observeValue(&d, v) {
			t.Fatal("business change did not alert")
		}
		if observeValue(&d, v) {
			t.Fatal("unchanged repeat alerted")
		}
	}
}
func TestTemporaryUnavailabilityAndRecoveryDoNotAlert(t *testing.T) {
	v := alertFixture()
	var d changeDetector
	observeValue(&d, v)
	v["error"] = true
	v["zcodeQuota"] = nil
	v["zcodeResets"] = map[string]interface{}{"available": false}
	object(object(v["taskBoards"])["codex"])["available"] = false
	if observeValue(&d, v) {
		t.Fatal("failure alerted")
	}
	if observeValue(&d, alertFixture()) {
		t.Fatal("recovery without changed data alerted")
	}
}

func TestNewExactRunAlertsButObservedTimingDoesNot(t *testing.T) {
	for _, approx := range []bool{true, false} {
		v := alertFixture()
		task := object(object(object(v["taskBoards"])["codex"])["tasks"].([]interface{})[0])
		task["startedAt"] = float64(900)
		task["durationApproximate"] = approx
		var d changeDetector
		observeValue(&d, v)
		task["startedAt"] = float64(1000)
		if got := observeValue(&d, v); got == approx {
			t.Fatal("wrong run start change detection")
		}
	}
}
