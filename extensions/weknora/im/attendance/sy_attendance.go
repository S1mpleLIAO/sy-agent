package im

import (
	"context"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"os"
	"path/filepath"
	"regexp"
	"strings"
	"time"

	"github.com/Tencent/WeKnora/internal/logger"
	"github.com/Tencent/WeKnora/internal/types"
)

const (
	attendanceCollectWindow = 5 * time.Second
	attendanceRoot          = "/attendance"
	attendanceReportName    = "考勤审核结果（待复核）.xlsx"
)

type attendanceBatchPhase int

const (
	attendanceCollecting attendanceBatchPhase = iota
	attendanceAwaitingConfirm
	attendanceConfirmed
	attendanceDiscarded
)

type attendanceBatch struct {
	sessionID string
	userID    string
	channelID string
	dir       string
	xlsx      []string
	photos    []string
	timer     *time.Timer
	phase     attendanceBatchPhase
	msg       *IncomingMessage
}

var attendanceReportPattern = regexp.MustCompile(`/sy-audit/[A-Za-z0-9_-]{8,100}/([a-f0-9]{32})`)
var attendanceReportLinkPattern = regexp.MustCompile(`\[[^\]]*\]\([^)]*sy-audit[^)]*\)`)

func (s *Service) isAttendanceChannel(channel *IMChannel) bool {
	expected := os.Getenv("SY_ATTENDANCE_AGENT")
	return channel != nil && expected != "" && channel.AgentID == expected
}

func (s *Service) isAttendanceAgent(agent *types.CustomAgent) bool {
	if agent == nil {
		return false
	}
	if expected := os.Getenv("SY_ATTENDANCE_AGENT"); expected != "" && agent.ID == expected {
		return true
	}
	for _, name := range agent.Config.SelectedSkills {
		if name == "sy-paper" || name == "sy-dingtalk" || name == "sy-audit" {
			return true
		}
	}
	return false
}

func isAttendanceConfirm(text string) bool {
	switch strings.TrimSpace(text) {
	case "是", "确认", "好的", "可以", "开始", "开始审核", "开始核对":
		return true
	}
	return false
}

func isAttendanceReject(text string) bool {
	switch strings.TrimSpace(text) {
	case "否", "不是", "重新上传", "重传", "重新提交":
		return true
	}
	return false
}

func isAttendanceStartInstruction(text string) bool {
	switch strings.TrimSpace(text) {
	case "帮我分析", "开始核对", "核对考勤", "继续核对", "导出为 Excel", "导出Excel":
		return true
	}
	return false
}

func (s *Service) attendanceBatch(sessionID string) *attendanceBatch {
	s.attendanceMu.Lock()
	defer s.attendanceMu.Unlock()
	return s.attendanceBatches[sessionID]
}

func (s *Service) discardAttendanceBatchLocked(sessionID string) {
	if b := s.attendanceBatches[sessionID]; b != nil && b.timer != nil {
		b.timer.Stop()
	}
	delete(s.attendanceBatches, sessionID)
}

func (s *Service) handleAttendanceMaterial(
	ctx context.Context,
	msg *IncomingMessage,
	adapter Adapter,
	channel *IMChannel,
	session *types.Session,
) error {
	downloader, ok := adapter.(FileDownloader)
	if !ok {
		return fmt.Errorf("platform %s does not support attendance attachment download", msg.Platform)
	}
	attachmentCtx, cancel := context.WithTimeout(ctx, imAttachmentReadTimeout)
	defer cancel()
	reader, fileName, err := downloader.DownloadFile(attachmentCtx, msg)
	if err != nil {
		_ = adapter.SendReply(ctx, msg, &ReplyMessage{Content: "附件下载失败，请重新上传。", IsFinal: true})
		return nil
	}
	defer reader.Close()
	data, err := io.ReadAll(io.LimitReader(reader, (15<<20)+1))
	if err != nil || len(data) == 0 || len(data) > 15<<20 {
		_ = adapter.SendReply(ctx, msg, &ReplyMessage{Content: "附件读取失败或超过15MB，请重新上传。", IsFinal: true})
		return nil
	}

	kind := ""
	switch http.DetectContentType(data) {
	case "image/jpeg", "image/png":
		kind = "photo"
	case "application/zip":
		kind = "xlsx"
	default:
		_ = adapter.SendReply(ctx, msg, &ReplyMessage{Content: "仅支持清晰的 JPEG、PNG 照片或原版 XLSX，请重新上传。", IsFinal: true})
		return nil
	}

	owner := session.UserID
	if owner == "" {
		owner = "im:" + msg.UserID
	}
	root := filepath.Join(attendanceRoot, session.ID)
	if err := os.MkdirAll(root, 0o700); err != nil {
		_ = adapter.SendReply(ctx, msg, &ReplyMessage{Content: "无法建立考勤工作区，请稍后重试。", IsFinal: true})
		return nil
	}
	if err := os.WriteFile(filepath.Join(root, "owner"), []byte(owner), 0o600); err != nil {
		_ = adapter.SendReply(ctx, msg, &ReplyMessage{Content: "无法记录材料归属，请稍后重试。", IsFinal: true})
		return nil
	}

	s.attendanceMu.Lock()
	defer s.attendanceMu.Unlock()
	b := s.attendanceBatches[session.ID]
	if b == nil || b.phase != attendanceCollecting {
		if b != nil && b.timer != nil {
			b.timer.Stop()
		}
		b = &attendanceBatch{
			sessionID: session.ID,
			userID:    owner,
			channelID: channel.ID,
			dir:       filepath.Join(root, fmt.Sprintf("batch-%d", time.Now().UnixNano())),
			msg:       msg,
			phase:     attendanceCollecting,
		}
		s.attendanceBatches[session.ID] = b
	}
	if err := os.MkdirAll(b.dir, 0o700); err != nil {
		s.discardAttendanceBatchLocked(session.ID)
		_ = adapter.SendReply(ctx, msg, &ReplyMessage{Content: "无法保存本批材料，请稍后重试。", IsFinal: true})
		return nil
	}
	index := len(b.xlsx) + len(b.photos) + 1
	name := fmt.Sprintf("%02d.%s", index, kind)
	if kind == "xlsx" && fileName == "" {
		fileName = "钉钉考勤报表.xlsx"
	}
	if err := os.WriteFile(filepath.Join(b.dir, name), data, 0o600); err != nil {
		s.discardAttendanceBatchLocked(session.ID)
		_ = adapter.SendReply(ctx, msg, &ReplyMessage{Content: "材料保存失败，请重新上传。", IsFinal: true})
		return nil
	}
	if kind == "xlsx" {
		b.xlsx = append(b.xlsx, fileName)
	} else {
		b.photos = append(b.photos, fileName)
	}
	if b.timer != nil {
		b.timer.Stop()
	}
	sid := session.ID
	b.timer = time.AfterFunc(attendanceCollectWindow, func() {
		s.finishAttendanceCollection(sid)
	})
	return nil
}

func (s *Service) finishAttendanceCollection(sessionID string) {
	s.attendanceMu.Lock()
	b := s.attendanceBatches[sessionID]
	if b == nil || b.phase != attendanceCollecting {
		s.attendanceMu.Unlock()
		return
	}
	adapter, channel, ok := s.GetChannelAdapter(b.channelID)
	if !ok || b.msg == nil {
		s.discardAttendanceBatchLocked(sessionID)
		s.attendanceMu.Unlock()
		return
	}
	if len(b.xlsx) == 0 || len(b.photos) == 0 {
		missing := "纸质出勤表照片"
		if len(b.xlsx) == 0 {
			missing = "钉钉考勤报表"
		}
		content := fmt.Sprintf(
			"【考勤审核材料不完整】\n\n本次共收到：\n钉钉考勤报表：%d份\n纸质出勤表照片：%d张\n\n缺少%s。\n\n请重新一次性上传本次审核所需的全部材料，至少包含1份Excel和1张图片。",
			len(b.xlsx), len(b.photos), missing,
		)
		s.discardAttendanceBatchLocked(sessionID)
		s.attendanceMu.Unlock()
		_ = adapter.SendReply(context.WithoutCancel(context.Background()), b.msg, &ReplyMessage{Content: content, IsFinal: true})
		return
	}

	names := make([]string, 0, len(b.xlsx))
	names = append(names, b.xlsx...)
	xlsxList := strings.Join(names, "、")
	content := fmt.Sprintf(
		"【考勤审核材料确认】\n\n您已上传以下材料：\n\n钉钉考勤报表：\n%s\n\n纸质出勤表照片：%d张\n\n请确认是否已上传全部审核材料。\n\n如已全部上传，请回复“是”，我将开始考勤审核。\n\n如仍有材料遗漏，请重新一次性上传本次审核所需的全部材料。",
		xlsxList, len(b.photos),
	)
	b.phase = attendanceAwaitingConfirm
	s.attendanceMu.Unlock()
	_ = adapter.SendReply(context.WithoutCancel(context.Background()), b.msg, &ReplyMessage{Content: content, IsFinal: true})
	_ = channel
}

func (s *Service) handleAttendanceText(
	ctx context.Context,
	msg *IncomingMessage,
	adapter Adapter,
	session *types.Session,
) (bool, error) {
	trimmed := strings.TrimSpace(msg.Content)
	s.attendanceMu.Lock()
	defer s.attendanceMu.Unlock()
	b := s.attendanceBatches[session.ID]
	if b == nil || b.phase == attendanceCollecting || b.phase == attendanceDiscarded {
		if isAttendanceStartInstruction(trimmed) {
			_ = adapter.SendReply(ctx, msg, &ReplyMessage{Content: "请先上传本批钉钉考勤Excel和纸质出勤表照片。", IsFinal: true})
			return true, nil
		}
		_ = adapter.SendReply(ctx, msg, &ReplyMessage{Content: "当前没有待确认的考勤材料，请先上传材料。", IsFinal: true})
		return true, nil
	}
	if b.phase == attendanceAwaitingConfirm {
		if isAttendanceConfirm(trimmed) || isAttendanceStartInstruction(trimmed) {
			b.phase = attendanceConfirmed
			msg.Content = "核对考勤"
			_ = adapter.SendReply(ctx, msg, &ReplyMessage{Content: "正在进行考勤审核，请稍候。", IsFinal: true})
			return false, nil
		}
		if isAttendanceReject(trimmed) {
			s.discardAttendanceBatchLocked(session.ID)
			_ = adapter.SendReply(ctx, msg, &ReplyMessage{Content: "已作废当前批次。请重新一次性上传本次审核所需的全部材料。", IsFinal: true})
			return true, nil
		}
		_ = adapter.SendReply(ctx, msg, &ReplyMessage{Content: "请回复“是”开始审核，或回复“重新上传”重新提交材料。", IsFinal: true})
		return true, nil
	}
	// Confirmed/completed batch: ordinary follow-ups go through QA.
	if isAttendanceConfirm(trimmed) {
		_ = adapter.SendReply(ctx, msg, &ReplyMessage{Content: "本批审核已在进行或已完成，请直接追问具体问题。", IsFinal: true})
		return true, nil
	}
	return false, nil
}

func (s *Service) collectAndSendAttendanceReport(
	ctx context.Context,
	assistantMsg *types.Message,
	msg *IncomingMessage,
	adapter Adapter,
	session *types.Session,
) (delivered, found bool) {
	if assistantMsg == nil {
		return false, false
	}
	rid, ok := s.extractAttendanceReportRid(assistantMsg)
	if !ok {
		return false, false
	}
	found = true
	key := session.ID + "|" + rid
	s.attendanceMu.Lock()
	if s.attendanceSentReports[key] {
		s.attendanceMu.Unlock()
		return false, true
	}
	s.attendanceSentReports[key] = true
	s.attendanceMu.Unlock()

	path := filepath.Join(attendanceRoot, session.ID, rid+".xlsx")
	data, err := os.ReadFile(path)
	if err != nil {
		logger.Warnf(ctx, "[IM] read attendance report failed: %v", err)
		return false, true
	}
	sender, ok := adapter.(FileSender)
	if !ok {
		return false, true
	}
	if err := sender.SendFile(ctx, msg, attendanceReportName, "xlsx", strings.NewReader(string(data))); err != nil {
		logger.Warnf(ctx, "[IM] send attendance report failed: %v", err)
		return false, true
	}
	return true, true
}

func (s *Service) extractAttendanceReportRid(assistantMsg *types.Message) (string, bool) {
	if assistantMsg == nil {
		return "", false
	}
	raw, err := json.Marshal(assistantMsg.AgentSteps)
	if err != nil {
		return "", false
	}
	m := attendanceReportPattern.FindSubmatch(raw)
	if len(m) != 2 {
		return "", false
	}
	return string(m[1]), true
}

func normalizeAttendanceStatus(content string, delivered, found bool) string {
	content = attendanceReportLinkPattern.ReplaceAllString(content, "")
	content = strings.TrimSpace(content)
	switch {
	case delivered:
		return content + "\n\n（" + attendanceReportName + " 已发送，请在聊天中下载。）"
	case found:
		return content + "\n\n（考勤审核结果已生成，但发送失败，请稍后重试。）"
	default:
		return content
	}
}

// flattenMarkdownTables rewrites Markdown tables into a compact numbered list
// so platforms that do not render tables (for example DingTalk markdown) stay
// readable without losing headers, data or row order.
func flattenMarkdownTables(content string) string {
	lines := strings.Split(content, "\n")
	out := make([]string, 0, len(lines))
	for i := 0; i < len(lines); {
		if !strings.Contains(lines[i], "|") {
			out = append(out, lines[i])
			i++
			continue
		}
		block := []string{lines[i]}
		j := i + 1
		for j < len(lines) && strings.Contains(lines[j], "|") {
			block = append(block, lines[j])
			j++
		}
		if len(block) < 2 {
			out = append(out, block...)
			i = j
			continue
		}
		headers := splitTableRow(block[0])
		sep := splitTableRow(block[1])
		if len(headers) == 0 || !isTableSeparator(sep, len(headers)) {
			out = append(out, block...)
			i = j
			continue
		}
		rows := block[2:]
		number := 0
		for _, row := range rows {
			cells := splitTableRow(row)
			if len(cells) == 0 {
				continue
			}
			number++
			parts := make([]string, 0, len(headers))
			for k, h := range headers {
				v := ""
				if k < len(cells) {
					v = cells[k]
				}
				if strings.TrimSpace(h) == "" && strings.TrimSpace(v) == "" {
					continue
				}
				if strings.TrimSpace(h) == "" {
					parts = append(parts, v)
				} else if strings.TrimSpace(v) == "" {
					parts = append(parts, h)
				} else {
					parts = append(parts, h+": "+v)
				}
			}
			out = append(out, fmt.Sprintf("%d. %s", number, strings.Join(parts, " ｜ ")))
		}
		i = j
	}
	return strings.Join(out, "\n")
}

func splitTableRow(line string) []string {
	s := strings.TrimSpace(line)
	s = strings.TrimPrefix(s, "|")
	s = strings.TrimSuffix(s, "|")
	parts := strings.Split(s, "|")
	cells := make([]string, 0, len(parts))
	for _, p := range parts {
		cells = append(cells, strings.TrimSpace(p))
	}
	return cells
}

func isTableSeparator(cells []string, want int) bool {
	if len(cells) < want {
		return false
	}
	seen := 0
	for _, c := range cells[:want] {
		trimmed := strings.TrimSpace(c)
		if trimmed == "" || strings.Trim(trimmed, "-:") == "" {
			seen++
		}
	}
	return seen == want
}
