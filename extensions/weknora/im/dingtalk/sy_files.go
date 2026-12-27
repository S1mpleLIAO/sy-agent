package dingtalk

import (
	"bytes"
	"context"
	"encoding/json"
	"fmt"
	"io"
	"mime/multipart"
	"net"
	"net/http"
	"net/url"
	"strings"
	"time"

	"github.com/Tencent/WeKnora/internal/im"
	"github.com/Tencent/WeKnora/internal/im/sywire"
	"github.com/Tencent/WeKnora/internal/logger"
	secutils "github.com/Tencent/WeKnora/internal/utils"
)

// httpTransport honours the deployment HTTP(S) proxy (HTTPS_PROXY / NO_PROXY)
// while keeping SSRF-safe dial validation. The default SSRF-safe transport
// dials the origin directly, which breaks DingTalk API calls on proxy-only
// networks. This transport is scoped to the DingTalk adapter only and does
// not change any global transport.
var httpTransport = &http.Transport{
	Proxy:               http.ProxyFromEnvironment,
	DialContext:         secutils.SSRFSafeDialContext,
	TLSHandshakeTimeout: 10 * time.Second,
	IdleConnTimeout:     90 * time.Second,
	MaxIdleConnsPerHost: 5,
}

// httpClient is a shared HTTP client with a reasonable timeout for DingTalk API calls.
var httpClient = secutils.NewSSRFSafeHTTPClientWithTransport(
	secutils.SSRFSafeHTTPClientConfig{
		Timeout:      15 * time.Second,
		MaxRedirects: 5,
	},
	httpTransport,
)

// downloadHTTPTransport honours the deployment proxy while keeping dial-time
// SSRF validation. It intentionally omits the SSRFValidatingRoundTripper: the
// download URL is validated by validateFileDownloadURL before the request and
// every redirect is re-validated by downloadHTTPClient.CheckRedirect, so the
// final target is still checked even though the proxy dial only sees the proxy
// host.
var downloadHTTPTransport = &http.Transport{
	Proxy:               http.ProxyFromEnvironment,
	DialContext:         secutils.SSRFSafeDialContext,
	TLSHandshakeTimeout: 10 * time.Second,
	IdleConnTimeout:     90 * time.Second,
	MaxIdleConnsPerHost: 5,
}

// downloadHTTPClient is scoped to DingTalk attachment downloads. Redirects are
// validated against the same trusted-host policy as the initial URL and capped
// to keep the download from being steered to unverified targets.
var downloadHTTPClient = &http.Client{
	Timeout:   30 * time.Second,
	Transport: downloadHTTPTransport,
	CheckRedirect: func(req *http.Request, via []*http.Request) error {
		if len(via) >= 3 {
			return fmt.Errorf("too many redirects while downloading dingtalk attachment")
		}
		if err := validateFileDownloadURL(req.URL.String()); err != nil {
			return fmt.Errorf("dingtalk attachment redirect rejected: %w", err)
		}
		return nil
	},
}

// SendFile uploads a generated file to DingTalk media storage and sends it to
// the current conversation as a native file message. Implements im.FileSender.
func (a *Adapter) SendFile(ctx context.Context, msg *im.IncomingMessage, fileName, fileType string, reader io.Reader) error {
	const maxDingTalkFileBytes = sywire.FileLimit
	data, err := io.ReadAll(io.LimitReader(reader, maxDingTalkFileBytes+1))
	if err != nil {
		return fmt.Errorf("read dingtalk file: %w", err)
	}
	if len(data) > maxDingTalkFileBytes {
		return fmt.Errorf("dingtalk file exceeds %d MiB limit", maxDingTalkFileBytes>>20)
	}

	mediaID, err := a.uploadMediaBytes(ctx, "file", fileName, data)
	if err != nil {
		return fmt.Errorf("upload dingtalk media: %w", err)
	}

	msgParam, err := json.Marshal(map[string]string{
		"mediaId":  mediaID,
		"fileName": fileName,
		"fileType": strings.TrimPrefix(fileType, "."),
	})
	if err != nil {
		return fmt.Errorf("marshal dingtalk file msgParam: %w", err)
	}

	body := map[string]interface{}{
		"robotCode": a.clientID,
		"msgKey":    "sampleFile",
		"msgParam":  string(msgParam),
	}
	var path string
	if msg.ChatType == im.ChatTypeGroup {
		path = "/v1.0/robot/groupMessages/send"
		body["openConversationId"] = msg.ChatID
	} else {
		path = "/v1.0/robot/oToMessages/batchSend"
		body["userIds"] = []string{msg.UserID}
	}

	if err := retryTransientNetwork(ctx, "dingtalk file send", func() error {
		_, e := a.dingtalkAPI(ctx, http.MethodPost, path, body)
		return e
	}); err != nil {
		return fmt.Errorf("send dingtalk file: %w", err)
	}
	return nil
}

// uploadMediaBytes uploads a file to DingTalk's media endpoint and returns
// media_id. The media endpoint is the classic oapi.dingtalk.com API (multipart
// "media"), which is distinct from the OpenAPI v1 endpoints used elsewhere.
// The multipart body is rebuilt for every retry attempt.
func (a *Adapter) uploadMediaBytes(ctx context.Context, mediaType, fileName string, data []byte) (string, error) {
	token, err := a.getAccessToken(ctx)
	if err != nil {
		return "", err
	}

	uploadURL := "https://oapi.dingtalk.com/media/upload?access_token=" +
		url.QueryEscape(token) + "&type=" + url.QueryEscape(mediaType)

	var mediaID string
	err = retryTransientNetwork(ctx, "dingtalk media upload", func() error {
		body, contentType, buildErr := buildMediaUploadBody(fileName, data)
		if buildErr != nil {
			return buildErr
		}
		req, reqErr := http.NewRequestWithContext(ctx, http.MethodPost, uploadURL, body)
		if reqErr != nil {
			return fmt.Errorf("create media upload request: %w", reqErr)
		}
		req.Header.Set("Content-Type", contentType)

		resp, doErr := httpClient.Do(req)
		if doErr != nil {
			return fmt.Errorf("upload media: %w", doErr)
		}
		defer resp.Body.Close()
		respBody, readErr := im.ReadIMResponse(resp.Body)
		if readErr != nil {
			return fmt.Errorf("read media upload response: %w", readErr)
		}
		if resp.StatusCode != http.StatusOK {
			return fmt.Errorf("dingtalk media upload returned %d: %s", resp.StatusCode, string(respBody))
		}

		var result struct {
			MediaID string `json:"media_id"`
		}
		if err := json.Unmarshal(respBody, &result); err != nil {
			return fmt.Errorf("decode media upload response: %w", err)
		}
		if result.MediaID == "" {
			return fmt.Errorf("dingtalk media upload returned empty media_id")
		}
		mediaID = result.MediaID
		return nil
	})
	if err != nil {
		return "", err
	}
	return mediaID, nil
}

// buildMediaUploadBody constructs the multipart form for DingTalk media upload.
func buildMediaUploadBody(fileName string, data []byte) (*bytes.Buffer, string, error) {
	var body bytes.Buffer
	writer := multipart.NewWriter(&body)
	part, err := writer.CreateFormFile("media", fileName)
	if err != nil {
		return nil, "", fmt.Errorf("create media form file: %w", err)
	}
	if _, err := part.Write(data); err != nil {
		return nil, "", fmt.Errorf("write media form file: %w", err)
	}
	if err := writer.Close(); err != nil {
		return nil, "", fmt.Errorf("close media form: %w", err)
	}
	return &body, writer.FormDataContentType(), nil
}

// retryTransientNetwork retries a function up to three attempts with a short
// backoff, but only for transport-level failures where no HTTP response was
// received. Business errors (an HTTP status with a JSON body) are returned
// immediately so a retry cannot duplicate a message the server already accepted.
func retryTransientNetwork(ctx context.Context, action string, fn func() error) error {
	var err error
	for attempt := 0; attempt < 3; attempt++ {
		if attempt > 0 {
			delay := 500 * time.Millisecond
			if attempt == 2 {
				delay = time.Second
			}
			select {
			case <-ctx.Done():
				return ctx.Err()
			case <-time.After(delay):
			}
		}
		err = fn()
		if err == nil {
			return nil
		}
		if !isRetryableNetworkError(err) {
			return err
		}
		logger.Warnf(ctx, "[DingTalk] %s transient network failure, attempt=%d/3: %v", action, attempt+1, err)
	}
	return err
}

// isRetryableNetworkError reports transport-level errors that are safe to retry
// because no server response was observed.
func isRetryableNetworkError(err error) bool {
	if err == nil {
		return false
	}
	msg := strings.ToLower(err.Error())
	return strings.Contains(msg, "connection reset by peer") ||
		strings.Contains(msg, "unexpected eof") ||
		strings.Contains(msg, "eof") ||
		strings.Contains(msg, "timeout") ||
		strings.Contains(msg, "temporarily unavailable") ||
		strings.Contains(msg, "broken pipe")
}

// trustedDingTalkDownloadHostSuffix lists DingTalk's own CDN/download host
// suffix. DingTalk OSS links are matched more strictly by
// isTrustedOSSRegionalHost rather than by a broad *.aliyuncs.com rule.
var trustedDingTalkDownloadHostSuffix = ".dingtalk.com"

// validateFileDownloadURL is overridable in tests (httptest uses loopback URLs).
var validateFileDownloadURL = defaultValidateFileDownloadURL

func defaultValidateFileDownloadURL(rawURL string) error {
	if isAllowedDingTalkDownloadHost(rawURL) {
		return nil
	}
	return secutils.ValidateURLForSSRF(rawURL)
}

func isAllowedDingTalkDownloadHost(rawURL string) bool {
	u, err := url.Parse(rawURL)
	if err != nil || u.User != nil || u.Port() != "" {
		return false
	}
	if u.Scheme != "http" && u.Scheme != "https" {
		return false
	}
	hostname := strings.ToLower(u.Hostname())
	if hostname == "" || net.ParseIP(hostname) != nil {
		return false
	}
	if isTrustedOSSRegionalHost(hostname) {
		return true
	}
	return strings.HasSuffix(hostname, trustedDingTalkDownloadHostSuffix)
}

// isTrustedOSSRegionalHost reports whether hostname is a public OSS regional
// endpoint of the shape <bucket>.oss-<region>.aliyuncs.com, which is the URL
// shape DingTalk returns from robot/messageFiles/download.
func isTrustedOSSRegionalHost(hostname string) bool {
	labels := strings.Split(strings.ToLower(hostname), ".")
	if len(labels) != 4 || labels[0] == "" || labels[2] != "aliyuncs" || labels[3] != "com" {
		return false
	}
	return strings.HasPrefix(labels[1], "oss-")
}

// secureDownloadURL upgrades trusted OSS download URLs to HTTPS so attachment
// bytes are never fetched in plaintext. OSS URL signing (signature v1) does not
// sign the scheme or host, so the query string, including Expires and
// Signature, is preserved verbatim.
func secureDownloadURL(rawURL string) (string, error) {
	u, err := url.Parse(rawURL)
	if err != nil {
		return "", fmt.Errorf("parse download url: %w", err)
	}
	if u.Scheme != "http" && u.Scheme != "https" {
		return "", fmt.Errorf("unsupported download url scheme %q", u.Scheme)
	}
	if u.Hostname() == "" || u.User != nil {
		return "", fmt.Errorf("invalid download url host")
	}
	if u.Scheme == "http" && isTrustedOSSRegionalHost(u.Hostname()) {
		u.Scheme = "https"
	}
	return u.String(), nil
}
