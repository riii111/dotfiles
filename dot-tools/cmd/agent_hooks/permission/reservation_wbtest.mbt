///|
async test "reservation decisions recheck each hook event and retain legacy policy" {
  let event : Json = {
    "hook_event_name": "PreToolUse",
    "tool_name": "mcp__github__create_pull_request",
    "tool_input": { "owner": "owner", "repo": "repo", "draft": true },
    "cwd": "/work/repo",
    "session_id": "untrusted-event-session",
  }
  let requests : Array[(String, String, String?)] = []
  let mut response = "allowed"
  let lookup = async fn(source : String, operation : String, repo : String?) {
    @async.sleep(0)
    requests.push((source, operation, repo))
    response
  }
  assert_true(
    reservation_decision(event, Some("worker"), lookup)
    is PermitClassifiedOperation,
  )
  response = "denied"
  assert_true(
    reservation_decision(event, Some("worker"), lookup)
    is RejectReservationOperation,
  )
  response = "not_reserved"
  assert_true(
    reservation_decision(event, Some("worker"), lookup) is PassToExistingPolicy,
  )
  assert_eq(requests, [
    ("worker", "draft_pr", Some("owner/repo")),
    ("worker", "draft_pr", Some("owner/repo")),
    ("worker", "draft_pr", Some("owner/repo")),
  ])
  assert_true(
    reservation_decision(event, None, lookup) is RejectReservationOperation,
  )
  assert_eq(requests.length(), 3)
}

///|
async test "reservation prototype rejects uncertain operations and responses" {
  let allowed = async fn(
    _source : String,
    _operation : String,
    _repo : String?,
  ) {
    @async.sleep(0)
    "allowed"
  }
  let cases : Array[Json] = [
    {
      "tool_name": "Bash",
      "tool_input": {
        "command": "gh issue close 17 --repo owner/repo; git push",
      },
    },
    {
      "tool_name": "Bash",
      "tool_input": { "command": "env gh issue close 17 --repo owner/repo" },
    },
    {
      "tool_name": "Bash",
      "tool_input": { "command": "gh\u{a0}issue close 17 --repo owner/repo" },
    },
    {
      "tool_name": "Bash",
      "tool_input": { "command": "gh issue close 17 --repo owner/$REPO" },
    },
    { "tool_name": "Bash", "tool_input": { "command": "git push origin HEAD" } },
    {
      "tool_name": "Bash",
      "tool_input": { "command": "gh issue close 17 --repo owner/repo" },
    },
    {
      "tool_name": "mcp__other__create_pull_request",
      "tool_input": { "owner": "owner", "repo": "repo", "draft": true },
    },
    {
      "tool_name": "mcp__github__create_pull_request",
      "tool_input": { "owner": "owner", "repo": "repo", "draft": false },
    },
    {
      "tool_name": "mcp__github__create_pull_request",
      "tool_input": { "owner": "owner" },
    },
    {
      "tool_name": "mcp__github__merge_pull_request",
      "tool_input": { "owner": "owner", "repo": "repo" },
    },
  ]
  assert_true(
    reservation_action({
      "tool_name": "Bash",
      "tool_input": { "command": "gh\u{a0}issue close 17 --repo owner/repo" },
    })
    is Unclassified,
  )
  for event in cases {
    assert_true(
      reservation_decision(event, Some("parent"), allowed)
      is RejectReservationOperation,
    )
  }
  let draft : Json = {
    "tool_name": "mcp__github__create_pull_request",
    "tool_input": { "owner": "owner", "repo": "repo", "draft": true },
  }
  assert_true(
    reservation_decision(draft, Some("worker"), allowed)
    is PermitClassifiedOperation,
  )
  for answer in ["unknown", "denied", "", "ALLOW", "not_reserved "] {
    assert_true(
      reservation_decision(draft, Some("worker"), async fn(_, _, _) {
        @async.sleep(0)
        answer
      })
      is RejectReservationOperation,
    )
  }
}

///|
async test "reservation failures and legacy denials stay closed" {
  let event : Json = {
    "hook_event_name": "PreToolUse",
    "tool_name": "Bash",
    "tool_input": { "command": "git reset --hard" },
    "cwd": "/",
  }
  let not_reserved = async fn(_ : String, _ : String, _ : String?) {
    @async.sleep(0)
    "not_reserved"
  }
  assert_true(
    reservation_decision(event, Some("worker"), not_reserved)
    is PassToExistingPolicy,
  )
  assert_true(
    decide("PreToolUse", "git reset --hard", "/", {}) is Some(Deny(_)),
  )
  let failed = async fn(_ : String, _ : String, _ : String?) {
    @async.sleep(0)
    raise LookupFailure
  }
  assert_true(
    reservation_decision(event, Some("worker"), failed)
    is RejectReservationOperation,
  )
}

///|
async test "issue close is never authorized by a broad reservation grant" {
  let event : Json = {
    "tool_name": "Bash",
    "tool_input": { "command": "gh issue close 17 --repo owner/repo" },
  }
  let mut result = "allowed"
  let lookup = async fn(source : String, operation : String, repo : String?) {
    @async.sleep(0)
    assert_eq(source, "worker")
    assert_eq(operation, "github_write")
    assert_eq(repo, Some("owner/repo"))
    result
  }
  assert_true(
    reservation_decision(event, Some("worker"), lookup)
    is RejectReservationOperation,
  )
  result = "not_reserved"
  assert_true(
    reservation_decision(event, Some("worker"), lookup) is PassToExistingPolicy,
  )
}

///|
async test "reservation grant cannot authorize review returns or autonomy sends" {
  let allowed = async fn(_ : String, _ : String, _ : String?) {
    @async.sleep(0)
    "allowed"
  }
  let not_reserved = async fn(_ : String, _ : String, _ : String?) {
    @async.sleep(0)
    "not_reserved"
  }
  let events : Array[Json] = [
    {
      "tool_name": "mcp__codex_app__send_message_to_thread",
      "tool_input": { "prompt": "$task-review-cycle\nLGTM", "model": "other" },
    },
    {
      "tool_name": "Bash",
      "tool_input": {
        "command": "/home/u/.local/bin/harnexus autonomy send --request /tmp/event.json",
      },
      "cwd": "/",
      "hook_event_name": "PermissionRequest",
    },
  ]
  for event in events {
    assert_true(
      reservation_decision(event, Some("worker"), allowed)
      is RejectReservationOperation,
    )
    assert_true(
      reservation_decision(event, Some("worker"), not_reserved)
      is PassToExistingPolicy,
    )
  }
}

///|
suberror ReservationLookupFailure {
  LookupFailure
}

///|
test "reservation notification contains only an identifier and an opaque revision" {
  assert_true(
    valid_reservation_notification({
      "reservationId": "reservation-1",
      "revision": "v1/$literal",
    }),
  )
  assert_false(
    valid_reservation_notification({
      "reservationId": "reservation-1",
      "revision": " \t ",
    }),
  )
  assert_false(
    valid_reservation_notification({
      "reservationId": "reservation-1",
      "revision": "v1",
      "approved": true,
    }),
  )
  assert_false(
    valid_reservation_notification({ "reservationId": " \n ", "revision": "v1" }),
  )
  assert_false(
    valid_reservation_notification({
      "reservationId": "reservation-1",
      "revision": 1,
    }),
  )
  assert_false(
    valid_reservation_notification({
      "reservationId": "reservation-1",
      "version": 1,
    }),
  )
}
