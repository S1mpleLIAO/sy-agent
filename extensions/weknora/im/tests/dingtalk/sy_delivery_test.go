package dingtalk

import (
	"context"
	"encoding/json"
	"io"
	"net/http"
	"strings"
	"testing"
	"time"

	"github.com/Tencent/WeKnora/internal/im"
	"github.com/open-dingtalk/dingtalk-stream-sdk-go/chatbot"
)

// Intercept both clients at RoundTrip. No SDK connection or DNS is needed.
type syTransport func(*http.Request) *http.Response

func (f syTransport) RoundTrip(req *http.Request) (*http.Response, error) {
	if req.Body != nil {
		defer req.Body.Close()
	}
	return f(req), nil
}

func syTransportFor(t *testing.T, tr syTransport) *Adapter {
	t.Helper()
	api, downloads := httpClient, downloadHTTPClient
	t.Cleanup(func() { httpClient, downloadHTTPClient = api, downloads })
	httpClient = &http.Client{Transport: tr}
	downloadHTTPClient = &http.Client{Transport: tr, CheckRedirect: downloads.CheckRedirect}
	return &Adapter{clientID: "fixture-robot", token: "fake", tokenExpAt: time.Now().Add(time.Hour)}
}

func syResponse(status int, body string) *http.Response {
	return &http.Response{StatusCode: status, Body: io.NopCloser(strings.NewReader(body))}
}

func TestSYDingTalkStreamDownload(t *testing.T) {
	const payload = "PK\x03\x04test-docx"
	var exchanges, downloads int
	a := syTransportFor(t, func(req *http.Request) *http.Response {
		switch req.URL.Path {
		case "/v1.0/robot/messageFiles/download":
			exchanges++
			var body map[string]string
			if err := json.NewDecoder(req.Body).Decode(&body); err != nil {
				t.Fatal(err)
			}
			if body["robotCode"] != "fixture-robot" || body["downloadCode"] != "fixture-code" {
				t.Fatal("unexpected download exchange")
			}
			return syResponse(200, "{\"downloadUrl\":\"http://fixture.oss-cn-test.aliyuncs.com/sample?t=abc\"}")
		case "/sample":
			downloads++
			if req.Method != "GET" || req.URL.Scheme != "https" || req.URL.RawQuery != "t=abc" {
				t.Fatal("signed URL or TLS upgrade lost")
			}
			if req.Header.Get("x-acs-dingtalk-access-token") != "" {
				t.Fatal("API authorization header leaked to content request")
			}
			return syResponse(200, payload)
		default:
			t.Fatalf("unexpected mock route %s", req.URL.Path)
			return nil
		}
	})
	msg := streamToIncoming(&chatbot.BotCallbackDataModel{
		Msgtype:       "file",
		SenderStaffId: "reader",
		Content:       map[string]string{"downloadCode": "fixture-code", "fileName": "样例.docx"},
	}, a.clientID)
	if msg.MessageType != im.MessageTypeFile || msg.FileName != "样例.docx" || msg.UserID != "reader" {
		t.Fatalf("unexpected callback: %+v", msg)
	}
	reader, name, err := a.DownloadFile(context.Background(), msg)
	if err != nil {
		t.Fatal(err)
	}
	defer reader.Close()
	data, err := io.ReadAll(reader)
	if err != nil || string(data) != payload || name != "样例.docx" || exchanges != 1 || downloads != 1 {
		t.Fatalf("download mismatch: %q, %v", name, err)
	}
}

func TestSYDingTalkFileAndTextDelivery(t *testing.T) {
	for _, tt := range []struct {
		name, kind string
		group      bool
	}{
		{"招标原文节选", "docx", false},
		{"考勤待复核", "xlsx", true},
		{"历史投标方案检索", "", false},
	} {
		t.Run(tt.name, func(t *testing.T) {
			const payload = "PK\x03\x04fixture-output"
			filename := tt.name + "." + tt.kind
			var uploads, messages int
			a := syTransportFor(t, func(req *http.Request) *http.Response {
				if req.Method != http.MethodPost {
					t.Fatalf("unexpected method %s", req.Method)
				}
				if req.URL.Path == "/media/upload" {
					uploads++
					if tt.kind == "" || req.URL.Query().Get("type") != "file" {
						t.Fatal("unexpected multipart upload")
					}
					media, head, err := req.FormFile("media")
					if err != nil {
						t.Fatal(err)
					}
					defer media.Close()
					data, err := io.ReadAll(media)
					if err != nil || string(data) != payload || head.Filename != filename {
						t.Fatalf("corrupted multipart file: %v", err)
					}
					return syResponse(200, "{\"media_id\":\"fake-media\"}")
				}
				messages++
				var msg struct {
					RobotCode, MsgKey, MsgParam, OpenConversationID string
					UserIDs                                         []string
				}
				if err := json.NewDecoder(req.Body).Decode(&msg); err != nil {
					t.Fatal(err)
				}
				if msg.RobotCode != "fixture-robot" {
					t.Fatal("wrong bot")
				}
				if tt.group {
					if req.URL.Path != "/v1.0/robot/groupMessages/send" || msg.OpenConversationID != "team" || len(msg.UserIDs) != 0 {
						t.Fatal("invalid group target")
					}
				} else if req.URL.Path != "/v1.0/robot/oToMessages/batchSend" || len(msg.UserIDs) != 1 || msg.UserIDs[0] != "reader" || msg.OpenConversationID != "" {
					t.Fatal("invalid direct target")
				}
				var param map[string]string
				if err := json.Unmarshal([]byte(msg.MsgParam), &param); err != nil {
					t.Fatal(err)
				}
				if tt.kind == "" {
					if msg.MsgKey != "sampleMarkdown" || !strings.Contains(param["text"], "候选章节") {
						t.Fatal("missing search response")
					}
				} else if msg.MsgKey != "sampleFile" || param["mediaId"] != "fake-media" || param["fileName"] != filename || param["fileType"] != tt.kind {
					t.Fatal("bot returned invalid file metadata")
				}
				return syResponse(200, "{}")
			})
			in := &im.IncomingMessage{ChatType: im.ChatTypeDirect, UserID: "reader"}
			if tt.group {
				in.ChatType, in.ChatID = im.ChatTypeGroup, "team"
			}
			var err error
			wantUploads := 0
			if tt.kind == "" {
				err = a.SendReply(context.Background(), in, &im.ReplyMessage{Content: "候选章节", IsFinal: true})
			} else {
				wantUploads = 1
				err = a.SendFile(context.Background(), in, filename, "."+tt.kind, strings.NewReader(payload))
			}
			if err != nil || messages != 1 || uploads != wantUploads {
				t.Fatalf("uploads=%d messages=%d err=%v", uploads, messages, err)
			}
		})
	}
}

func TestSYDingTalkUploadFailureStopsDelivery(t *testing.T) {
	calls := 0
	a := syTransportFor(t, func(req *http.Request) *http.Response {
		calls++
		if req.URL.Path != "/media/upload" {
			t.Fatal("attempted delivery without media ID")
		}
		return syResponse(200, "{\"errcode\":1}")
	})
	err := a.SendFile(context.Background(), &im.IncomingMessage{}, "fixture.docx", "docx", strings.NewReader("fixture"))
	if err == nil || calls != 1 {
		t.Fatalf("unexpected failure handling: calls=%d, err=%v", calls, err)
	}
}
