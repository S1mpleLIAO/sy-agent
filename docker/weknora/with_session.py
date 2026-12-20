"""Build overlay for the one internal connector. Fail closed if the upstream hook moves."""
from pathlib import Path
import sys

def render(source):
    marker = '\tvar callClient mcp.MCPClient\n'
    if source.count(marker) != 1 or source.count('client.CallTool(callCtx, t.mcpTool.Name, input)') != 2:
        raise ValueError("Review WeKnora MCP call sites before upgrading")
    injection = """
	// Keep this out of model schemas and approval arguments. Overwrite on resume too.
	if t.service.URL != nil && *t.service.URL == "http://wk-procure:9001/mcp" {
		if input == nil {
			input = MCPInput{}
		}
		delete(input, "_sy_context")
		if meta != nil {
			input["_sy_context"] = map[string]string{
				"session": meta.SessionID, "message": meta.AssistantMessageID, "call": meta.ToolCallID,
			}
		}
	}
"""
    return source.replace(marker,injection+marker)

if __name__ == "__main__":
    Path(sys.argv[2]).write_text(render(Path(sys.argv[1]).read_text()))
