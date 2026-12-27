// This replaces the DingTalk package in the app's disposable build tree only.
// WeKnora still selects the active channels and owns all conversation state.
package dingtalk

import (
	"context"
	"crypto/rand"
	"encoding/base64"
	"encoding/json"
	"errors"
	"io"
	"net/http"
	"sync"

	"github.com/Tencent/WeKnora/internal/im"
	"github.com/Tencent/WeKnora/internal/im/sywire"
	"github.com/gin-gonic/gin"
)

type registry struct {
	mu       sync.RWMutex
	channels map[string]*binding
}

type binding struct {
	sywire.Config
	owner  *registry
	handle func(context.Context, *im.IncomingMessage) error
}

func (p *registry) bind(c sywire.Config, h func(context.Context, *im.IncomingMessage) error) *binding {
	c.Key = rand.Text()
	b := &binding{c, p, h}
	p.mu.Lock()
	p.channels[c.ID] = b
	p.mu.Unlock()
	return b
}

func (b *binding) cancel() {
	p := b.owner
	p.mu.Lock()
	if p.channels[b.ID] == b {
		delete(p.channels, b.ID)
	}
	p.mu.Unlock()
}

func (p *registry) ServeHTTP(w http.ResponseWriter, r *http.Request) {
	if r.Method == http.MethodGet && r.URL.Path == "/config" {
		p.mu.RLock()
		channels := make([]sywire.Config, 0, len(p.channels))
		for _, b := range p.channels {
			channels = append(channels, b.Config)
		}
		p.mu.RUnlock()
		w.Header().Set("Cache-Control", "no-store")
		json.NewEncoder(w).Encode(channels)
		return
	}
	var req sywire.Request
	if r.Method != http.MethodPost || r.URL.Path != "/incoming" || json.NewDecoder(http.MaxBytesReader(w, r.Body, 8<<20)).Decode(&req) != nil || req.Message == nil || req.Message.Platform != im.PlatformDingtalk {
		w.WriteHeader(http.StatusBadRequest)
		return
	}
	p.mu.RLock()
	var active *binding
	for _, b := range p.channels {
		if b.Key == req.Key {
			active = b
			break
		}
	}
	p.mu.RUnlock()
	if active == nil {
		w.WriteHeader(http.StatusGone)
		return
	}
	// The native queue may outlive this HTTP callback.
	if err := active.handle(context.WithoutCancel(r.Context()), req.Message); err != nil {
		w.WriteHeader(http.StatusBadGateway)
	}
}

var worker = sywire.Client(sywire.WorkerSocket)
var errWebhook = errors.New("DingTalk only supports Stream mode")

func NewFactory() im.AdapterFactory {
	p := &registry{channels: make(map[string]*binding)}
	_, listenErr := sywire.Serve(sywire.AppSocket, p)
	return func(ctx context.Context, ch *im.IMChannel, h func(context.Context, *im.IncomingMessage) error) (im.Adapter, context.CancelFunc, error) {
		if listenErr != nil {
			return nil, nil, listenErr
		}
		if im.ResolveMode(ch, "websocket") != "websocket" {
			return nil, nil, errWebhook
		}
		creds, err := im.ParseCredentials(ch.Credentials)
		if err != nil {
			return nil, nil, errors.New("invalid DingTalk credentials")
		}
		cfg := sywire.Config{ID: ch.ID, Client: im.GetString(creds, "client_id"), Secret: im.GetString(creds, "client_secret"), Template: im.GetString(creds, "card_template_id")}
		if cfg.Client == "" || cfg.Secret == "" {
			return nil, nil, errors.New("missing DingTalk credentials")
		}
		b := p.bind(cfg, h)
		return &Adapter{key: b.Key}, b.cancel, nil
	}
}

type Adapter struct{ key string }

var (
	_ im.Adapter        = (*Adapter)(nil)
	_ im.StreamSender   = (*Adapter)(nil)
	_ im.FileSender     = (*Adapter)(nil)
	_ im.FileDownloader = (*Adapter)(nil)
)

func (*Adapter) Platform() im.Platform                                   { return im.PlatformDingtalk }
func (*Adapter) VerifyCallback(*gin.Context) error                       { return errWebhook }
func (*Adapter) ParseCallback(*gin.Context) (*im.IncomingMessage, error) { return nil, errWebhook }
func (*Adapter) HandleURLVerification(*gin.Context) bool                 { return false }

func (p *Adapter) send(ctx context.Context, path string, r sywire.Request) error {
	r.Key = p.key
	res, err := sywire.Call(ctx, worker, path, r)
	if err != nil {
		return err
	}
	return res.Body.Close()
}
func (p *Adapter) SendReply(ctx context.Context, msg *im.IncomingMessage, reply *im.ReplyMessage) error {
	return p.send(ctx, "/reply", sywire.Request{Message: msg, Reply: reply})
}
func (p *Adapter) SendFile(ctx context.Context, msg *im.IncomingMessage, name, kind string, reader io.Reader) error {
	data, err := io.ReadAll(io.LimitReader(reader, sywire.FileLimit+1))
	if err != nil {
		return err
	}
	if len(data) > sywire.FileLimit {
		return errors.New("DingTalk file exceeds 20 MiB limit")
	}
	return p.send(ctx, "/file", sywire.Request{Message: msg, Name: name, Kind: kind, Data: data})
}
func (p *Adapter) DownloadFile(ctx context.Context, msg *im.IncomingMessage) (io.ReadCloser, string, error) {
	res, err := sywire.Call(ctx, worker, "/download", sywire.Request{Key: p.key, Message: msg})
	if err != nil {
		return nil, "", err
	}
	name, err := base64.StdEncoding.DecodeString(res.Header.Get("X-File-Name"))
	if err != nil {
		res.Body.Close()
		return nil, "", err
	}
	return res.Body, string(name), nil
}
func (p *Adapter) StartStream(ctx context.Context, msg *im.IncomingMessage) (string, error) {
	res, err := sywire.Call(ctx, worker, "/start", sywire.Request{Key: p.key, Message: msg})
	if err != nil {
		return "", err
	}
	defer res.Body.Close()
	b, err := io.ReadAll(io.LimitReader(res.Body, 4096))
	return string(b), err
}
func (p *Adapter) UpdateStreamContent(ctx context.Context, msg *im.IncomingMessage, id, content string) error {
	return p.send(ctx, "/update", sywire.Request{Message: msg, Stream: id, Content: content})
}
func (p *Adapter) FinalizeStream(ctx context.Context, msg *im.IncomingMessage, id, content string) error {
	return p.send(ctx, "/finalize", sywire.Request{Message: msg, Stream: id, Content: content})
}
func (p *Adapter) EndStream(ctx context.Context, msg *im.IncomingMessage, id string) error {
	return p.send(ctx, "/end", sywire.Request{Message: msg, Stream: id})
}
