///|
test "log lines escape like Python's json.dumps without ensure_ascii" {
  let line = python_json_line([
    ("time", "T"),
    ("event", "PermissionDenied"),
    ("session", Json::null()),
    ("command", "é\"\n\t\u{1}\u{7f}\u{2028}"),
    ("unsandboxed", true),
  ])
  assert_eq(
    line, "{\"time\": \"T\", \"event\": \"PermissionDenied\", \"session\": null, \"command\": \"é\\\"\\n\\t\\u0001\u{7f}\u{2028}\", \"unsandboxed\": true}\n",
  )
}

///|
test "timestamps carry the local offset like %z" {
  let saved = @env.get_env_var("TZ")
  defer (match saved {
    Some(value) => @env.set_env_var("TZ", value)
    None => @env.unset_env_var("TZ")
  })
  // POSIX TZ strings, so no zone database is needed.
  @env.set_env_var("TZ", "UTC")
  assert_eq(local_timestamp(0L), "1970-01-01T00:00:00+0000")
  @env.set_env_var("TZ", "JST-9")
  assert_eq(local_timestamp(1700000000L), "2023-11-15T07:13:20+0900")
  @env.set_env_var("TZ", "NST3:30")
  assert_eq(local_timestamp(951782400L), "2000-02-28T20:30:00-0330")
}

///|
async test "permission-log appends a private record of a Bash prompt" {
  let home = @fs.tmpdir(prefix="permission-log")
  defer @fs.rmdir(home, recursive=true)
  let event : Json = {
    "hook_event_name": "PermissionRequest",
    "session_id": "s1",
    "cwd": "/repo",
    "permission_mode": "auto",
    "tool_name": "Bash",
    "tool_input": {
      "command": "KEY='FAKE ENV' /bin/New-tool_2.1 --FAKE FAKE",
      "dangerouslyDisableSandbox": true,
    },
  }
  permission_log(event, home~)
  permission_log(
    {
      "hook_event_name": "PermissionDenied",
      "reason": "rejected [FAKE]",
      "tool_name": "Read",
    },
    home~,
  )
  let path = home + "/.local/state/claude/permission-events.jsonl"
  let lines = @fs.read_file(path).text().split("\n").collect()
  assert_eq(lines.length(), 3)
  guard @json.parse(lines[0].to_owned())
    is {
      "event": "PermissionRequest",
      "session": "s1",
      "cwd": "/repo",
      "mode": "auto",
      "tool": "Bash",
      "classification": {
        "head": "New-tool_2.1",
        "shape": "variable assignment",
        ..
      },
      "unsandboxed": True,
      "time": String(time),
      ..
    } else {
    fail("unexpected record: \{lines[0]}")
  }
  assert_false(lines[0].contains("FAKE"))
  assert_false(lines[0].contains("\"command\""))
  assert_eq(time.length(), 24)
  guard @json.parse(lines[1].to_owned())
    is { "classification": { "cause": "rule", .. }, "session": Null, .. } &&
    !lines[1].contains("command") else {
    fail("unexpected record: \{lines[1]}")
  }
  assert_false(lines[1].contains("FAKE"))
  assert_false(lines[1].contains("\"reason\""))
  let (_, listing, _) = @process.collect_output("ls", ["-l", path])
  assert_true(listing.text().has_prefix("-rw-------"))
}

///|
async test "permission-log ignores input it cannot use" {
  let home = @fs.tmpdir(prefix="permission-log")
  defer @fs.rmdir(home, recursive=true)
  permission_log(Json::string("not an event"), home~)
  permission_log({ "tool_name": "Bash" }, home="")
  assert_false(@fs.exists(home + "/.local"))
}

///|
test "only literal executables and known subcommands survive" {
  assert_eq(
    classify_command("/bin/env -i -u FAKE KEY=x git -C /tmp status"),
    ("git status", "single command"),
  )
  assert_eq(
    classify_command("npm private-task && git status"),
    ("npm", "compound"),
  )
  assert_eq(classify_command("echo '$(secret);'"), ("echo", "single command"))
  assert_eq(
    classify_command("echo \"$(secret)\""),
    ("echo", "command substitution"),
  )
  assert_eq(
    classify_command("for x in a; do echo $x; done"),
    ("unknown", "loop"),
  )
  for
    command in [
      "'KEY=x' FAKE",
      "KEY\\=x FAKE",
      "env -S FAKE",
      "env -u $KEY FAKE",
      "env --unknown FAKE",
      "--token FAKE",
      "$BIN/FAKE",
      "`echo FAKE`",
      "KEY=${x:- FAKE } git",
      "KEY=x; FAKE",
      "KEY=x\nFAKE",
      "KEY=x",
      "a".repeat(33),
      "git 'unterminated",
      "é",
      "",
    ] {
    assert_eq(classify_command(command).0, "unknown", msg=command)
  }
}

///|
test "denial categories discard the rule and details" {
  assert_eq(
    denial_cause("Classifier unavailable [FAKE]"),
    "classifier unavailable",
  )
  assert_eq(denial_cause("Auto mode could not evaluate FAKE"), "no verdict")
  assert_eq(denial_cause("FAKE"), "other")
  assert_eq(denial_cause(Json::null()), "unknown")
}
