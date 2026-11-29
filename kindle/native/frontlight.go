package main

import (
	"errors"
	"log"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"sync"
	"time"
)

type lightDriver interface {
	Highest() error
	Off() error
	Restore() error
}
type kindleFrontlight struct {
	prior    int
	rawPath  string
	priorRaw int
	maxLevel int
}

func readInteger(path string) (int, error) {
	raw, e := os.ReadFile(path)
	if e != nil {
		return 0, e
	}
	return strconv.Atoi(strings.TrimSpace(string(raw)))
}
func newKindleFrontlight() (*kindleFrontlight, error) {
	return newKindleFrontlightConfigured(24, true)
}
func newKindleFrontlightConfigured(maxLevel int, enabled bool) (*kindleFrontlight, error) {
	if !enabled {
		return nil, errors.New("frontlight disabled by configuration")
	}
	prior, e := strconv.Atoi(lipcGet("com.lab126.powerd", "flIntensity"))
	if e != nil || prior < 0 || prior > maxLevel {
		return nil, errors.New("native frontlight interface unavailable")
	}
	names := []string{"max77696-bl"}
	entries, _ := os.ReadDir("/sys/class/backlight")
	if len(entries) == 1 && entries[0].Name() != names[0] {
		names = append(names, entries[0].Name())
	}
	for _, name := range names {
		base := filepath.Join("/sys/class/backlight", name)
		maximum, e := readInteger(filepath.Join(base, "max_brightness"))
		if e != nil || maximum < 1 || maximum > 1<<24 {
			continue
		}
		path := filepath.Join(base, "brightness")
		raw, e := readInteger(path)
		if e != nil || raw < 0 || raw > maximum {
			continue
		}
		log.Printf("Frontlight ready: level=%d controller=%s raw=%d max=%d", prior, name, raw, maximum)
		return &kindleFrontlight{prior, path, raw, maxLevel}, nil
	}
	return nil, errors.New("verified sysfs backlight interface unavailable")
}
func (l *kindleFrontlight) writeRaw(value int) error {
	f, e := os.OpenFile(l.rawPath, os.O_WRONLY, 0)
	if e != nil {
		return e
	}
	_, e = f.WriteString(strconv.Itoa(value) + "\n")
	closeErr := f.Close()
	if e != nil {
		return e
	}
	return closeErr
}
func (l *kindleFrontlight) Highest() error {
	return lipcSet("com.lab126.powerd", "flIntensity", strconv.Itoa(l.maxLevel))
}
func (l *kindleFrontlight) Off() error {
	nativeErr := lipcSet("com.lab126.powerd", "flIntensity", "0")
	rawErr := l.writeRaw(0)
	if rawErr != nil {
		return rawErr
	}
	raw, e := readInteger(l.rawPath)
	if e != nil || raw != 0 {
		return errors.New("frontlight hardware did not reach zero")
	}
	if nativeErr != nil {
		return nativeErr
	}
	return nil
}
func (l *kindleFrontlight) Restore() error {
	nativeErr := lipcSet("com.lab126.powerd", "flIntensity", strconv.Itoa(l.prior))
	rawErr := l.writeRaw(l.priorRaw)
	if nativeErr != nil {
		return nativeErr
	}
	return rawErr
}

type lightEvent struct {
	kind    string
	active  bool
	pattern alertPattern
	ack     chan struct{}
}
type lightAlerts struct {
	events chan lightEvent
	stop   chan struct{}
	done   chan struct{}
	once   sync.Once
}

func newLightAlerts(driver lightDriver, pattern alertPattern, foreground func() bool) *lightAlerts {
	a := &lightAlerts{events: make(chan lightEvent, 8), stop: make(chan struct{}), done: make(chan struct{})}
	go func() {
		active := false
		phase := "off"
		completed := 0
		var timer *time.Timer
		var timerC <-chan time.Time
		stopTimer := func() {
			if timer != nil && !timer.Stop() {
				select {
				case <-timer.C:
				default:
				}
			}
			timerC = nil
		}
		arm := func(duration time.Duration) {
			stopTimer()
			if timer == nil {
				timer = time.NewTimer(duration)
			} else {
				timer.Reset(duration)
			}
			timerC = timer.C
		}
		off := func() {
			if e := driver.Off(); e != nil {
				log.Print("Frontlight off failed")
			} else {
				log.Print("Frontlight off: logical=0 hardware=0")
			}
		}
		maximum := func() {
			if e := driver.Highest(); e != nil {
				log.Print("Frontlight maximum setting failed")
			}
		}
		begin := func() {
			stopTimer()
			completed = 0
			maximum()
			if pattern.Blinks > 0 {
				phase = "blink-on"
				arm(pattern.Interval)
				log.Printf("Frontlight blink on 1/%d", pattern.Blinks)
			} else {
				phase = "steady"
				arm(pattern.Steady)
				log.Printf("Frontlight steady for %s", pattern.Steady)
			}
		}
		defer close(a.done)
		defer func() {
			stopTimer()
			if e := driver.Restore(); e != nil {
				log.Print("Frontlight restore failed")
			} else {
				log.Print("Frontlight restored to entry setting")
			}
		}()
		for {
			select {
			case <-a.stop:
				return
			case event := <-a.events:
				switch event.kind {
				case "active":
					if active != event.active {
						active = event.active
						stopTimer()
						phase = "off"
						off()
					}
				case "config":
					pattern = event.pattern
					stopTimer()
					phase = "off"
					if active {
						off()
					}
				case "change":
					if active && pattern.Enabled && foreground() {
						begin()
					}
				}
				if event.ack != nil {
					close(event.ack)
				}
			case <-timerC:
				timerC = nil
				if !active || !foreground() {
					phase = "off"
					continue
				}
				switch phase {
				case "blink-on":
					off()
					log.Printf("Frontlight blink off %d/%d", completed+1, pattern.Blinks)
					phase = "blink-off"
					arm(pattern.Interval)
				case "blink-off":
					completed++
					maximum()
					if completed < pattern.Blinks {
						phase = "blink-on"
						arm(pattern.Interval)
						log.Printf("Frontlight blink on %d/%d", completed+1, pattern.Blinks)
					} else {
						phase = "steady"
						arm(pattern.Steady)
						log.Printf("Frontlight steady for %s", pattern.Steady)
					}
				case "steady":
					off()
					phase = "off"
					log.Print("Frontlight alert finished")
				}
			}
		}
	}()
	return a
}
func (a *lightAlerts) request(event lightEvent) {
	if a == nil {
		return
	}
	event.ack = make(chan struct{})
	select {
	case a.events <- event:
	case <-a.done:
		return
	}
	select {
	case <-event.ack:
	case <-a.done:
	}
}
func (a *lightAlerts) setActive(active bool) { a.request(lightEvent{kind: "active", active: active}) }
func (a *lightAlerts) configure(pattern alertPattern) {
	a.request(lightEvent{kind: "config", pattern: pattern})
}
func (a *lightAlerts) changed() {
	if a == nil {
		return
	}
	select {
	case <-a.done:
		return
	default:
	}
	select {
	case a.events <- lightEvent{kind: "change"}:
	default:
	}
}
func (a *lightAlerts) close() {
	if a == nil {
		return
	}
	a.once.Do(func() { close(a.stop) })
	<-a.done
}
func frontlightForeground() bool {
	app := lipcGet("com.lab126.appmgrd", "activeApp")
	if app != appID && app != "app://"+appID {
		return false
	}
	phase := lipcGet("com.lab126.powerd", "state")
	return phase == "active" || phase == "dimmed"
}
