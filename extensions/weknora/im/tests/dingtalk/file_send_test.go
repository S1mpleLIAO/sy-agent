package dingtalk

import (
	"context"
	"errors"
	"strings"
	"testing"
)

func TestIsRetryableNetworkError(t *testing.T) {
	cases := []struct {
		msg  string
		want bool
	}{
		{"read tcp 192.0.2.1:1->198.51.100.2:7890: read: connection reset by peer", true},
		{"unexpected EOF", true},
		{"Client.Timeout exceeded while awaiting headers", true},
		{"dingtalk API /x returned 400: invalid", false},
	}
	for _, tc := range cases {
		if got := isRetryableNetworkError(errors.New(tc.msg)); got != tc.want {
			t.Errorf("isRetryableNetworkError(%q) = %v, want %v", tc.msg, got, tc.want)
		}
	}
}

func TestRetryTransientNetworkRetriesTransientThenSucceeds(t *testing.T) {
	calls := 0
	err := retryTransientNetwork(context.Background(), "test", func() error {
		calls++
		if calls < 3 {
			return errors.New("connection reset by peer")
		}
		return nil
	})
	if err != nil {
		t.Fatalf("retryTransientNetwork error = %v", err)
	}
	if calls != 3 {
		t.Fatalf("calls = %d, want 3", calls)
	}
}

func TestRetryTransientNetworkDoesNotRetryBusinessError(t *testing.T) {
	calls := 0
	err := retryTransientNetwork(context.Background(), "test", func() error {
		calls++
		return errors.New("dingtalk API /x returned 400: invalid")
	})
	if err == nil {
		t.Fatal("expected business error to be returned")
	}
	if calls != 1 {
		t.Fatalf("calls = %d, want 1", calls)
	}
}

func TestBuildMediaUploadBody(t *testing.T) {
	body, contentType, err := buildMediaUploadBody("tender.docx", []byte("hello docx"))
	if err != nil {
		t.Fatalf("buildMediaUploadBody error = %v", err)
	}
	if !strings.HasPrefix(contentType, "multipart/form-data; boundary=") {
		t.Fatalf("content type = %q", contentType)
	}
	if !strings.Contains(body.String(), "hello docx") {
		t.Fatalf("body missing file bytes")
	}
}
