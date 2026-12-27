package dingtalk

import (
	"context"
	"encoding/json"
	"net/http"
	"path/filepath"
	"testing"

	"github.com/Tencent/WeKnora/internal/im"
	"github.com/Tencent/WeKnora/internal/im/sywire"
)

func TestScopedCallbackAndRevocation(t *testing.T) {
	p := &registry{channels: map[string]*binding{}}
	socket := filepath.Join(t.TempDir(), "app.sock")
	server, err := sywire.Serve(socket, p)
	if err != nil {
		t.Fatal(err)
	}
	defer server.Close()
	ctx := context.Background()
	got := make(chan string, 2)
	bind := func(id string) *binding {
		return p.bind(sywire.Config{ID: id}, func(ctx context.Context, msg *im.IncomingMessage) error { got <- id + msg.Content; return nil })
	}
	old := bind("A")
	other := bind("B")
	fresh := bind("A")
	old.cancel()
	client := sywire.Client(socket)
	defer client.CloseIdleConnections()
	callback := func(b *binding) error {
		res, err := sywire.Call(ctx, client, "/incoming", sywire.Request{Key: b.Key, Message: &im.IncomingMessage{Platform: im.PlatformDingtalk, Content: "hello"}})
		if err == nil {
			res.Body.Close()
		}
		return err
	}
	if err := callback(old); err == nil {
		t.Fatal("stale channel callback accepted")
	}
	if err := callback(other); err != nil {
		t.Fatal(err)
	}
	if err := callback(fresh); err != nil {
		t.Fatal(err)
	}
	if <-got != "Bhello" || <-got != "Ahello" {
		t.Fatal("wrong callback")
	}
	fresh.cancel()
	if err := callback(fresh); err == nil {
		t.Fatal("revoked callback accepted")
	}
	res, err := client.Get("http://local/config")
	if err != nil {
		t.Fatal(err)
	}
	defer res.Body.Close()
	var cfg []sywire.Config
	if res.StatusCode != http.StatusOK || json.NewDecoder(res.Body).Decode(&cfg) != nil || len(cfg) != 1 || cfg[0].Key != other.Key {
		t.Fatal("unexpected active channels")
	}
}
