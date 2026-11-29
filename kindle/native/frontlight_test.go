package main

import (
	"testing"
	"time"
)

type fakeLight struct{ events chan string }

func (f *fakeLight) Highest() error { f.events <- "maximum"; return nil }
func (f *fakeLight) Off() error     { f.events <- "off"; return nil }
func (f *fakeLight) Restore() error { f.events <- "restore"; return nil }
func expectLight(t *testing.T, f *fakeLight, want string) {
	t.Helper()
	select {
	case got := <-f.events:
		if got != want {
			t.Fatalf("wanted %s, got %s", want, got)
		}
	case <-time.After(2 * time.Second):
		t.Fatalf("no %s event", want)
	}
}
func TestChangeLightResetsTimeoutAndRestores(t *testing.T) {
	f := &fakeLight{make(chan string, 16)}
	a := newLightAlerts(f, alertPattern{true, 0, 0, 300 * time.Millisecond}, func() bool { return true })
	a.setActive(true)
	expectLight(t, f, "off")
	a.changed()
	expectLight(t, f, "maximum")
	time.Sleep(180 * time.Millisecond)
	a.changed()
	expectLight(t, f, "maximum")
	select {
	case event := <-f.events:
		t.Fatalf("old timer fired early: %s", event)
	case <-time.After(180 * time.Millisecond):
	}
	expectLight(t, f, "off")
	a.close()
	expectLight(t, f, "restore")
}
func TestInactiveOrBackgroundChangesDoNotLight(t *testing.T) {
	f := &fakeLight{make(chan string, 16)}
	a := newLightAlerts(f, alertPattern{true, 0, 0, 50 * time.Millisecond}, func() bool { return false })
	a.changed()
	a.setActive(true)
	expectLight(t, f, "off")
	a.changed()
	a.setActive(false)
	expectLight(t, f, "off")
	a.close()
	expectLight(t, f, "restore")
	select {
	case event := <-f.events:
		t.Fatal("unexpected light event", event)
	default:
	}
}
func TestCloseCancelsPendingLightTimeout(t *testing.T) {
	f := &fakeLight{make(chan string, 16)}
	a := newLightAlerts(f, alertPattern{true, 0, 0, 50 * time.Millisecond}, func() bool { return true })
	a.setActive(true)
	expectLight(t, f, "off")
	a.changed()
	expectLight(t, f, "maximum")
	a.close()
	expectLight(t, f, "restore")
	select {
	case event := <-f.events:
		t.Fatal("light changed after restoration", event)
	case <-time.After(80 * time.Millisecond):
	}
}

func TestFiveCompleteFlashesThenSteadyAndOff(t *testing.T) {
	f := &fakeLight{make(chan string, 32)}
	a := newLightAlerts(f, alertPattern{true, 5 * time.Millisecond, 5, 15 * time.Millisecond}, func() bool { return true })
	a.setActive(true)
	expectLight(t, f, "off")
	a.changed()
	for i := 0; i < 5; i++ {
		expectLight(t, f, "maximum")
		expectLight(t, f, "off")
	}
	expectLight(t, f, "maximum")
	expectLight(t, f, "off")
	a.close()
	expectLight(t, f, "restore")
}
func TestDisablingReminderCancelsFlashes(t *testing.T) {
	f := &fakeLight{make(chan string, 32)}
	p := alertPattern{true, 50 * time.Millisecond, 5, 100 * time.Millisecond}
	a := newLightAlerts(f, p, func() bool { return true })
	a.setActive(true)
	expectLight(t, f, "off")
	a.changed()
	expectLight(t, f, "maximum")
	p.Enabled = false
	a.configure(p)
	expectLight(t, f, "off")
	a.changed()
	a.close()
	expectLight(t, f, "restore")
	select {
	case event := <-f.events:
		t.Fatal("disabled reminder changed light", event)
	case <-time.After(80 * time.Millisecond):
	}
}
