package im

import (
	"context"
	"encoding/json"
	"errors"
	"io"
	"regexp"
	"strings"
	"time"

	"github.com/Tencent/WeKnora/internal/logger"
	"github.com/Tencent/WeKnora/internal/types"
	"github.com/google/uuid"
)

// FileSender is an optional interface that adapters can implement to deliver
// generated files back to the IM conversation (for example DingTalk native
// file messages). fileType carries the file extension without the leading dot
// (e.g. "docx", "xlsx").
type FileSender interface {
	SendFile(ctx context.Context, msg *IncomingMessage, fileName, fileType string, reader io.Reader) error
}

// handleBareFileMessage registers a caption-less file upload as a durable
// session attachment and acknowledges receipt without starting an analysis.
func (s *Service) handleBareFileMessage(
	ctx context.Context,
	msg *IncomingMessage,
	adapter Adapter,
	channel *IMChannel,
	session *types.Session,
	tenantID uint64,
) error {
	attachments, _, downloaded, err := s.prepareIMAttachments(ctx, msg, adapter, session.ID, tenantID)
	if err != nil {
		logger.Warnf(ctx, "[IM] bare file attachment preparation failed: %v", err)
		_ = adapter.SendReply(ctx, msg, &ReplyMessage{
			Content: "❌ 无法读取此附件，请重试或改用文字描述。",
			IsFinal: true,
		})
		return nil
	}

	content := fileMessageQAContent(msg)
	requestID := uuid.New().String()
	if _, err := s.messageService.CreateMessage(ctx,
		createIMUserMessagePayload(session.ID, content, requestID, attachments)); err != nil {
		logger.Warnf(ctx, "[IM] persist bare file message failed: %v", err)
	}
	if channel.KnowledgeBaseID != "" && downloaded != nil {
		go s.processDownloadedFileToKnowledgeBase(context.WithoutCancel(ctx), channel, downloaded)
	}

	_ = adapter.SendReply(ctx, msg, &ReplyMessage{
		Content: "已收到文件，请发送“开始分析”或告诉我具体的处理需求。",
		IsFinal: true,
	})
	return nil
}

// startNewRound soft-deletes the current channel-session mapping and resolves a
// fresh WeKnora session for the newly uploaded file. The old session and its
// artifacts stay in the database but are no longer the active business round.
func (s *Service) startNewRound(
	ctx context.Context,
	old *ChannelSession,
	msg *IncomingMessage,
	tenantID uint64,
	agentID, channelID, sessionMode string,
) (*types.Session, error) {
	if old != nil {
		if err := s.db.Model(&ChannelSession{}).
			Where("id = ?", old.ID).
			Update("deleted_at", time.Now()).Error; err != nil {
			logger.Warnf(ctx, "[IM] Failed to soft-delete previous channel session: %v", err)
		}
	}
	newCS, err := s.resolveSession(ctx, msg, tenantID, agentID, channelID, sessionMode)
	if err != nil {
		return nil, err
	}
	session, err := s.sessionService.GetSession(ctx, newCS.SessionID)
	if err != nil {
		return nil, err
	}
	return session, nil
}

// maybeSendWorkingHint sends a short status message before a file-analysis task
// starts, but only when the current message or the session already carries an
// attachment. Pure text greetings therefore stay clean.
func (s *Service) maybeSendWorkingHint(
	ctx context.Context,
	msg *IncomingMessage,
	adapter Adapter,
	sessionID string,
	attachments types.MessageAttachments,
) {
	if len(attachments) == 0 && !isFullAnalysisInstruction(msg.Content) {
		return
	}
	_ = adapter.SendReply(ctx, msg, &ReplyMessage{
		Content: "正在分析文件，请稍候。",
		IsFinal: true,
	})
}

// sessionHasAttachments reports whether any live user message in the session
// references a durable attachment.
func (s *Service) sessionHasAttachments(ctx context.Context, sessionID string) bool {
	if sessionID == "" || s.db == nil {
		return false
	}
	var count int64
	if err := s.db.Model(&types.Message{}).
		Where("session_id = ? AND role = ? AND deleted_at IS NULL", sessionID, "user").
		Where("jsonb_array_length(COALESCE(attachments, '[]'::jsonb)) > 0").
		Count(&count).Error; err != nil {
		logger.Warnf(ctx, "[IM] check session attachments failed: %v", err)
		return false
	}
	return count > 0
}

var sandboxArtifactRefPattern = regexp.MustCompile(`!?\[[^\]]*\]\(sandbox:[^)]+\)`)
var imDeliveryClaimPattern = regexp.MustCompile(
	`[（(][^）)]*(?:原文节选文件|本条产物|文件已发送|文件暂无法发送|请在聊天中下载)[^）)]*[）)]`,
)

// isFullAnalysisInstruction reports whether a query is an explicit request to
// run a complete review and export, as opposed to an ordinary follow-up.
func isFullAnalysisInstruction(query string) bool {
	q := strings.TrimSpace(query)
	for _, p := range []string{"开始分析", "开始审读", "重新分析", "重新审读", "完整分析", "全文分析", "全文审读"} {
		if q == p {
			return true
		}
	}
	return false
}

// agentStepsContain reports whether the persisted agent steps mention substr.
func agentStepsContain(steps types.AgentSteps, substr string) bool {
	raw, err := json.Marshal(steps)
	if err != nil {
		return false
	}
	return strings.Contains(string(raw), substr)
}

// imFileDeliveryStatus returns the authoritative file-delivery status for a
// full-analysis turn, based on what the backend actually did.
func imFileDeliveryStatus(assistantMsg *types.Message, filesDelivered bool) string {
	if filesDelivered {
		return "原文节选文件已发送，请在聊天中下载。"
	}
	if assistantMsg != nil && len(assistantMsg.Artifacts) > 0 {
		return "原文节选文件已生成，但发送失败，请稍后重试。"
	}
	if assistantMsg != nil && agentStepsContain(assistantMsg.AgentSteps, "导出完成") {
		return "原文节选文件已生成，但发送失败，请稍后重试。"
	}
	return "原文节选文件导出失败，请稍后重试。"
}

// normalizeIMFileStatus removes sandbox: references and any model-generated
// delivery claims, then appends the authoritative status for analysis turns.
func normalizeIMFileStatus(content string, fullAnalysis bool, status string) string {
	content = sandboxArtifactRefPattern.ReplaceAllString(content, "")
	content = imDeliveryClaimPattern.ReplaceAllString(content, "")
	content = strings.TrimSpace(content)
	if fullAnalysis && status != "" {
		if content != "" {
			content += "\n\n"
		}
		content += "（" + status + "）"
	}
	return content
}

// collectAndSendIMArtifacts drains the sandbox output directory after an agent
// turn, binds the collected files to the assistant message, and delivers them
// through the platform's FileSender. It returns true when at least one file was
// actually delivered to the IM conversation.
func (s *Service) collectAndSendIMArtifacts(
	ctx context.Context,
	assistantMsg *types.Message,
	msg *IncomingMessage,
	adapter Adapter,
	session *types.Session,
) bool {
	if s.artifactCollector == nil {
		return false
	}
	outCtx := imOutboundContext(ctx)
	collectDir, skip := s.artifactCollector.CollectTarget(outCtx, session.ID)
	if skip {
		return false
	}
	artifacts, err := s.artifactCollector.CollectWithNotify(
		outCtx, session.ID, assistantMsg.ID, session.TenantID, collectDir, nil,
	)
	if err != nil {
		logger.Warnf(outCtx, "[IM] artifact collection failed: %v", err)
		return false
	}
	if len(artifacts) == 0 {
		return false
	}

	assistantMsg.Artifacts = artifacts
	s.artifactCollector.BindArtifactsToMessage(outCtx, assistantMsg.ID, artifacts)

	sender, ok := adapter.(FileSender)
	if !ok {
		logger.Warnf(outCtx, "[IM] platform %s does not support file delivery; %d artifact(s) kept server-side",
			msg.Platform, len(artifacts))
		return false
	}
	delivered := 0
	for _, artifact := range artifacts {
		if err := s.sendArtifactFile(outCtx, sender, msg, artifact); err != nil {
			logger.Warnf(outCtx, "[IM] deliver artifact %q failed: %v", artifact.FileName, err)
			continue
		}
		delivered++
	}
	return delivered > 0
}

// sendArtifactFile reads a collected artifact from durable storage and hands it
// to the platform FileSender.
func (s *Service) sendArtifactFile(
	ctx context.Context,
	sender FileSender,
	msg *IncomingMessage,
	artifact types.MessageArtifact,
) error {
	if s.defaultFileSvc == nil || strings.TrimSpace(artifact.URL) == "" {
		return errors.New("artifact storage unavailable")
	}
	reader, err := s.defaultFileSvc.GetFile(ctx, artifact.URL)
	if err != nil {
		return err
	}
	defer reader.Close()
	return sender.SendFile(ctx, msg, artifact.FileName, strings.TrimPrefix(artifact.FileType, "."), reader)
}
