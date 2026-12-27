// The only process that holds DingTalk connections. Configuration is obtained
// in memory from the current WeKnora leader, never from a file or the DB.
package main

import (
	"bytes"
	"context"
	"crypto/sha256"
	"encoding/base64"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"os"
	"os/signal"
	"sync"
	"sync/atomic"
	"syscall"
	"time"

	"github.com/Tencent/WeKnora/internal/im"
	"github.com/Tencent/WeKnora/internal/im/dingtalk"
	"github.com/Tencent/WeKnora/internal/im/sywire"
)

type transport interface {
	im.Adapter
	im.StreamSender
	im.FileDownloader
	im.FileSender
}

type connection struct {
	adapter transport
	ready   atomic.Bool
	cancel  context.CancelFunc
	done    chan struct{}
}

type health struct {
	Ready    int  `json:"ready"`
	Expected int  `json:"expected"`
	Synced   bool `json:"synced"`
	Busy     int  `json:"busy"`
}

type worker struct {
	app     *http.Client
	mu      sync.Mutex
	live    map[string]*connection
	streams map[[2]string]time.Time
	synced  bool
	active  atomic.Int32
}

func newWorker() *worker {
	return &worker{app: sywire.Client(sywire.AppSocket), live: make(map[string]*connection), streams: make(map[[2]string]time.Time)}
}
func (w *worker) health() health {
	w.mu.Lock()
	defer w.mu.Unlock()
	h := health{Expected: len(w.live), Synced: w.synced, Busy: int(w.active.Load())}
	for _, c := range w.live {
		if c.ready.Load() {
			h.Ready++
		}
	}
	for key, t := range w.streams {
		// Native DingTalk also discards orphaned stream state after five minutes.
		if time.Since(t) > 5*time.Minute {
			delete(w.streams, key)
		} else {
			h.Busy++
		}
	}
	return h
}

func (w *worker) connect(ctx context.Context, cfg sywire.Config) *connection {
	ctx, cancel := context.WithCancel(ctx)
	c := &connection{adapter: dingtalk.NewAdapter(cfg.Client, cfg.Secret, cfg.Template), cancel: cancel, done: make(chan struct{})}
	ref := sha256.Sum256([]byte(cfg.ID))
	receive := func(ctx context.Context, msg *im.IncomingMessage) error {
		w.active.Add(1)
		defer w.active.Add(-1)
		res, err := sywire.Call(ctx, w.app, "/incoming", sywire.Request{Key: cfg.Key, Message: msg})
		if err != nil {
			return err
		}
		return res.Body.Close()
	}
	go func() {
		defer close(c.done)
		im.RunSupervised(ctx, im.SupervisorConfig{Name: fmt.Sprintf("DingTalk channel_ref=%x", ref[:6]), Connect: func(ctx context.Context) (func(), error) {
			cli := dingtalk.NewLongConnClient(cfg.Client, cfg.Secret, receive)
			if err := cli.Start(ctx); err != nil {
				cli.Close()
				return nil, errors.New("DingTalk Stream handshake failed")
			}
			c.ready.Store(true)
			fmt.Printf("[sy-im] dingtalk stream ready channel_ref=%x\n", ref[:6])
			return func() { c.ready.Store(false); cli.Close() }, nil
		}})
	}()
	return c
}

func (w *worker) config(ctx context.Context) (map[string]sywire.Config, error) {
	ctx, cancel := context.WithTimeout(ctx, 2*time.Second)
	defer cancel()
	r, err := http.NewRequestWithContext(ctx, "GET", "http://local/config", nil)
	if err != nil {
		return nil, err
	}
	res, err := w.app.Do(r)
	if err != nil {
		return nil, err
	}
	defer res.Body.Close()
	var items []sywire.Config
	if res.StatusCode != 200 || json.NewDecoder(io.LimitReader(res.Body, 4<<20)).Decode(&items) != nil {
		return nil, errors.New("configuration unavailable")
	}
	out := make(map[string]sywire.Config, len(items))
	for _, cfg := range items {
		if cfg.Key == "" || cfg.Client == "" || cfg.Secret == "" {
			return nil, errors.New("invalid binding")
		}
		out[cfg.Key] = cfg
	}
	return out, nil
}

// Stop the old connection before accepting another registration of that bot.
// Never hold the registry lock while waiting on the SDK.
func (w *worker) reconcile(ctx context.Context, want map[string]sywire.Config) {
	var closed []*connection
	w.mu.Lock()
	w.synced = false
	for key, c := range w.live {
		if _, ok := want[key]; !ok {
			delete(w.live, key)
			c.cancel()
			closed = append(closed, c)
		}
	}
	for key := range w.streams {
		if w.live[key[0]] == nil {
			delete(w.streams, key)
		}
	}
	w.mu.Unlock()
	for _, c := range closed {
		<-c.done
	}
	w.mu.Lock()
	defer w.mu.Unlock()
	if ctx.Err() != nil {
		return
	}
	for key, cfg := range want {
		if w.live[key] == nil {
			w.live[key] = w.connect(ctx, cfg)
		}
	}
	w.synced = want != nil
}

func (w *worker) loop(ctx context.Context) {
	ticker := time.NewTicker(time.Second)
	defer ticker.Stop()
	defer w.reconcile(ctx, nil)
	for {
		if ctx.Err() != nil {
			return
		}
		// Losing the app socket revokes the worker's current bindings.
		configs, _ := w.config(ctx)
		w.reconcile(ctx, configs)
		select {
		case <-ctx.Done():
			return
		case <-ticker.C:
		}
	}
}

func (w *worker) ServeHTTP(res http.ResponseWriter, r *http.Request) {
	if r.URL.Path == "/health" && r.Method == http.MethodGet {
		res.Header().Set("Content-Type", "application/json")
		json.NewEncoder(res).Encode(w.health())
		return
	}
	w.active.Add(1)
	defer w.active.Add(-1)
	var q sywire.Request
	if r.Method != http.MethodPost || json.NewDecoder(http.MaxBytesReader(res, r.Body, 40<<20)).Decode(&q) != nil || q.Message == nil {
		res.WriteHeader(http.StatusBadRequest)
		return
	}
	w.mu.Lock()
	c := w.live[q.Key]
	w.mu.Unlock()
	if c == nil {
		res.WriteHeader(http.StatusGone)
		return
	}
	a, ctx := c.adapter, r.Context()
	var err error
	switch r.URL.Path {
	case "/reply":
		if q.Reply == nil {
			res.WriteHeader(http.StatusBadRequest)
			return
		}
		err = a.SendReply(ctx, q.Message, q.Reply)
	case "/file":
		if len(q.Data) > sywire.FileLimit {
			res.WriteHeader(http.StatusRequestEntityTooLarge)
			return
		}
		err = a.SendFile(ctx, q.Message, q.Name, q.Kind, bytes.NewReader(q.Data))
	case "/download":
		var body io.ReadCloser
		var name string
		body, name, err = a.DownloadFile(ctx, q.Message)
		if err == nil {
			defer body.Close()
			res.Header().Set("X-File-Name", base64.StdEncoding.EncodeToString([]byte(name)))
			res.WriteHeader(http.StatusOK)
			// Do not return a truncated attachment as a successful download.
			if _, err = io.Copy(res, body); err != nil {
				panic(http.ErrAbortHandler)
			}
		}
	case "/start":
		var id string
		id, err = a.StartStream(ctx, q.Message)
		if err == nil {
			w.mu.Lock()
			w.streams[[2]string{q.Key, id}] = time.Now()
			w.mu.Unlock()
			io.WriteString(res, id)
		}
	case "/update", "/finalize", "/end":
		key := [2]string{q.Key, q.Stream}
		w.mu.Lock()
		_, known := w.streams[key]
		w.mu.Unlock()
		if !known {
			res.WriteHeader(http.StatusGone)
			return
		}
		switch r.URL.Path {
		case "/update":
			err = a.UpdateStreamContent(ctx, q.Message, q.Stream, q.Content)
		case "/finalize":
			err = a.FinalizeStream(ctx, q.Message, q.Stream, q.Content)
		case "/end":
			err = a.EndStream(ctx, q.Message, q.Stream)
			w.mu.Lock()
			delete(w.streams, key)
			w.mu.Unlock()
		}
	default:
		res.WriteHeader(http.StatusNotFound)
		return
	}
	if err != nil {
		res.WriteHeader(http.StatusBadGateway)
	}
}

func main() {
	if len(os.Args) == 2 && os.Args[1] == "--check" {
		// Verify the native adapter and the worker's protocol without real keys.
		var a transport = dingtalk.NewAdapter("", "", "")
		if a.Platform() != im.PlatformDingtalk {
			os.Exit(1)
		}
		return
	}
	if len(os.Args) != 1 {
		os.Exit(2)
	}
	ctx, stop := signal.NotifyContext(context.Background(), syscall.SIGTERM, os.Interrupt)
	defer stop()
	w := newWorker()
	server, err := sywire.Serve(sywire.WorkerSocket, w)
	if err != nil {
		fmt.Fprintln(os.Stderr, "cannot open DingTalk worker socket")
		os.Exit(1)
	}
	done := make(chan struct{})
	go func() { defer close(done); w.loop(ctx) }()
	<-ctx.Done()
	timeout, cancel := context.WithTimeout(context.Background(), 15*time.Second)
	defer cancel()
	server.Shutdown(timeout)
	select {
	case <-done:
	case <-timeout.Done():
		return
	}
	for w.active.Load() != 0 {
		select {
		case <-timeout.Done():
			return
		case <-time.After(50 * time.Millisecond):
		}
	}
}
