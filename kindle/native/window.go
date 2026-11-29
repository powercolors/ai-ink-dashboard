package main

// Kindle's Awesome window manager uses WM_NAME metadata for chrome and
// supported orientations. Change only this app's application window.
import (
	"encoding/binary"
	"errors"
	"io"
	"net"
	"strings"
	"time"
)

var le = binary.LittleEndian

func pad4(n int) int { return (n + 3) &^ 3 }
func ownWindowTitle(title string) (string, bool) {
	parts := strings.Split(title, "_")
	values := map[string]string{}
	for _, p := range parts {
		kv := strings.SplitN(p, ":", 2)
		if len(kv) == 2 {
			values[kv[0]] = kv[1]
		}
	}
	if values["ID"] != appID || values["L"] != "A" || values["N"] != "application" {
		return title, false
	}
	seenPC, seenO := false, false
	for i, p := range parts {
		if strings.HasPrefix(p, "PC:") {
			parts[i] = "PC:N"
			seenPC = true
		}
		if strings.HasPrefix(p, "O:") {
			parts[i] = "O:ULR"
			seenO = true
		}
	}
	if !seenPC {
		parts = append(parts, "PC:N")
	}
	if !seenO {
		parts = append(parts, "O:ULR")
	}
	return strings.Join(parts, "_"), true
}

type xClient struct {
	conn net.Conn
	root uint32
}

func openX() (*xClient, error) {
	conn, e := net.DialTimeout("unix", "/tmp/.X11-unix/X0", time.Second)
	if e != nil {
		return nil, e
	}
	conn.SetDeadline(time.Now().Add(3 * time.Second))
	hello := make([]byte, 12)
	hello[0] = 'l'
	le.PutUint16(hello[2:], 11)
	if _, e = conn.Write(hello); e != nil {
		conn.Close()
		return nil, e
	}
	header := make([]byte, 8)
	if _, e = io.ReadFull(conn, header); e != nil {
		conn.Close()
		return nil, e
	}
	size := int(le.Uint16(header[6:])) * 4
	if size > 65536 {
		conn.Close()
		return nil, errors.New("oversized X setup")
	}
	body := make([]byte, size)
	if _, e = io.ReadFull(conn, body); e != nil {
		conn.Close()
		return nil, e
	}
	if header[0] != 1 || len(body) < 32 || body[20] < 1 {
		conn.Close()
		return nil, errors.New("X setup not accepted")
	}
	offset := 32 + pad4(int(le.Uint16(body[16:]))) + int(body[21])*8
	if offset+4 > len(body) {
		conn.Close()
		return nil, errors.New("invalid X screen")
	}
	return &xClient{conn, le.Uint32(body[offset:])}, nil
}
func (x *xClient) reply(request []byte) ([]byte, []byte, error) {
	x.conn.SetDeadline(time.Now().Add(3 * time.Second))
	if _, e := x.conn.Write(request); e != nil {
		return nil, nil, e
	}
	for {
		header := make([]byte, 32)
		if _, e := io.ReadFull(x.conn, header); e != nil {
			return nil, nil, e
		}
		if header[0] == 0 {
			return nil, nil, errors.New("X request rejected")
		}
		if header[0] != 1 {
			continue
		}
		size := int(le.Uint32(header[4:])) * 4
		if size > 1048576 {
			return nil, nil, errors.New("oversized X reply")
		}
		body := make([]byte, size)
		_, e := io.ReadFull(x.conn, body)
		return header, body, e
	}
}
func (x *xClient) title(window uint32) (string, error) {
	r := make([]byte, 24)
	r[0] = 20
	le.PutUint16(r[2:], 6)
	le.PutUint32(r[4:], window)
	le.PutUint32(r[8:], 39)
	le.PutUint32(r[20:], 1024)
	h, body, e := x.reply(r)
	if e != nil {
		return "", e
	}
	if h[1] != 8 {
		return "", nil
	}
	size := int(le.Uint32(h[16:]))
	if size > len(body) {
		return "", errors.New("invalid window title")
	}
	return string(body[:size]), nil
}
func (x *xClient) children(window uint32) ([]uint32, error) {
	r := make([]byte, 8)
	r[0] = 15
	le.PutUint16(r[2:], 2)
	le.PutUint32(r[4:], window)
	h, body, e := x.reply(r)
	if e != nil {
		return nil, e
	}
	count := int(le.Uint16(h[16:]))
	if count*4 > len(body) {
		return nil, errors.New("invalid window tree")
	}
	ids := make([]uint32, count)
	for i := range ids {
		ids[i] = le.Uint32(body[i*4:])
	}
	return ids, nil
}
func (x *xClient) atom(name string) (uint32, error) {
	r := make([]byte, 8+pad4(len(name)))
	r[0] = 16
	le.PutUint16(r[2:], uint16(len(r)/4))
	le.PutUint16(r[4:], uint16(len(name)))
	copy(r[8:], name)
	h, _, e := x.reply(r)
	if e != nil {
		return 0, e
	}
	return le.Uint32(h[8:]), nil
}
func (x *xClient) setTitle(window uint32, title string) error {
	set := func(property, kind uint32) error {
		r := make([]byte, 24+pad4(len(title)))
		r[0] = 18
		le.PutUint16(r[2:], uint16(len(r)/4))
		le.PutUint32(r[4:], window)
		le.PutUint32(r[8:], property)
		le.PutUint32(r[12:], kind)
		r[16] = 8
		le.PutUint32(r[20:], uint32(len(title)))
		copy(r[24:], title)
		_, e := x.conn.Write(r)
		return e
	}
	if e := set(39, 31); e != nil {
		return e
	}
	prop, e := x.atom("_NET_WM_NAME")
	if e != nil {
		return e
	}
	kind, e := x.atom("UTF8_STRING")
	if e != nil {
		return e
	}
	if e = set(prop, kind); e != nil {
		return e
	}
	r := []byte{43, 0, 1, 0}
	_, _, e = x.reply(r)
	return e
}
func configureOwnWindow(known uint32) (uint32, error) {
	x, e := openX()
	if e != nil {
		return 0, e
	}
	defer x.conn.Close()
	if known != 0 {
		title, e := x.title(known)
		if e == nil {
			wanted, own := ownWindowTitle(title)
			if own {
				if wanted != title {
					e = x.setTitle(known, wanted)
				}
				return known, e
			}
		}
	}
	queue := []uint32{x.root}
	visited := 0
	for len(queue) > 0 && visited < 256 {
		window := queue[0]
		queue = queue[1:]
		visited++
		title, e := x.title(window)
		if e != nil {
			continue
		}
		wanted, own := ownWindowTitle(title)
		if own {
			if wanted != title {
				e = x.setTitle(window, wanted)
			}
			return window, e
		}
		children, e := x.children(window)
		if e == nil {
			queue = append(queue, children...)
		}
	}
	return 0, errors.New("own app window not found")
}
