package main

import (
	"context"
	"io"
	"path/filepath"
	"strings"
	"testing"

	"github.com/Tencent/WeKnora/internal/im"
	"github.com/Tencent/WeKnora/internal/im/sywire"
)

type fake struct {
	transport
	text chan string
}

func (f *fake) SendReply(ctx context.Context, m *im.IncomingMessage, r *im.ReplyMessage) error {
	f.text <- m.ChatID + r.Content
	return nil
}
func (f *fake) SendFile(ctx context.Context, m *im.IncomingMessage, name, kind string, reader io.Reader) error {
	body, err := io.ReadAll(reader)
	f.text <- name + kind + string(body)
	return err
}
func (f *fake) DownloadFile(ctx context.Context, m *im.IncomingMessage) (io.ReadCloser, string, error) {
	return io.NopCloser(strings.NewReader("download")), m.FileName, nil
}
func (f *fake) StartStream(context.Context, *im.IncomingMessage) (string, error) {
	return "stream", nil
}
func (f *fake) EndStream(context.Context, *im.IncomingMessage, string) error { return nil }

func TestForwardAndBusy(t *testing.T) {
	ctx := context.Background()
	w := newWorker()
	mock := &fake{text: make(chan string, 3)}
	w.live["A"] = &connection{adapter: mock}
	socket := filepath.Join(t.TempDir(), "plugin.sock")
	server, err := sywire.Serve(socket, w)
	if err != nil {
		t.Fatal(err)
	}
	defer server.Close()
	client := sywire.Client(socket)
	defer client.CloseIdleConnections()
	req := sywire.Request{Key: "stale", Message: &im.IncomingMessage{ChatID: "group", FileName: "表格.xlsx"}, Reply: &im.ReplyMessage{Content: "! "}}
	if _, err = sywire.Call(ctx, client, "/reply", req); err == nil {
		t.Fatal("wrong key allowed")
	}
	req.Key = "A"
	call := func(path string) string {
		res, err := sywire.Call(ctx, client, path, req)
		if err != nil {
			t.Fatal(err)
		}
		defer res.Body.Close()
		b, err := io.ReadAll(res.Body)
		if err != nil {
			t.Fatal(err)
		}
		return string(b)
	}
	call("/reply")
	if <-mock.text != "group! " {
		t.Fatal("reply changed")
	}
	req.Name, req.Kind, req.Data = "f", "txt", []byte("upload")
	call("/file")
	if <-mock.text != "ftxtupload" || call("/download") != "download" {
		t.Fatal("attachment changed")
	}
	req.Stream = call("/start")
	if req.Stream != "stream" || w.health().Busy != 1 {
		t.Fatal("stream not protected")
	}
	call("/end")
	if w.health().Busy != 0 {
		t.Fatal("busy after end")
	}
}
