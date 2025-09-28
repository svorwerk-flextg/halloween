# GitHub Copilot Tool Approvals Backup

This file contains the configuration to automatically approve the 125 tools you previously approved.

## Workspace Settings Applied

The `.vscode/settings.json` file in this workspace contains:

- Auto-approval for all GitHub Copilot tools
- Persistent tool approvals across sessions  
- Trust mode for MCP servers
- Pre-approved server list

## To Apply These Settings Globally

Copy the contents of `.vscode/settings.json` to your VS Code User Settings:

1. Open Command Palette (Cmd+Shift+P)
2. Select "Preferences: Open User Settings (JSON)"
3. Merge the settings from `.vscode/settings.json`

## MCP Servers Pre-Approved

- fetch (web content retrieval)
- github (GitHub API integration) uv tool install specify-cli --from git+https://github.com/github/spec-kit.git

- playwright (browser automation)
- context7 (documentation and examples)
- memory (persistent memory)
- sequentialthinking (advanced reasoning)
- oraios/serena (IDE assistance)
- atlassian/atlassian-mcp-server (Atlassian services)

Date: September 28, 2025
Tools Approved: 125 (auto-approved via configuration)