package main

import (
	"bufio"
	"context"
	"encoding/json"
	"errors"
	"io"
	"log"
	"net/http"
	"strings"
	"time"
)

// Only the already verified Mac base is shared with this subscriber. Network
// callbacks coalesce a wake signal; they never light the display before rendering.
func (b *Bridge) setPushBase(base string) {
	b.mu.Lock()
	defer b.mu.Unlock()
	if b.pushChanged == nil {
		b.pushChanged = make(chan struct{})
	}
	if b.pushBase != base {
		b.pushBase = base
		close(b.pushChanged)
		b.pushChanged = make(chan struct{})
	}
}

func watchTaskEvents(ctx context.Context, client *http.Client, base, session string, changed func()) error {
	ctx, cancel := context.WithCancel(ctx)
	defer cancel()
	watchdog := time.AfterFunc(90*time.Second, cancel)
	defer watchdog.Stop()
	req, err := http.NewRequestWithContext(ctx, "GET", base+"/events", nil)
	if err != nil {
		return err
	}
	req.Header.Set("Cookie", "kindle_session="+session)
	req.Header.Set("Accept", "text/event-stream")
	streaming := *client
	streaming.Timeout = 0
	response, err := streaming.Do(req)
	if err != nil {
		return err
	}
	defer response.Body.Close()
	if response.StatusCode != 200 || !strings.HasPrefix(response.Header.Get("Content-Type"), "text/event-stream") {
		return errors.New("task push unavailable")
	}
	scanner := bufio.NewScanner(response.Body)
	scanner.Buffer(make([]byte, 512), 4096)
	event, data, lastVersion := "", "", ""
	for scanner.Scan() {
		watchdog.Reset(90 * time.Second)
		line := scanner.Text()
		if line == "" {
			if event == "tasks" {
				var message struct {
					Version string `json:"version"`
				}
				if json.Unmarshal([]byte(data), &message) == nil && message.Version != "" && len(message.Version) <= 100 && message.Version != lastVersion {
					lastVersion = message.Version
					changed()
				}
			}
			event, data = "", ""
		} else if strings.HasPrefix(line, "event:") {
			event = strings.TrimSpace(strings.TrimPrefix(line, "event:"))
		} else if strings.HasPrefix(line, "data:") {
			data = strings.TrimSpace(strings.TrimPrefix(line, "data:"))
		}
	}
	if err := scanner.Err(); err != nil {
		return err
	}
	return io.EOF
}

func (b *Bridge) followPush(ctx context.Context) {
	failures := 0
	for {
		b.mu.Lock()
		if b.pushChanged == nil {
			b.pushChanged = make(chan struct{})
		}
		base, moved := b.pushBase, b.pushChanged
		b.mu.Unlock()
		if base == "" {
			select {
			case <-ctx.Done():
				return
			case <-moved:
				continue
			}
		}
		streamCtx, cancel := context.WithCancel(ctx)
		done := make(chan struct{})
		go func() {
			select {
			case <-moved:
				cancel()
			case <-done:
			case <-ctx.Done():
				cancel()
			}
		}()
		_ = watchTaskEvents(streamCtx, b.client, base, b.config.Session, func() {
			failures = 0
			log.Print("Mac task push received; refreshing snapshot")
			select {
			case b.wake <- struct{}{}:
			default:
			}
		})
		cancel()
		close(done)
		if ctx.Err() != nil {
			return
		}
		select {
		case <-moved:
			continue
		default:
		}
		failures++
		shift := failures - 1
		if shift > 4 {
			shift = 4
		}
		delay := 20 * time.Second * time.Duration(1<<shift)
		if delay > 300*time.Second {
			delay = 300 * time.Second
		}
		log.Print("Mac task push disconnected; periodic refresh retained")
		timer := time.NewTimer(delay)
		select {
		case <-ctx.Done():
			timer.Stop()
			return
		case <-moved:
			timer.Stop()
		case <-timer.C:
		}
	}
}
