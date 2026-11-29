package main

import (
	"encoding/json"
	"fmt"
	"net/http/httptest"
	"testing"
	"time"
)

func acknowledgePage(b *Bridge, revision uint64) int {
	recorder := httptest.NewRecorder()
	b.handler(recorder, httptest.NewRequest("POST", fmt.Sprintf("/page/rendered?revision=%d", revision), nil))
	return recorder.Code
}

func TestReminderWaitsForRenderedPageAndIgnoresOldOrDuplicateAcks(t *testing.T) {
	light := &fakeLight{make(chan string, 32)}
	alerts := newLightAlerts(light, alertPattern{true, time.Second, 2, time.Minute}, func() bool { return true })
	defer alerts.close()
	alerts.setActive(true)
	expectLight(t, light, "off")
	bridge := Bridge{token: "page", alerts: alerts}
	raw := []byte(`{"serverTime":1000,"windows":[],"resets":{}}`)
	bridge.cacheSnapshot(raw, false)
	if acknowledgePage(&bridge, 1) != 204 {
		t.Fatal("initial page acknowledgement failed")
	}
	bridge.cacheSnapshot(raw, true)
	bridge.cacheSnapshot(raw, true)
	// Fetching, serving new data, or acknowledging an older page cannot blink.
	recorder := httptest.NewRecorder()
	bridge.handler(recorder, httptest.NewRequest("GET", "/page/api", nil))
	var response map[string]interface{}
	json.Unmarshal(recorder.Body.Bytes(), &response)
	if response["displayRevision"] != float64(3) || response["attentionPending"] != true {
		t.Fatal("page cannot identify which change needs to be rendered")
	}
	if acknowledgePage(&bridge, 2) != 204 || acknowledgePage(&bridge, 99) != 400 {
		t.Fatal("invalid page revision handling")
	}
	select {
	case event := <-light.events:
		t.Fatal("blink started before rendering", event)
	default:
	}
	if acknowledgePage(&bridge, 3) != 204 {
		t.Fatal("rendered page was rejected")
	}
	expectLight(t, light, "maximum")
	if acknowledgePage(&bridge, 3) != 204 {
		t.Fatal("duplicate acknowledgement was rejected")
	}
	// Synchronous config drains the event queue so the duplicate check needs no sleep.
	alerts.configure(alertPattern{false, time.Second, 2, time.Minute})
	expectLight(t, light, "off")
	select {
	case event := <-light.events:
		t.Fatal("duplicate acknowledgement restarted reminder", event)
	default:
	}
}

func TestUnchangedSnapshotDoesNotLosePendingReminder(t *testing.T) {
	bridge := Bridge{token: "page"}
	bridge.cacheSnapshot([]byte(`{"windows":[],"resets":{}}`), false)
	bridge.cacheSnapshot([]byte(`{"windows":[],"resets":{}}`), true)
	bridge.cacheSnapshot([]byte(`{"windows":[],"resets":{}}`), false)
	if bridge.pendingAlertRevision != 2 || bridge.displayRevision != 3 {
		t.Fatal("pending change lost")
	}
	if acknowledgePage(&bridge, 3) != 204 || bridge.pendingAlertRevision != 0 {
		t.Fatal("newer rendered snapshot did not acknowledge the pending change")
	}
	for _, request := range []struct {
		method, path string
		status       int
	}{
		{"GET", "/page/rendered?revision=3", 405},
		{"POST", "/rendered?revision=3", 404},
		{"POST", "/page/rendered?revision=0", 400},
		{"POST", "/page/rendered?revision=abc", 400},
	} {
		w := httptest.NewRecorder()
		bridge.handler(w, httptest.NewRequest(request.method, request.path, nil))
		if w.Code != request.status {
			t.Fatalf("%s %s got %d", request.method, request.path, w.Code)
		}
	}
}
