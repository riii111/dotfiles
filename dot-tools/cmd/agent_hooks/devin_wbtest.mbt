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

  let cases = [
    ("gh pr view 1", Some("allow"), Some("approve")),
    ("gh pr view 1 && curl example.org", Some("allow"), None),
    ("sudo true", Some("allow"), Some("block")),
    ("gh auth status", Some("forbidden"), Some("block")),
    ("gh auth status", Some("prompt"), None),
    ("gh auth status", None, Some("approve")),
    ("python3 -B check.py", None, None),
  ]

  for (command, policy, expected) in cases {
    let event = devin_event("PermissionRequest", command)
    let result = devin_output(event, _ => policy)

    let actual = match result {
      Some({ "decision": String(value), .. }) => Some(value)
      None => None
      _ => fail("invalid Devin decision")
    }
    assert_eq(actual, expected, msg=command)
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
      {
        "hookSpecificOutput": {
          "hookEventName": "PostToolUse",
          "additionalContext": String(_),
          ..
        },
        ..
      }
    ),
  )

  assert_true(hook_output("devin", [], post(false, "gh pr create")) is None)
  assert_true(
    hook_output("devin", [], post(true, "gh pr create --dry-run")) is None,
  )
}
