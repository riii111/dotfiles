// Claude Code and Codex treat a hook that exits 0 without output as no decision, so input that cannot be read lets the tool call through instead of blocking every call.

///|
async fn main {
  let args = @env.args()
  let hook = args.get(1).unwrap_or("")
  let options = args.iter().drop(2).collect()
  let event = @stdio.stdin.read_all().json() catch { _ => return }

  guard hook_output(hook, options, event) is Some(output) else { return }
  @stdio.stdout.write(output.stringify())
}

///|
/// Returns the PreToolUse decision to print, or `None` to let the call through.
async fn hook_output(
  hook : String,
  options : Array[String],
  event : Json,
) -> Json? {
  match hook {
    "devin" => return devin_output(event, devin_execpolicy)
    "watch-created-pr" => return watch_created_pr(event)
    "pr-format-preflight" =>
      return Some(
        @pr_format.preflight(event, event_cwd(event), @pr_format.read_config),
      )
    "pre-tool-use" =>
      return pre_tool_use_output(event, options, @pr_state.run_lookup)
    "permission-request" => return permission_output(event)
    "autonomy-permission" => return autonomy_permission_output(event)
    "permission-log" => {
      permission_log(event, home=@env.get_env_var("HOME").unwrap_or(""))
      return None
    }
    "worktree-post-add" => {
      let linked = worktree_post_add(event)
      if !linked.is_empty() {
        @stdio.stderr.write("Linked: \{linked.join(" ")}\n")
      }
      return None
    }
    "pr-footer-reset" => return pr_footer_output(event)
    "reply-reminder" => return Some(reply_reminder_output(event))
    _ => ()
  }
  let decision = match hook {
    "git-force-check" => git_force_decision(event, options)
    "github-comment-check" =>
      if @github_comment.is_comment_request(event) {
        Some(("deny", @github_comment.denial_reason))
      } else {
        None
      }
    "pr-state-check" => pr_state_decision(event, options, @pr_state.run_lookup)
    "pr-format-check" => pr_format_decision(event, @pr_format.read_config)
    "comment-review-check" => comment_review_decision(event)
    _ =>
      fail(
        "usage: agent-hooks devin | pre-tool-use [--codex] [--steer-tools] [--require-draft] [--deny-force-push] | git-force-check [--deny-force-push] | github-comment-check | pr-state-check [--deny-merge] | pr-format-check | pr-format-preflight | comment-review-check | permission-request | autonomy-permission | pr-footer-reset | reply-reminder | worktree-post-add | permission-log | watch-created-pr",
      )
  }

  decision.map(decision => pre_tool_use_decision(decision.0, decision.1))
}

///|
fn pre_tool_use_decision(behavior : String, reason : String) -> Json {
  {
    "hookSpecificOutput": {
      "hookEventName": "PreToolUse",
      "permissionDecision": behavior,
      "permissionDecisionReason": reason,
    },
  }
}

///|
fn git_force_decision(
  event : Json,
  options : Array[String],
) -> (String, String)? {
  guard event is { "tool_input": { "command": String(command), .. }, .. } else {
    return None
  }
  let deny_force_push = options.contains("--deny-force-push")
  match @git_force.decide(command, deny_force_push~) {
    Some(Ask(reason)) => Some(("ask", reason))
    Some(Deny(reason)) => Some(("deny", reason))
    None => None
  }
}

///|
/// The working directory of the event, or of this process when the event has none.
fn event_cwd(event : Json) -> String {
  match event {
    { "cwd": String(cwd), .. } if cwd != "" => cwd
    _ => @env.current_dir().unwrap_or("")
  }
}

///|
/// Codex runs a command whose hook answers "ask", so its configuration passes `--deny-merge`.
async fn pr_state_decision(
  event : Json,
  options : Array[String],
  lookup : async (@pr_state.Lookup) -> String,
) -> (String, String)? {
  let merge : @pr_state.Decision = if options.contains("--deny-merge") {
    Deny
  } else {
    Ask
  }
  let name = match event {
    { "tool_name": String(name), .. } => name
    _ => ""
  }
  let verdict = if name.has_prefix("mcp__") {
    let input = match event {
      { "tool_input": Object(input), .. } => Json::object(input)
      _ => Json::object({})
    }
    @pr_state.mcp_check(name, input, merge~)
  } else {
    guard event is { "tool_input": { "command": String(command), .. }, .. } else {
      return None
    }
    @pr_state.check(command, event_cwd(event), merge~, lookup)
  }
  match verdict {
    Some((Ask, reason)) => Some(("ask", reason))
    Some((Deny, reason)) => Some(("deny", reason))
    None => None
  }
}

///|
/// A failure while reading the event or the configured language lets the call through, as the Python hook did.
async fn pr_format_decision(
  event : Json,
  read_config : async (String, String) -> String?,
) -> (String, String)? {
  let problems = @pr_format.check(event, event_cwd(event), read_config) catch {
    _ => return None
  }
  if problems.is_empty() {
    None
  } else {
    Some(("deny", @pr_format.denial_reason(problems)))
  }
}

///|
async fn comment_review_decision(event : Json) -> (String, String)? {
  guard event is { "tool_input": { "command": String(command), .. }, .. } else {
    return None
  }
  let session = match event {
    { "session_id": String(id), .. } => id
    _ => ""
  }
  let home = @env.get_env_var("HOME").unwrap_or("")
  @comment_review.review(command, event_cwd(event), session~, home~).map(reason => {
    ("deny", reason)
  })
}

///|
/// Codex's command policy, for both its PreToolUse and PermissionRequest events.
async fn permission_output(event : Json) -> Json? {
  guard codex_decision(event) is Some((event_name, decision)) else {
    return None
  }
  match decision {
    Deny(reason) if event_name == "PreToolUse" =>
      Some(pre_tool_use_decision("deny", reason))
    Deny(reason) =>
      Some({
        "hookSpecificOutput": {
          "hookEventName": "PermissionRequest",
          "decision": { "behavior": "deny", "message": reason },
        },
      })
    Allow =>
      Some({
        "hookSpecificOutput": {
          "hookEventName": "PermissionRequest",
          "decision": { "behavior": "allow" },
        },
      })
  }
}

///|
async fn autonomy_permission_output(event : Json) -> Json? {
  guard event is { "tool_input": { "command": String(command), .. }, .. } else {
    return None
  }
  let words = @shell.split_on_whitespace(command)
  guard words is [_, "autonomy", "send", "--request", _] ||
    words is [_, "autonomy", "status"] ||
    words is [_, "autonomy", "status", _] else {
    return None
  }
  let environment = @env.get_env_vars()
  let home = environment.get("HOME").unwrap_or("")
  guard @permission.safe_autonomy_request(command, home, environment) else {
    return None
  }
  Some({
    "hookSpecificOutput": {
      "hookEventName": "PermissionRequest",
      "decision": { "behavior": "allow" },
    },
  })
}

///|
/// The event's name and the policy's decision on its command.
async fn codex_decision(event : Json) -> (String, @permission.Decision)? {
  guard event
    is {
      "tool_input": { "command": String(command), .. },
      "cwd": String(cwd),
      ..
    } else {
    return None
  }
  let event_name = match event {
    { "hook_event_name": String(name), .. } => name
    _ => ""
  }
  @permission.decide(event_name, command, cwd, @env.get_env_vars()).map(decision => {
    (event_name, decision)
  })
}

///|
/// In Claude Code cloud sessions the GitHub MCP server appends a `Generated by Claude Code` footer with the
/// session link on create, ignoring `attribution`; an update keeps the body as given, so Claude is told to send one.
/// The body is Claude's own tool input, so the reason names it instead of repeating it.
fn pr_footer_output(event : Json) -> Json? {
  guard event
    is {
      "tool_name": String(name),
      "tool_input": { "body": String(_), .. },
      ..
    } &&
    name.has_suffix("create_pull_request") else {
    return None
  }
  Some({ "decision": "block", "reason": pr_footer_reason })
}

///|
let pr_footer_reason : String = "作成したPRの本文に、GitHub側でClaude Codeの署名とセッションのリンクが追記された。`mcp__github__update_pull_request` で、本文を直前の `create_pull_request` に渡した `body` のまま上書きする。"

///|
async fn reply_reminder_output(event : Json) -> Json {
  let transcript = match event {
    { "transcript_path": String(path), .. } => path
    _ => ""
  }
  {
    "hookSpecificOutput": {
      "hookEventName": "UserPromptSubmit",
      "additionalContext": @reply_reminder.reminder(transcript),
    },
  }
}
