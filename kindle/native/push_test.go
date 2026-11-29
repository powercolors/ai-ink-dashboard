package main

import (
	"context"
	"fmt"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
	"time"
)

func TestTaskPushStreamAuthenticatesAndDeduplicatesEvents(t *testing.T) {
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		cookie, err := r.Cookie("kindle_session")
		if r.URL.Path != "/events" || err != nil || cookie.Value != "test-session" {
			t.Error("wrong push request")
			w.WriteHeader(403)
			return
		}
		w.Header().Set("Content-Type", "text/event-stream")
		fmt.Fprint(w, "event: tasks\ndata: {\"version\":\"one\"}\n\n: keepalive\n\nevent: tasks\ndata: {\"version\":\"one\"}\n\nevent: tasks\ndata: {\"version\":\"two\"}\n\n")
	}))
	defer server.Close()
	count := 0
	_ = watchTaskEvents(context.Background(), server.Client(), server.URL, "test-session", func() { count++ })
	if count != 2 {
		t.Fatalf("got %d task change signals", count)
	}
}

func TestPushCancellationClosesStreamAndWrongResponsesAreRejected(t *testing.T) {
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "text/event-stream")
		fmt.Fprint(w, "event: tasks\ndata: {\"version\":\"one\"}\n\n")
		w.(http.Flusher).Flush()
		<-r.Context().Done()
	}))
	defer server.Close()
	ctx, cancel := context.WithTimeout(context.Background(), time.Second)
	defer cancel()
	_ = watchTaskEvents(ctx, server.Client(), server.URL, "test", cancel)
	if ctx.Err() == nil {
		t.Fatal("stream ignored cancellation")
	}
	wrong := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) { fmt.Fprint(w, "event: tasks\ndata: {}\n\n") }))
	defer wrong.Close()
	if watchTaskEvents(context.Background(), wrong.Client(), wrong.URL, "test", func() { t.Fatal("invalid stream triggered refresh") }) == nil {
		t.Fatal("wrong content type accepted")
	}
}

func TestPushWakesUIWithoutWaitingForPeriodicRead(t *testing.T) {
	b := Bridge{token: "test"}
	b.cacheSnapshot([]byte(`{"windows":[],"resets":{}}`), false)
	done := make(chan *httptest.ResponseRecorder, 1)
	go func() {
		w := httptest.NewRecorder()
		b.handler(w, httptest.NewRequest("GET", "/test/updates?revision=1", nil))
		done <- w
	}()
	select {
	case <-done:
		t.Fatal("UI wait returned without a new snapshot")
	case <-time.After(20 * time.Millisecond):
	}
	b.cacheSnapshot([]byte(`{"windows":[],"resets":{},"changed":true}`), true)
	select {
	case w := <-done:
		if w.Code != 200 || !strings.Contains(w.Body.String(), `"revision":2`) {
			t.Fatal("UI did not receive new revision")
		}
	case <-time.After(time.Second):
		t.Fatal("UI still waiting for periodic refresh")
	}
}

func TestRepeatedCompletionTriggersReminderEvenWhenRunningWasNotObserved(t *testing.T) {
	var d changeDetector
	snapshot := func(finished int) []byte {
		return []byte(fmt.Sprintf(`{"taskBoards":{"codex":{"available":true,"total":1,"counts":{"completed":1},"tasks":[{"title":"Build","status":"completed","finishedAt":%d}]}}}`, finished))
	}
	if d.observe(snapshot(1000)) || !d.observe(snapshot(1100)) || d.observe(snapshot(1100)) {
		t.Fatal("completion event detection failed")
	}
}
