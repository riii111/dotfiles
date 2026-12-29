///|
async fn devin_execpolicy(words : Array[String]) -> String? {
  guard @env.get_env_var("HOME") is Some(home) else { return Some("prompt") }
  let rules = home + "/.codex/rules/"

  let (status, stdout, _) = @process.collect_output(
    "codex",
    [
      "execpolicy",
      "check",
      "-r",
      rules + "default.rules",
      "-r",
      rules + "command-constraints.rules",
      "--",
      ..words,
    ],
  ) catch {
    _ => return Some("prompt")
  }
  guard status == 0 else { return Some("prompt") }

  let result = stdout.json() catch { _ => return Some("prompt") }
  match result {
    { "decision": String(value), .. } => Some(value)
    { "matchedRules": [], .. } => None
    _ => Some("prompt")
  }
}

///|
async fn devin_output(
  event : Json,
  policy : async (Array[String]) -> String?,
) -> Json? {
  guard event is Object(fields) &&
    event is { "hook_event_name": String(name), "tool_name": String(tool), .. } else {
    return None
  }

  if tool == "exec" {
    fields["tool_name"] = "Bash"
    fields["cwd"] = Json::string(event_cwd(event))
  }

  match name {
    "PreToolUse" => devin_pre_tool_use(event)
    "PostToolUse" if tool == "exec" => devin_post_tool_use(event)
    "PermissionRequest" if tool == "exec" => devin_permission(event, policy)
    _ => None
  }
}

///|
async fn devin_pre_tool_use(event : Json) -> Json? {
  let result = pre_tool_use_output(event, ["--codex"], @pr_state.run_lookup)
  guard result
    is Some(
      {
        "hookSpecificOutput": {
          "permissionDecision": String("deny" | "ask"),
          "permissionDecisionReason": reason,
          ..
        },
        ..
      }
    ) else {
    return None
  }

  Some({ "decision": "block", "reason": reason })
}

///|
fn devin_post_tool_use(event : Json) -> Json? {
  guard event is Object(fields) &&
    event
    is {
      "tool_response": { "success": True, "output": String(output), .. },
      ..
    } else {
    return None
  }

  fields["tool_response"] = Json::string(output)
  guard created_pr(event) is Some(_) else { return None }

  // pr-wake は Devin に通知できないため、作成したセッションに確認を促す。
  Some({
    "hookSpecificOutput": {
      "hookEventName": "PostToolUse",
      "additionalContext": "Devin には pr-wake の通知が届きません。作成した PR の CI とレビュー指摘を gh-loupe で確認してください。",
    },
  })
}

///|
async fn devin_permission(
  event : Json,
  policy : async (Array[String]) -> String?,
) -> Json? {
  guard event is { "tool_input": { "command": String(command), .. }, .. } else {
    return None
  }

  let decision = codex_decision(event)
  if decision is Some((_, Deny(reason))) {
    return Some({ "decision": "block", "reason": Json::string(reason) })
  }

  // execpolicy は argv を受け取るため、シェルの解釈を要する入力の承認は Devin に委ねる。
  guard command
    .iter()
    .all(c => {
      c.is_ascii() &&
      (
        @text.is_word_char(c) ||
        c is ('.' | '/' | ':' | '@' | '%' | '+' | ',' | '=' | ' ' | '-')
      )
    }) else {
    return None
  }
  let words = @shell.split_on_whitespace(command)
  guard !words.is_empty() else { return None }

  match policy(words) {
    Some("forbidden") =>
      Some({ "decision": "block", "reason": "Codex execpolicy" })
    Some("allow") => Some({ "decision": "approve" })
    None if decision is Some((_, Allow)) => Some({ "decision": "approve" })
    _ => None
  }
}
