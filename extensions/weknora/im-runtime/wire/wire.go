// Package sywire carries only DingTalk channel data over a private shared
// Unix-socket directory. Neither peer listens on a network interface.
package sywire

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"net"
	"net/http"
	"os"
	"time"

	"github.com/Tencent/WeKnora/internal/im"
)

const (
	AppSocket    = "/run/sy-im/weknora.sock"
	WorkerSocket = "/run/sy-im/dingtalk.sock"
	FileLimit    = 20 << 20
)

// Each binding gets a fresh Key. Never persist these fields or log the payload.
type Config struct {
	ID, Key, Client, Secret, Template string
}

type Request struct {
	Key                         string
	Message                     *im.IncomingMessage
	Reply                       *im.ReplyMessage
	Name, Kind, Stream, Content string
	Data                        []byte
}

func Serve(path string, h http.Handler) (*http.Server, error) {
	if info, err := os.Lstat(path); err == nil {
		if info.Mode()&os.ModeSocket == 0 {
			return nil, errors.New("unexpected IM socket path")
		}
		c, e := net.DialTimeout("unix", path, time.Second)
		if e == nil {
			c.Close()
			return nil, errors.New("IM socket already active")
		}
		if err = os.Remove(path); err != nil {
			return nil, err
		}
	}
	ln, err := net.Listen("unix", path)
	if err != nil {
		return nil, err
	}
	if err = os.Chmod(path, 0600); err != nil {
		ln.Close()
		return nil, err
	}
	server := &http.Server{Handler: h, ReadHeaderTimeout: 5 * time.Second, ReadTimeout: time.Minute, IdleTimeout: 15 * time.Second}
	go server.Serve(ln)
	return server, nil
}

func Client(path string) *http.Client {
	dialer := net.Dialer{Timeout: 2 * time.Second}
	return &http.Client{Timeout: 3 * time.Minute,
		CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse },
		Transport: &http.Transport{IdleConnTimeout: 10 * time.Second, DialContext: func(ctx context.Context, _, _ string) (net.Conn, error) {
			return dialer.DialContext(ctx, "unix", path)
		}}}
}

// No automatic retries for non-idempotent outbound requests.
func Call(ctx context.Context, c *http.Client, path string, v Request) (*http.Response, error) {
	b, err := json.Marshal(v)
	if err != nil {
		return nil, err
	}
	req, err := http.NewRequestWithContext(ctx, http.MethodPost, "http://local"+path, bytes.NewReader(b))
	if err != nil {
		return nil, err
	}
	res, err := c.Do(req)
	if err != nil {
		return nil, err
	}
	if res.StatusCode != http.StatusOK {
		res.Body.Close()
		return nil, fmt.Errorf("IM bridge %s returned %d", path, res.StatusCode)
	}
	return res, nil
}
