package im

import (
	"context"
	"io"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"github.com/Tencent/WeKnora/internal/types"
	"github.com/Tencent/WeKnora/internal/types/interfaces"
)

// Exercise the IM boundary with synthetic content. No live credentials, API
// calls, application database, model, or customer documents are required.
type syIMAdapter struct {
	Adapter
	input, output, fileName, fileType string
	replies                           []string
	sends                             int
}

func (a *syIMAdapter) DownloadFile(_ context.Context, m *IncomingMessage) (io.ReadCloser, string, error) {
	return io.NopCloser(strings.NewReader(a.input)), m.FileName, nil
}

func (a *syIMAdapter) SendReply(_ context.Context, _ *IncomingMessage, r *ReplyMessage) error {
	a.replies = append(a.replies, r.Content)
	return nil
}

func (a *syIMAdapter) SendFile(_ context.Context, _ *IncomingMessage, name, kind string, r io.Reader) error {
	data, err := io.ReadAll(r)
	a.output, a.fileName, a.fileType = string(data), name, kind
	a.sends++
	return err
}

type syIMStore struct {
	interfaces.TemporaryDocumentService
	interfaces.MessageService
	interfaces.FileService
	saved           *types.Message
	session, upload string
	tenant          uint64
}

func (s *syIMStore) Create(_ context.Context, tenant uint64, session, name, _ string, size int64, r io.Reader, _ types.TemporaryDocumentCreateOptions) (*types.TemporaryDocument, error) {
	data, err := io.ReadAll(r)
	if err != nil {
		return nil, err
	}
	if size != int64(len(data)) {
		return nil, io.ErrUnexpectedEOF
	}
	s.session, s.upload, s.tenant = session, string(data), tenant
	return &types.TemporaryDocument{ID: "fixture", ResourceRef: "attachment://fixture", FileName: name}, nil
}

func (s *syIMStore) CreateMessage(_ context.Context, m *types.Message) (*types.Message, error) {
	s.saved = m
	return m, nil
}

func (s *syIMStore) GetFile(_ context.Context, key string) (io.ReadCloser, error) {
	if key != "fixture://excerpt" {
		return nil, os.ErrNotExist
	}
	return io.NopCloser(strings.NewReader("PK\x03\x04excerpt")), nil
}

func TestSYTenderAttachmentAndReturn(t *testing.T) {
	ctx := context.Background()
	a := &syIMAdapter{input: "PK\x03\x04input"}
	store := &syIMStore{}
	s := &Service{temporaryDocumentService: store, messageService: store, defaultFileSvc: store}
	session := &types.Session{ID: "round-2"}
	msg := &IncomingMessage{Platform: PlatformDingtalk, MessageType: MessageTypeFile, FileName: "招标样例.docx"}
	if err := s.handleBareFileMessage(ctx, msg, a, &IMChannel{}, session, 41); err != nil {
		t.Fatal(err)
	}
	if store.tenant != 41 || store.session != session.ID || store.upload != a.input {
		t.Fatal("original attachment was not persisted in this session")
	}
	m := store.saved
	if m == nil || m.SessionID != session.ID || m.Role != "user" || len(m.Attachments) != 1 {
		t.Fatalf("unexpected stored message: %+v", m)
	}
	if att := m.Attachments[0]; att.URL != "attachment://fixture" || att.FileName != msg.FileName || att.FileType != ".docx" {
		t.Fatalf("stored attachment: %+v", att)
	}
	if len(a.replies) != 1 || !strings.Contains(a.replies[0], "已收到文件") || a.sends != 0 {
		t.Fatalf("a bare upload should only be acknowledged: %v", a.replies)
	}
	req := &IncomingMessage{Platform: PlatformDingtalk, MessageType: MessageTypeText, Content: "开始审读"}
	s.maybeSendWorkingHint(ctx, req, a, session.ID, nil)
	if len(a.replies) != 2 || !strings.Contains(a.replies[1], "正在分析") {
		t.Fatalf("missing progress: %v", a.replies)
	}
	out := types.MessageArtifact{URL: "fixture://excerpt", FileName: "原文节选.docx", FileType: ".docx"}
	if err := s.sendArtifactFile(ctx, a, req, out); err != nil {
		t.Fatal(err)
	}
	if a.sends != 1 || a.output != "PK\x03\x04excerpt" || a.fileName != out.FileName || a.fileType != "docx" {
		t.Fatal("excerpt or media type changed in transit")
	}
	out.URL = "fixture://missing"
	if err := s.sendArtifactFile(ctx, a, req, out); err == nil || a.sends != 1 {
		t.Fatal("missing file should never be sent")
	}
	reply := &types.Message{Artifacts: types.MessageArtifacts{out}}
	for _, ok := range []bool{true, false} {
		text := normalizeIMFileStatus("节选[下载](sandbox:/output/file.docx)（文件已发送）", true, imFileDeliveryStatus(reply, ok))
		if strings.Contains(text, "sandbox:") || strings.Contains(text, "已发送") != ok || strings.Contains(text, "发送失败") == ok {
			t.Fatalf("inaccurate delivery status: %q", text)
		}
	}
}

func TestSYHistoryLookupStaysTextOnly(t *testing.T) {
	t.Setenv("SY_ATTENDANCE_AGENT", "fixture-attendance")
	s, a := &Service{}, &syIMAdapter{}
	q := &IncomingMessage{Platform: PlatformDingtalk, MessageType: MessageTypeText, Content: "对比历史项目售后章节"}
	if s.isAttendanceChannel(&IMChannel{AgentID: "fixture-history"}) || isFullAnalysisInstruction(q.Content) {
		t.Fatal("lookup misclassified as attendance or tender export")
	}
	s.maybeSendWorkingHint(context.Background(), q, a, "lookup", nil)
	if len(a.replies) != 0 {
		t.Fatalf("unexpected file hint: %v", a.replies)
	}
	answer := normalizeIMFileStatus("候选章节\n[引用](sandbox:/fixture)", false, imFileDeliveryStatus(nil, false))
	if answer != "候选章节" {
		t.Fatalf("lookup leaked a file status or sandbox URL: %q", answer)
	}
}

func syAttendanceTestService(a *syIMAdapter) *Service {
	return &Service{
		channels:              map[string]*channelState{"audit": {Adapter: a, Channel: &IMChannel{ID: "audit"}}},
		attendanceBatches:     make(map[string]*attendanceBatch),
		attendanceSentReports: make(map[string]bool),
	}
}

func TestSYAttendanceConfirmation(t *testing.T) {
	a := &syIMAdapter{}
	s := syAttendanceTestService(a)
	session := &types.Session{ID: "batch-1"}
	b := &attendanceBatch{channelID: "audit", msg: &IncomingMessage{}, xlsx: []string{"月报.xlsx"}}
	s.attendanceBatches[session.ID] = b
	s.finishAttendanceCollection(session.ID)
	if s.attendanceBatch(session.ID) != nil || len(a.replies) != 1 || !strings.Contains(a.replies[0], "缺少纸质") {
		t.Fatalf("incomplete batch retained: %v", a.replies)
	}
	b.photos = []string{"纸表.png"}
	s.attendanceBatches[session.ID] = b
	s.finishAttendanceCollection(session.ID)
	if b.phase != attendanceAwaitingConfirm || !strings.Contains(a.replies[len(a.replies)-1], "请确认") {
		t.Fatal("complete batch did not wait for confirmation")
	}
	turn := func(id, body string, handled bool) {
		t.Helper()
		msg := &IncomingMessage{Content: body}
		got, err := s.handleAttendanceText(context.Background(), msg, a, &types.Session{ID: id})
		if got != handled || err != nil {
			t.Fatalf("%s: handled=%t, err=%v", body, got, err)
		}
	}
	turn("other", "是", true)
	turn(session.ID, "都有些什么？", true)
	if b.phase != attendanceAwaitingConfirm {
		t.Fatal("cross-session or ambiguous message started audit")
	}
	turn(session.ID, "重新上传", true)
	if s.attendanceBatch(session.ID) != nil {
		t.Fatal("rejected batch remains active")
	}
	s.attendanceBatches[session.ID] = b
	turn(session.ID, "是", false)
	if b.phase != attendanceConfirmed {
		t.Fatal("explicit confirmation did not release batch")
	}
	turn(session.ID, "是", true)
	turn(session.ID, "查看核对结果", false)
}

// Run only in an isolated test container with an empty tmpfs at /attendance.
func TestSYAttendanceTmpfsRoundTrip(t *testing.T) {
	if os.Getenv("SY_IM_TEST_ATTENDANCE_TMPFS") != "1" {
		t.Skip("requires isolated /attendance tmpfs")
	}
	dir, err := os.MkdirTemp(attendanceRoot, "sy-test-")
	if err != nil {
		t.Fatal(err)
	}
	defer os.RemoveAll(dir)
	ctx := context.Background()
	a := &syIMAdapter{}
	s := syAttendanceTestService(a)
	session := &types.Session{ID: filepath.Base(dir), UserID: "fixture-owner"}
	ch := &IMChannel{ID: "audit"}
	msg := &IncomingMessage{Platform: PlatformDingtalk, UserID: "fixture-user"}
	// Only the content signatures are consumed by the IM material collector.
	for _, file := range []struct {
		name, data string
		kind       MessageType
	}{
		{"月报.xlsx", "PK\x03\x04fixture", MessageTypeFile},
		{"纸表.png", "\x89PNG\r\n\x1a\nfixture", MessageTypeImage},
	} {
		a.input = file.data
		incoming := *msg
		incoming.FileName, incoming.MessageType = file.name, file.kind
		if err := s.handleAttendanceMaterial(ctx, &incoming, a, ch, session); err != nil {
			t.Fatal(err)
		}
	}
	b := s.attendanceBatch(session.ID)
	if b == nil || b.timer == nil || !b.timer.Stop() {
		t.Fatalf("no live batch: %v", a.replies)
	}
	s.finishAttendanceCollection(session.ID)
	if b.phase != attendanceAwaitingConfirm || len(b.xlsx) != 1 || len(b.photos) != 1 {
		t.Fatal("materials not grouped in one batch")
	}
	msg.Content = "确认"
	if handled, err := s.handleAttendanceText(ctx, msg, a, session); err != nil || handled || msg.Content != "核对考勤" {
		t.Fatalf("not routed to audit: %v", err)
	}
	rid := strings.Repeat("a", 32)
	if err := os.WriteFile(filepath.Join(dir, rid+".xlsx"), []byte("PK\x03\x04report"), 0600); err != nil {
		t.Fatal(err)
	}
	reply := &types.Message{AgentSteps: types.AgentSteps{{Progress: "/sy-audit/fixture-session/" + rid}}}
	sent, found := s.collectAndSendAttendanceReport(ctx, reply, msg, a, session)
	if !sent || !found || a.sends != 1 || a.output != "PK\x03\x04report" || a.fileType != "xlsx" || a.fileName != attendanceReportName {
		t.Fatal("attendance file not returned intact")
	}
	s.collectAndSendAttendanceReport(ctx, reply, msg, a, session)
	if a.sends != 1 {
		t.Fatal("duplicate report delivery")
	}
}
