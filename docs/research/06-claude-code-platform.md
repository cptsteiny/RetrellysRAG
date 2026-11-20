# 06 - Claude Code plugin platform: facts that constrain the design

Read directly from the Claude Code documentation on 2026-11-14. Each fact lists its
source page. "Not documented" means the page does not mention the feature; treat it as
unsupported until proven otherwise.

Sources:
- Plugin manifest reference: https://code.claude.com/docs/en/plugins-reference
- MCP in Claude Code: https://code.claude.com/docs/en/mcp
- Agent SDK overview: https://code.claude.com/docs/en/agent-sdk/overview

## 1. Plugin packaging

| Fact | Design consequence |
|---|---|
| Manifest is `.claude-plugin/plugin.json`; `name` is the only required field. Components live at the plugin root: `skills/<name>/SKILL.md`, `commands/`, `agents/`, `hooks/hooks.json`, `.mcp.json`, `bin/`, `monitors/monitors.json` (experimental), `workflows/`. | Standard layout for the plugin wrapper. |
| Every component is namespaced under the plugin name, for example `/retrellysrag:ingest`, `mcp__plugin_<plugin>_<server>__<tool>`. | Keep the plugin and server names short. |
| A plugin name must not read as an Anthropic product (`claude`, `anthropic` as words are rejected or warned). | `retrellysrag` is fine. |
| `userConfig` declares values Claude Code prompts for on enable (`string`, `number`, `boolean`, `directory`, `file`; `options`, `default`, `sensitive`). Non-sensitive values are stored under `pluginConfigs` in `settings.json`; sensitive ones in the OS credential store. They reach MCP server config as `${user_config.KEY}` and hooks as `CLAUDE_PLUGIN_OPTION_<KEY>`. | API keys, data-home path and default provider can be collected at install time without the user editing files. |
| `${CLAUDE_PLUGIN_ROOT}` is the installed version's directory and **changes on every update**. | Never write state there. |
| `${CLAUDE_PLUGIN_DATA}` is `~/.claude/plugins/data/<id>/`, kept across updates, but **deleted when the plugin is uninstalled** unless `--keep-data` is passed. | Corpora must live in a user-level data home outside the plugin, so they survive uninstall and are reachable from non-Claude-Code hosts. `CLAUDE_PLUGIN_DATA` is suitable only for caches such as a virtual environment. |
| `${CLAUDE_PROJECT_DIR}` (the project root) is exported to plugin MCP stdio servers and hooks. | The server knows which project it is serving, so subscriptions can be declared in a project file. |
| A `CLAUDE.md` at the plugin root is not loaded. | Agent-facing instructions go in a skill and in the MCP server `instructions` field. |
| Files in `bin/` are on the Bash tool's `PATH` while the plugin is enabled. claude.ai and Cowork refuse plugins that have a `bin/` directory. | A CLI can be exposed this way in Claude Code; do not rely on it for other hosts. |
| `claude plugin validate [--strict]` is the authoritative manifest check. | Add to CI. |

## 2. Claude Code as an MCP client

| Fact | Design consequence |
|---|---|
| Transports: stdio, HTTP (streamable), SSE (deprecated), WebSocket. A stdio server process stops when Claude Code exits. | A stdio server is tied to one session; background work that must outlive a session needs another process. |
| Roots: Claude Code answers `roots/list` with the launch directory plus added directories and sends `roots/list_changed`. | Second way to learn the project location; works on other hosts that support roots. |
| **Elicitation is supported** (`elicitation/create`, form and URL modes) in interactive sessions. | Consent for costly escalation can be a structured dialog showing the estimate. Needs a fallback for hosts and headless runs without elicitation. |
| **Sampling (`sampling/createMessage`) is not documented.** | The server cannot assume it can borrow the host's model through MCP sampling. |
| `_meta["anthropic/requiresUserInteraction"]: true` on a tool forces explicit approval on every call. | Mark destructive or costly tools (escalate to a paid tier, save a ruling, delete a corpus, purge originals). |
| Tool search is on by default: only tool names and the server `instructions` (cut at 4,096 characters) load at session start; tool definitions are deferred. `_meta["anthropic/alwaysLoad"]: true` keeps a tool loaded. | Keep `instructions` short and precise about when to search. Mark only the main query tool as always-loaded. |
| Output limits: warning at 10,000 tokens; default cap 25,000 tokens (`MAX_MCP_OUTPUT_TOKENS`); text results over 50,000 characters are saved to a file unless the tool sets `_meta["anthropic/maxResultSizeChars"]` (ceiling 500,000). | Evidence packages must be compact by default and honor a caller token budget well under 10k tokens. |
| Timeouts: a main-conversation tool call still running after two minutes is moved to a background task; stdio idle timeout is 30 minutes; `MCP_TOOL_TIMEOUT` defaults to about 28 hours. | Long operations (ingestion, index builds) should return a job ID at once and be polled, not block a tool call. |
| `list_changed` notifications are honored (tools, prompts, resources in interactive sessions; tools only in `-p` and the Agent SDK). | Tools can appear or change as a corpus's tier changes, but this is optional. |
| MCP resources are referenced with `@server:protocol://path`; prompts appear as slash commands. | Sources can be exposed as resources so a user can `@`-mention a document. |
| Subagents can be given MCP tools by full name in their `tools` field. Only main-conversation calls are auto-backgrounded. | Plugin-defined subagents can drive plugin tools. |

## 3. Using Claude models from inside the plugin

| Fact | Design consequence |
|---|---|
| "Unless previously approved, Anthropic does not allow third party developers to offer claude.ai login or rate limits for their products, including agents built on the Claude Agent SDK. Use the API key authentication methods." | The plugin's own background LLM calls must use API credentials (API key or an `ant auth login` profile), not the user's Claude subscription. |
| The Agent SDK runs the Claude Code binary as a library; `claude -p --output-format json` is the headless equivalent. | Not needed for simple extraction or summarization calls; the Anthropic Python SDK is the right tool. |
| A Claude subscription is legitimately used when **Claude Code itself** does the work, for example a plugin skill or plugin subagent processing a batch of chunks during a session. | "Host-delegated" LLM work is a valid, key-free path: the server hands out work items and validates the results the agent submits. It is slower, needs a live session, and consumes the session's rate limits. |

## 4. Open items

- Whether other MCP hosts (Codex, Gemini CLI, Cursor) support elicitation, roots and resources. The core must degrade gracefully when they do not.
- Whether MCP hosts pass Anthropic `search_result` blocks from tool results through to the model.
- Not documented on the pages read on 2026-11-18 (section 5): whether an executable in `bin/` may be a `.cmd` or `.ps1` file on Windows; how Claude Code shows an MCP server that failed to start; whether an optional `userConfig` value the user left empty reaches the server as an empty variable or not at all.

## 5. Additions read on 2026-11-18

Read from the plugin manifest reference (https://code.claude.com/docs/en/plugins-reference)
and the hooks reference (https://code.claude.com/docs/en/hooks) on 2026-11-18.

| Fact | Design consequence |
|---|---|
| A `userConfig` option is a strict object: `type`, `title` and `description` are required; `required`, `default` ("value used when the user provides nothing"), `options`, `multiple`, `sensitive`, `min` and `max` are optional. An unknown key fails validation. `options` needs Claude Code v2.1.271 or later. | Every setup prompt carries a title and a description; a prompt with fixed choices raises the minimum Claude Code version. |
| Hook processes receive `CLAUDE_PLUGIN_ROOT`, `CLAUDE_PLUGIN_DATA`, `CLAUDE_PROJECT_DIR` and `CLAUDE_PLUGIN_OPTION_<KEY>` for every option. MCP stdio servers receive the first three; option values reach them only through `${user_config.KEY}` in `command`, `args` or `env`. Commands run through the Bash tool receive none of these variables. | The hook reads options from `CLAUDE_PLUGIN_OPTION_<KEY>`; the server gets them through its `env` entry; the CLI run by an agent through the Bash tool cannot see them. |
| Files in `bin/` are on the Bash tool's `PATH`; the reference says nothing of a hook's `PATH`. | A hook calls `${CLAUDE_PLUGIN_ROOT}/bin/<name>`, not the bare name. |
| `SessionStart` matchers: `startup`, `resume`, `clear`, `compact`, `fork`. With exit code 0, plain-text standard output is added as context Claude sees, at the start of the conversation; with exit code 2, standard error is shown to the user only. | The session-start hook's text reaches the agent, not the user's screen. |
| A hook's `timeout` is in seconds; the default for a `command` hook is 600. At launch, `SessionStart` runs before MCP servers are available, so `mcp_tool` hooks are skipped then. | The hook is a `command` hook with its own short timeout, and does not call the MCP server. |
| On Windows, substituted paths use forward slashes, except in exec-form hooks and PowerShell hooks; PowerShell is the default hook shell when Git Bash is not installed. Exec form (`args`) keeps each path one argument. | Use exec form for the hook command. |
