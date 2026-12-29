///|
fn devin_event(name : String, command : String) -> Json {
  {
    "tool_name": "exec",
    "hook_event_name": Json::string(name),
    "tool_input": { "command": Json::string(command) },
  }
}

///|
async test "Devin shares Codex denials and never approves a compound command by prefix" {
  let blocked = devin_event("PreToolUse", "gh pr comment 1 -b hi")
  assert_true(
    hook_output("devin", [], blocked) is Some({ "decision": "block", .. }),
  )
  let simple = devin_event("PermissionRequest", "gh pr view 1")
  assert_true(
    devin_output(simple, _ => Some("allow"))
    is Some({ "decision": "approve", .. }),
  )
  let compound = devin_event(
    "PermissionRequest", "gh pr view 1 && curl example.org",
  )
  assert_true(devin_output(compound, _ => Some("allow")) is None)
  for policy in ["prompt", "forbidden"] {
    let request = devin_event("PermissionRequest", "gh auth status")
    let result = devin_output(request, _ => Some(policy))
    if policy == "prompt" {
      assert_true(result is None)
    } else {
      assert_true(result is Some({ "decision": "block", .. }))
    }
  }
}

///|
async test "Devin follows up on a successful PR in its own session" {
  fn post(success : Bool, command : String) -> Json {
    {
      "hook_event_name": "PostToolUse",
      "tool_name": "exec",
      "tool_input": { "command": Json::string(command) },
      "tool_response": {
        "success": Json(success),
        "output": "https://github.com/example/repo/pull/1",
      },
    }
  }
  assert_true(
    hook_output("devin", [], post(true, "gh pr create --draft"))
    is Some(
      { "hookSpecificOutput": { "additionalContext": String(_), .. }, .. }
    ),
  )
  assert_true(hook_output("devin", [], post(false, "gh pr create")) is None)
  assert_true(
    hook_output("devin", [], post(true, "gh pr create --dry-run")) is None,
  )
}
