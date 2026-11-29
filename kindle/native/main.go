// Kindle-local bridge. No account credentials, shell evaluation or arbitrary commands.
package main

import (
	"bufio"
	"context"
	"crypto/hmac"
	"crypto/rand"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"log"
	"net"
	"net/http"
	"os"
	"os/exec"
	"os/signal"
	"path/filepath"
	"strconv"
	"strings"
	"sync"
	"syscall"
	"time"
)

const appID = "com.local.aistatus"
const protocol = "ai-kindle-v1"
const root = "/mnt/us/ai-dashboard"
const appDir = "/var/local/mesquite/" + appID

type Config struct {
	Session            string `json:"session"`
	DiscoveryKey       string `json:"discoveryKey"`
	HTTPPort           int    `json:"httpPort"`
	DiscoveryPort      int    `json:"discoveryPort"`
	ActivePollSeconds  int    `json:"activePollSeconds"`
	IdlePollSeconds    int    `json:"idlePollSeconds"`
	PreventSleep       *bool  `json:"preventSleep"`
	FrontlightEnabled  *bool  `json:"frontlightEnabled"`
	FrontlightMaxLevel int    `json:"frontlightMaxLevel"`
}

func (c Config) httpPort() int {
	if c.HTTPPort > 0 {
		return c.HTTPPort
	}
	return 8787
}
func (c Config) discoveryPort() int {
	if c.DiscoveryPort > 0 {
		return c.DiscoveryPort
	}
	return 8789
}
func (c Config) frontlightMax() int {
	if c.FrontlightMaxLevel > 0 {
		return c.FrontlightMaxLevel
	}
	return 24
}
func (c Config) valid() bool {
	return c.HTTPPort >= 0 && c.DiscoveryPort >= 0 && c.FrontlightMaxLevel >= 0 &&
		(c.ActivePollSeconds == 0 || c.IdlePollSeconds == 0 || c.IdlePollSeconds >= c.ActivePollSeconds) &&
		c.httpPort() >= 1024 && c.httpPort() <= 65535 && c.discoveryPort() >= 1024 && c.discoveryPort() <= 65535 &&
		(c.ActivePollSeconds == 0 || c.ActivePollSeconds >= 5 && c.ActivePollSeconds <= 3600) &&
		(c.IdlePollSeconds == 0 || c.IdlePollSeconds >= 5 && c.IdlePollSeconds <= 3600) &&
		c.frontlightMax() >= 1 && c.frontlightMax() <= 255
}

type Reply struct {
	Protocol  string `json:"protocol"`
	Nonce     string `json:"nonce"`
	Port      int    `json:"port"`
	Signature string `json:"signature"`
}

func verify(raw []byte, nonce string, key []byte) (int, error) {
	var r Reply
	if json.Unmarshal(raw, &r) != nil || r.Protocol != protocol || r.Nonce != nonce || r.Port < 1 || r.Port > 65535 {
		return 0, errors.New("invalid discovery")
	}
	sig, err := hex.DecodeString(r.Signature)
	if err != nil {
		return 0, err
	}
	mac := hmac.New(sha256.New, key)
	fmt.Fprintf(mac, "%s\n%s\n%d", protocol, nonce, r.Port)
	if !hmac.Equal(sig, mac.Sum(nil)) {
		return 0, errors.New("unpaired service")
	}
	return r.Port, nil
}
func discover(key []byte, configuredPort ...int) (string, error) {
	conn, err := net.ListenUDP("udp4", &net.UDPAddr{IP: net.IPv4zero})
	if err != nil {
		return "", err
	}
	defer conn.Close()
	rawConn, err := conn.SyscallConn()
	if err != nil {
		return "", err
	}
	var sockErr error
	if err = rawConn.Control(func(fd uintptr) {
		sockErr = syscall.SetsockoptInt(int(fd), syscall.SOL_SOCKET, syscall.SO_BROADCAST, 1)
	}); err != nil {
		return "", err
	}
	if sockErr != nil {
		return "", sockErr
	}
	nonceBytes := make([]byte, 16)
	if _, err = rand.Read(nonceBytes); err != nil {
		return "", err
	}
	nonce := hex.EncodeToString(nonceBytes)
	request, _ := json.Marshal(map[string]string{"protocol": protocol, "nonce": nonce})
	destinations := []net.IP{net.IPv4bcast}
	// Also send directed broadcasts for routers which drop limited broadcasts.
	if interfaces, e := net.Interfaces(); e == nil {
		for _, i := range interfaces {
			if i.Flags&net.FlagLoopback != 0 || i.Flags&net.FlagUp == 0 {
				continue
			}
			addresses, _ := i.Addrs()
			for _, a := range addresses {
				if n, ok := a.(*net.IPNet); ok && n.IP.To4() != nil {
					ip := n.IP.To4()
					if len(n.Mask) == 4 {
						b := make(net.IP, 4)
						for j := 0; j < 4; j++ {
							b[j] = ip[j] | ^n.Mask[j]
						}
						destinations = append(destinations, b)
					}
				}
			}
		}
	}
	discoveryPort := 8789
	if len(configuredPort) > 0 {
		discoveryPort = configuredPort[0]
	}
	for _, ip := range destinations {
		conn.WriteToUDP(request, &net.UDPAddr{IP: ip, Port: discoveryPort})
	}
	conn.SetReadDeadline(time.Now().Add(3 * time.Second))
	buffer := make([]byte, 1024)
	for {
		n, from, e := conn.ReadFromUDP(buffer)
		if e != nil {
			return "", e
		}
		if !from.IP.IsPrivate() && !from.IP.IsLinkLocalUnicast() {
			continue
		}
		port, e := verify(buffer[:n], nonce, key)
		if e == nil {
			return "http://" + net.JoinHostPort(from.IP.String(), strconv.Itoa(port)), nil
		}
	}
}
func lipcGet(service, name string) string {
	ctx, cancel := context.WithTimeout(context.Background(), 2*time.Second)
	defer cancel()
	v, _ := exec.CommandContext(ctx, "lipc-get-prop", service, name).Output()
	return strings.TrimSpace(string(v))
}
func lipcSet(service, name, value string) error {
	ctx, cancel := context.WithTimeout(context.Background(), 3*time.Second)
	defer cancel()
	return exec.CommandContext(ctx, "lipc-set-prop", service, name, value).Run()
}
func orientation(value string) bool { return value == "U" || value == "L" || value == "R" }
func validFontScale(value int) bool { return value >= 80 && value <= 160 && value%10 == 0 }
func savedFontScale() int {
	raw, e := os.ReadFile(filepath.Join(root, "font-scale"))
	v, e2 := strconv.Atoi(strings.TrimSpace(string(raw)))
	if e != nil || e2 != nil || !validFontScale(v) {
		return 100
	}
	return v
}
func atomicWrite(path string, raw []byte) error {
	temp := path + ".new"
	if e := os.WriteFile(temp, raw, 0600); e != nil {
		return e
	}
	return os.Rename(temp, path)
}

type Bridge struct {
	mu                   sync.Mutex
	data                 []byte
	receivedAt           time.Time
	html                 []byte
	config               Config
	key                  []byte
	base                 string
	client               *http.Client
	stop                 context.CancelFunc
	token                string
	rotateMu             sync.Mutex
	current              string
	fetchStatus          string
	wake                 chan struct{}
	lastManual           string
	audit                chan struct{}
	failedPolls          int
	detector             changeDetector
	alerts               *lightAlerts
	displayRevision      uint64
	pendingAlertRevision uint64
	displayChanged       chan struct{}
	pushBase             string
	pushChanged          chan struct{}
}

func (b *Bridge) cacheSnapshot(raw []byte, changed bool) {
	b.mu.Lock()
	defer b.mu.Unlock()
	b.data = raw
	b.receivedAt = time.Now()
	b.displayRevision++
	if b.displayChanged != nil {
		close(b.displayChanged)
	}
	b.displayChanged = make(chan struct{})
	if changed {
		b.pendingAlertRevision = b.displayRevision
		log.Printf("Display business data changed; waiting for page revision=%d", b.displayRevision)
	}
}

func (b *Bridge) status(value string) {
	b.mu.Lock()
	defer b.mu.Unlock()
	if value != b.fetchStatus {
		log.Print("Mac data connection: " + value)
		b.fetchStatus = value
	}
}

func validServerHost(value string) bool {
	ip := net.ParseIP(value)
	return value == "" || (ip != nil && ip.To4() != nil && (ip.IsPrivate() || ip.IsLinkLocalUnicast()))
}
func savedServerHost() string {
	raw, _ := os.ReadFile(filepath.Join(root, "server-host"))
	value := strings.TrimSpace(string(raw))
	if validServerHost(value) {
		return value
	}
	return ""
}
func (b *Bridge) verifyHTTP(host string) (string, error) {
	nonceRaw := make([]byte, 16)
	if _, e := rand.Read(nonceRaw); e != nil {
		return "", e
	}
	nonce := hex.EncodeToString(nonceRaw)
	base := "http://" + net.JoinHostPort(host, strconv.Itoa(b.config.httpPort()))
	response, e := b.client.Get(base + "/discover?nonce=" + nonce)
	if e != nil {
		return "", e
	}
	defer response.Body.Close()
	raw, e := io.ReadAll(io.LimitReader(response.Body, 1025))
	if e != nil || response.StatusCode != 200 || len(raw) > 1024 {
		return "", errors.New("manual pairing unavailable")
	}
	port, e := verify(raw, nonce, b.key)
	if e != nil || port != b.config.httpPort() {
		return "", errors.New("manual pairing not confirmed")
	}
	return base, nil
}
func (b *Bridge) fetch() {
	manual := savedServerHost()
	if manual != b.lastManual {
		b.base = ""
		b.lastManual = manual
	}
	if b.base == "" && manual != "" {
		address, e := b.verifyHTTP(manual)
		if e == nil {
			b.base = address
		} else {
			b.status("configured Mac unavailable")
		}
	}
	if b.base == "" {
		address, e := discover(b.key, b.config.discoveryPort())
		if e != nil {
			b.status("discovery unavailable")
			return
		}
		b.base = address
	}
	req, _ := http.NewRequest("GET", b.base+"/api", nil)
	req.Header.Set("Cookie", "kindle_session="+b.config.Session)
	response, e := b.client.Do(req)
	if e != nil {
		b.status("HTTP connection unavailable")
		b.base = ""
		return
	}
	defer response.Body.Close()
	raw, e := io.ReadAll(io.LimitReader(response.Body, 1048577))
	if e != nil || response.StatusCode != 200 || len(raw) > 1048576 {
		b.status("HTTP response unavailable")
		b.base = ""
		return
	}
	var fields map[string]json.RawMessage
	if json.Unmarshal(raw, &fields) != nil || fields["windows"] == nil || fields["resets"] == nil {
		b.status("invalid snapshot")
		return
	}
	changed := b.detector.observe(raw)
	b.cacheSnapshot(raw, changed)
	b.setPushBase(b.base)
	b.status("snapshot received")
}
func quotaPollInterval(raw []byte) time.Duration {
	var value struct {
		TaskBoards map[string]json.RawMessage `json:"taskBoards"`
	}
	if json.Unmarshal(raw, &value) != nil {
		return 20 * time.Second
	}
	for _, name := range []string{"codex", "zcode"} {
		var board struct {
			Available bool           `json:"available"`
			Counts    map[string]int `json:"counts"`
		}
		if json.Unmarshal(value.TaskBoards[name], &board) != nil || !board.Available {
			return 20 * time.Second
		}
		for _, s := range []string{"running", "waiting", "queued"} {
			if board.Counts[s] > 0 {
				return 20 * time.Second
			}
		}
	}
	return 120 * time.Second
}
func (b *Bridge) nextDelay() time.Duration {
	b.mu.Lock()
	defer b.mu.Unlock()
	if b.fetchStatus != "snapshot received" {
		b.failedPolls++
		shift := b.failedPolls - 1
		if shift > 4 {
			shift = 4
		}
		delay := 20 * time.Second * time.Duration(1<<shift)
		if delay > 300*time.Second {
			return 300 * time.Second
		}
		return delay
	}
	b.failedPolls = 0
	return b.pollInterval(b.data)
}
func (b *Bridge) pollInterval(raw []byte) time.Duration {
	base := quotaPollInterval(raw)
	if base == 120*time.Second && b.config.IdlePollSeconds > 0 {
		return time.Duration(b.config.IdlePollSeconds) * time.Second
	}
	if base == 20*time.Second && b.config.ActivePollSeconds > 0 {
		return time.Duration(b.config.ActivePollSeconds) * time.Second
	}
	return base
}
func (b *Bridge) handler(w http.ResponseWriter, r *http.Request) {
	w.Header().Set("Cache-Control", "no-store")
	// PW3 Mesquite loads the mirrored file:// entry even when content src is
	// HTTP. The per-launch random path still gates every loopback endpoint.
	w.Header().Set("Access-Control-Allow-Origin", "*")
	w.Header().Set("X-Content-Type-Options", "nosniff")
	if !strings.HasPrefix(r.URL.Path, "/"+b.token+"/") {
		http.NotFound(w, r)
		return
	}
	action := strings.TrimPrefix(r.URL.Path, "/"+b.token+"/")
	if action == "updates" && r.Method == "GET" {
		revision, err := strconv.ParseUint(r.URL.Query().Get("revision"), 10, 64)
		if err != nil {
			http.Error(w, "Invalid revision", 400)
			return
		}
		b.mu.Lock()
		if b.displayChanged == nil {
			b.displayChanged = make(chan struct{})
		}
		current, changed := b.displayRevision, b.displayChanged
		b.mu.Unlock()
		if revision > current {
			http.Error(w, "Unknown revision", 400)
			return
		}
		if revision == current {
			timer := time.NewTimer(25 * time.Second)
			defer timer.Stop()
			select {
			case <-changed:
			case <-timer.C:
			case <-r.Context().Done():
				return
			}
		}
		b.mu.Lock()
		current = b.displayRevision
		b.mu.Unlock()
		w.Header().Set("Content-Type", "application/json")
		json.NewEncoder(w).Encode(map[string]uint64{"revision": current})
		return
	}
	if action == "settings" && r.Method == "GET" {
		w.Header().Set("Content-Type", "application/json")
		b.mu.Lock()
		status := b.fetchStatus
		b.mu.Unlock()
		json.NewEncoder(w).Encode(map[string]interface{}{"fontScale": savedFontScale(), "serverHost": savedServerHost(), "connection": status, "attention": savedAttentionConfig(), "attentionAvailable": b.alerts != nil})
		return
	}
	if action == "index.html" && r.Method == "GET" {
		log.Print("Native UI index requested")
		w.Header().Set("Content-Type", "text/html; charset=utf-8")
		w.Write(b.html)
		return
	}
	if action == "api" && r.Method == "GET" {
		b.mu.Lock()
		raw := append([]byte(nil), b.data...)
		received := b.receivedAt
		revision := b.displayRevision
		pending := b.pendingAlertRevision > 0
		b.mu.Unlock()
		if len(raw) == 0 {
			http.Error(w, "Connecting to paired Mac", 503)
			return
		}
		var value map[string]interface{}
		if json.Unmarshal(raw, &value) != nil {
			http.Error(w, "Invalid cache", 503)
			return
		}
		age := time.Since(received).Seconds()
		if stamp, ok := value["serverTime"].(float64); ok {
			value["serverTime"] = stamp + float64(int64(age))
		}
		if age > (b.pollInterval(raw) + 40*time.Second).Seconds() {
			value["error"] = true
			value["stale"] = true
		}
		value["displayRevision"] = revision
		value["attentionPending"] = pending
		w.Header().Set("Content-Type", "application/json")
		json.NewEncoder(w).Encode(value)
		return
	}
	if r.Method != "POST" {
		http.Error(w, "Method not allowed", 405)
		return
	}
	switch action {
	case "rendered":
		revision, e := strconv.ParseUint(r.URL.Query().Get("revision"), 10, 64)
		if e != nil || revision == 0 {
			http.Error(w, "Invalid page revision", 400)
			return
		}
		b.mu.Lock()
		if revision > b.displayRevision {
			b.mu.Unlock()
			http.Error(w, "Page revision not received", 400)
			return
		}
		if b.pendingAlertRevision > 0 && revision >= b.pendingAlertRevision {
			b.pendingAlertRevision = 0
			log.Printf("Page updated revision=%d; starting change reminder", revision)
			// Queue while holding the revision lock so a newer change cannot be
			// confused with the page just acknowledged. changed() is nonblocking.
			b.alerts.changed()
		}
		b.mu.Unlock()
	case "attention":
		interval, e1 := strconv.Atoi(r.URL.Query().Get("interval"))
		count, e2 := strconv.Atoi(r.URL.Query().Get("count"))
		hold, e3 := strconv.Atoi(r.URL.Query().Get("hold"))
		region, e4 := 5, error(nil)
		if value := r.URL.Query().Get("region"); value != "" {
			region, e4 = strconv.Atoi(value)
		}
		enabled := r.URL.Query().Get("enabled")
		config := attentionConfig{enabled == "1", interval, count, hold, region}
		if e1 != nil || e2 != nil || e3 != nil || e4 != nil || (enabled != "0" && enabled != "1") || !config.valid() {
			http.Error(w, "Invalid attention settings", 400)
			return
		}
		raw, _ := json.Marshal(config)
		if e := atomicWrite(filepath.Join(root, "attention.json"), raw); e != nil {
			http.Error(w, "Settings not saved", 500)
			return
		}
		b.mu.Lock()
		b.pendingAlertRevision = 0
		b.mu.Unlock()
		b.alerts.configure(config.pattern())
	case "host":
		value := strings.TrimSpace(r.URL.Query().Get("value"))
		if !validServerHost(value) {
			http.Error(w, "Private IPv4 address required", 400)
			return
		}
		if e := atomicWrite(filepath.Join(root, "server-host"), []byte(value)); e != nil {
			http.Error(w, "Preference not saved", 500)
			return
		}
		select {
		case b.wake <- struct{}{}:
		default:
		}
	case "font":
		value, e := strconv.Atoi(r.URL.Query().Get("value"))
		if e != nil || !validFontScale(value) {
			http.Error(w, "Invalid font scale", 400)
			return
		}
		if e = atomicWrite(filepath.Join(root, "font-scale"), []byte(strconv.Itoa(value))); e != nil {
			http.Error(w, "Preference not saved", 500)
			return
		}
	case "orientation":
		value := r.URL.Query().Get("value")
		if !orientation(value) {
			http.Error(w, "Invalid orientation", 400)
			return
		}
		b.rotateMu.Lock()
		defer b.rotateMu.Unlock()
		_, windowErr := configureOwnWindow(0)
		log.Printf("Orientation requested=%s own-window-ready=%t", value, windowErr == nil)
		if e := lipcSet("com.lab126.winmgr", "orientationLock", value); e != nil {
			http.Error(w, "Rotation failed", 503)
			return
		}
		if e := atomicWrite(filepath.Join(root, "orientation"), []byte(value)); e != nil {
			http.Error(w, "Preference not saved", 500)
			return
		}
		b.current = value
		select {
		case b.audit <- struct{}{}:
		default:
		}
		log.Printf("Orientation requested=%s lock=%s actual=%s", value, lipcGet("com.lab126.winmgr", "orientationLock"), lipcGet("com.lab126.winmgr", "orientation"))
	case "close":
		b.stop()
	default:
		http.NotFound(w, r)
		return
	}
	w.WriteHeader(204)
}
func main() {
	if len(os.Args) > 1 && os.Args[1] == "stop" {
		pidRaw, _ := os.ReadFile(filepath.Join(root, "native.pid"))
		pid, _ := strconv.Atoi(strings.TrimSpace(string(pidRaw)))
		cmdline, _ := os.ReadFile(fmt.Sprintf("/proc/%d/cmdline", pid))
		if pid > 1 && strings.HasPrefix(string(cmdline), root+"/native-dashboard\x00") {
			p, e := os.FindProcess(pid)
			if e == nil {
				p.Signal(syscall.SIGTERM)
			}
		}
		return
	}
	if e := run(); e != nil {
		fmt.Fprintln(os.Stderr, "Native dashboard could not start:", e)
		os.Exit(1)
	}
}
func run() error {
	listener, err := net.Listen("tcp4", "127.0.0.1:18765")
	if err != nil {
		return errors.New("local port unavailable")
	}
	defer listener.Close()
	raw, err := os.ReadFile(filepath.Join(root, "pairing.json"))
	if err != nil {
		return errors.New("pairing configuration missing")
	}
	var config Config
	if json.Unmarshal(raw, &config) != nil || len(config.Session) < 24 || !config.valid() {
		return errors.New("invalid pairing configuration")
	}
	key, err := hex.DecodeString(config.DiscoveryKey)
	if err != nil || len(key) != 32 {
		return errors.New("invalid discovery key")
	}
	tokenRaw := make([]byte, 24)
	if _, err = rand.Read(tokenRaw); err != nil {
		return err
	}
	token := hex.EncodeToString(tokenRaw)
	ctx, cancel := signal.NotifyContext(context.Background(), syscall.SIGINT, syscall.SIGTERM, syscall.SIGHUP)
	defer cancel()
	b := &Bridge{config: config, key: key, token: token, stop: cancel, wake: make(chan struct{}, 1), audit: make(chan struct{}, 1), client: &http.Client{Timeout: 8 * time.Second, Transport: &http.Transport{Proxy: nil}, CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }}}
	html, err := os.ReadFile(filepath.Join(root, "native.html"))
	if err != nil {
		return errors.New("local UI missing")
	}
	html = []byte(strings.ReplaceAll(string(html), "__LOCAL_API__", "http://127.0.0.1:18765/"+token+"/"))
	b.html = html
	manifest, err := os.ReadFile(filepath.Join(root, "config.xml"))
	if err != nil {
		return errors.New("app manifest missing")
	}
	manifest = []byte(strings.ReplaceAll(string(manifest), `src="index.html"`, `src="http://127.0.0.1:18765/`+token+`/index.html"`))
	if info, e := os.Stat(filepath.Join(appDir, "config.xml")); e == nil {
		log.Printf("Previous app manifest permissions: %04o", info.Mode().Perm())
	}
	if err = os.WriteFile(filepath.Join(appDir, "config.xml"), manifest, 0644); err != nil {
		return errors.New("cannot prepare system app manifest")
	}
	// Scriptlets use umask 077; Mesquite runs as framework, not root.
	if err = os.Chmod(filepath.Join(appDir, "config.xml"), 0644); err != nil {
		return errors.New("cannot share manifest with framework")
	}
	if err = os.WriteFile(filepath.Join(appDir, "index.html"), html, 0644); err != nil {
		return errors.New("cannot mirror system app UI")
	}
	if err = os.Chmod(filepath.Join(appDir, "index.html"), 0644); err != nil {
		return errors.New("cannot share UI with framework")
	}
	log.Print("Native manifest and local UI prepared with framework-readable permissions")
	if err = atomicWrite(filepath.Join(root, "native.pid"), []byte(strconv.Itoa(os.Getpid()))); err != nil {
		return err
	}
	defer os.Remove(filepath.Join(root, "native.pid"))
	oldRotation := lipcGet("com.lab126.winmgr", "orientationLock")
	oldPower := lipcGet("com.lab126.powerd", "preventScreenSaver")
	defer func() {
		b.rotateMu.Lock()
		defer b.rotateMu.Unlock()
		if oldRotation != "" {
			lipcSet("com.lab126.winmgr", "orientationLock", oldRotation)
		}
		if oldPower == "0" || oldPower == "1" {
			lipcSet("com.lab126.powerd", "preventScreenSaver", oldPower)
		}
		lipcSet("com.lab126.appmgrd", "stop", "app://"+appID)
	}()
	if driver, e := newKindleFrontlightConfigured(config.frontlightMax(), config.FrontlightEnabled == nil || *config.FrontlightEnabled); e == nil {
		b.alerts = newLightAlerts(driver, savedAttentionConfig().pattern(), frontlightForeground)
		defer b.alerts.close()
	} else {
		log.Print("Frontlight alerts unavailable: " + e.Error())
	}
	server := &http.Server{Handler: http.HandlerFunc(b.handler), ReadHeaderTimeout: 3 * time.Second, ReadTimeout: 5 * time.Second, WriteTimeout: 35 * time.Second, MaxHeaderBytes: 4096}
	go server.Serve(listener)
	defer server.Close()
	// A physical power press closes the display session and releases its hold.
	events := exec.CommandContext(ctx, "lipc-wait-event", "-m", "-l", "*")
	events.Stdin = strings.NewReader("com.lab126.powerd\ncom.lab126.appmgrd\n")
	output, e := events.StdoutPipe()
	if e != nil {
		return errors.New("native power listener unavailable")
	}
	if e = events.Start(); e != nil {
		return errors.New("native power listener unavailable")
	}
	go func() {
		scanner := bufio.NewScanner(output)
		for scanner.Scan() {
			if strings.Contains(scanner.Text(), "powerButtonPressed") || strings.Contains(scanner.Text(), "PowerButtonQuickPress") {
				cancel()
				break
			}
			line := scanner.Text()
			for _, event := range []string{"appStarted", "appPaused", "appStateChange", "processExited", "goingToScreenSaver", "readyToSuspend", "resuming", "charging", "notCharging"} {
				if strings.Contains(line, event) {
					select {
					case b.audit <- struct{}{}:
					default:
					}
					break
				}
			}
		}
		events.Wait()
		cancel()
	}()
	defer events.Process.Kill()
	go b.followPush(ctx)
	go func() {
		for {
			b.fetch()
			select {
			case <-ctx.Done():
				return
			case <-b.wake:
			case <-time.After(b.nextDelay()):
			}
		}
	}()
	// Wait for the library Scriptlet to leave the foreground before starting WAF.
	time.Sleep(3 * time.Second)
	for i := 0; i < 10; i++ {
		active := lipcGet("com.lab126.appmgrd", "activeApp")
		if !strings.Contains(active, "shell_integration") && !strings.Contains(strings.ToLower(active), "kual") {
			break
		}
		time.Sleep(time.Second)
	}
	if err = lipcSet("com.lab126.appmgrd", "start", "app://"+appID); err != nil {
		return errors.New("system app launch failed")
	}
	log.Print("Native application launch accepted")
	deadline := time.Now().Add(30 * time.Second)
	entered, holdApplied := false, false
	var ownWindow uint32
	windowLogged := false
	tick := time.NewTicker(2 * time.Second)
	defer tick.Stop()
	for {
		select {
		case <-ctx.Done():
			return nil
		case <-tick.C:
		case <-b.audit:
		}
		active := lipcGet("com.lab126.appmgrd", "activeApp")
		if active == appID || active == "app://"+appID {
			var e error
			ownWindow, e = configureOwnWindow(ownWindow)
			if !windowLogged {
				log.Printf("Fullscreen and orientation window metadata ready=%t", e == nil)
				windowLogged = true
			}
			if !entered {
				log.Print("Native application entered foreground; event supervision with 60-second audit")
				entered = true
				tick.Reset(60 * time.Second)
				v, _ := os.ReadFile(filepath.Join(root, "orientation"))
				value := strings.TrimSpace(string(v))
				if orientation(value) {
					lipcSet("com.lab126.winmgr", "orientationLock", value)
				}
			}
			phase := lipcGet("com.lab126.powerd", "state")
			switch phase {
			case "screenSaver", "suspended", "readyToSuspend":
				b.alerts.setActive(false)
				if holdApplied {
					lipcSet("com.lab126.powerd", "preventScreenSaver", oldPower)
					holdApplied = false
				}
			default:
				b.alerts.setActive(true)
				if oldPower == "0" && !holdApplied {
					if (config.PreventSleep == nil || *config.PreventSleep) && lipcSet("com.lab126.powerd", "preventScreenSaver", "1") == nil {
						holdApplied = true
					}
				}
			}
		} else if entered && active != "" {
			return nil
		} else if time.Now().After(deadline) {
			return errors.New("system app did not enter foreground")
		}
	}
}
