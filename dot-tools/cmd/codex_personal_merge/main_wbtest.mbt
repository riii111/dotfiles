///|
let a : String = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"

///|
let b : String = "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"

///|
fn request(operation : String) -> Request {
  parse_request({
    "repo": "riii111/example",
    "operation": operation,
    "method": "squash",
    "targets": [{ "number": 1, "head": a }, { "number": 2, "head": b }],
  }) catch {
    _ => abort("invalid test request")
  }
}

///|
fn response(head : String, owner : String, next : Bool) -> Json {
  let fixture =
    #|{"data":{"repository":{"nameWithOwner":"riii111/example","pullRequest":{
    #|"id":"pr2","number":2,"state":"OPEN","headRefOid":"TOP",
    #|"baseRepository":{"nameWithOwner":"riii111/example"},"stackEntry":{"position":2},
    #|"stack":{"size":2,"entries":{"totalCount":2,"pageInfo":{"hasNextPage":NEXT},
    #|"nodes":[{"position":1,"pullRequest":{"number":1,"state":"OPEN","headRefOid":"HEAD","baseRepository":{"nameWithOwner":"OWNER"}}},
    #|{"position":2,"pullRequest":{"number":2,"state":"OPEN","headRefOid":"TOP","baseRepository":{"nameWithOwner":"riii111/example"}}}]}}}}}}
  @json.parse(
    fixture
    .replace_all(old="TOP", new=b)
    .replace_all(old="HEAD", new=head)
    .replace_all(old="OWNER", new=owner)
    .replace_all(old="NEXT", new=next.to_string()),
  ) catch {
    _ => abort("invalid test fixture")
  }
}

///|
fn result(target : Target, head : String, state : String, auto : Bool) -> Json {
  let auto_merge : Json = if auto {
    { "mergeMethod": "SQUASH" }
  } else {
    Json::null()
  }
  {
    "data": {
      "repository": {
        "nameWithOwner": "riii111/example",
        "pullRequest": {
          "number": target.number,
          "state": state,
          "headRefOid": head,
          "baseRepository": { "nameWithOwner": "riii111/example" },
          "autoMergeRequest": auto_merge,
        },
      },
    },
  }
}

///|
test "stack checks all heads, owners and complete pagination" {
  let req = request("merge")
  assert_true(
    parse_snapshot(response(a, "riii111/example", false).field("data"), req).targets ==
    req.targets,
  )
  for
    bad in [
      response(b, "riii111/example", false),
      response(a, "other/example", false),
      response(a, "riii111/example", true),
    ] {
    let denied = try {
      let _ = parse_snapshot(bad.field("data"), req)
      false
    } catch {
      Refused(_) => true
    }
    assert_true(denied)
  }
}

///|
async test "only pending targets are polled and the submission is sent once" {
  for mode in ["merge", "auto"] {
    let req = request(mode)
    let mut submissions = 0
    let mut snapshots = 0
    let mut submitted_args : Array[String] = []
    let reads = [0, 0]
    let mut pauses = 0
    let send = fn(op : Operation) -> Json {
      match op {
        Snapshot(_) => {
          snapshots += 1
          response(a, "riii111/example", false)
        }
        Merge(_) | Auto(_, _) => {
          submissions += 1
          submitted_args = gh_args(op)
          if mode == "auto" {
            {
              "data": {
                "enablePullRequestAutoMerge": { "pullRequest": { "id": "pr2" } },
              },
            }
          } else {
            { "uuid": "request-id" }
          }
        }
        Result(_, target) => {
          let index = target.number - 1
          reads[index] += 1
          let state = if target.number == 1 || reads[index] == 3 {
            "MERGED"
          } else {
            "OPEN"
          }
          result(target, target.head, state, false)
        }
      }
    }
    let (output, complete) = execute(req, op => send(op), () => pauses += 1)
    assert_true(complete)
    assert_eq(output.field("completion").text(), Some("complete"))
    assert_eq(
      output.field("note").text(),
      Some("Lower stack heads are not atomically fixed."),
    )
    assert_true(output.field("remaining") is Array([]))
    assert_eq(snapshots, 2)
    assert_eq(submissions, 1)
    if mode == "auto" {
      assert_true(submitted_args.contains("head=\{b}"))
      assert_true(submitted_args.contains("stack=true"))
    } else {
      assert_true(submitted_args.contains("sha=\{b}"))
      assert_true(submitted_args.contains("bypass_rules=false"))
    }
    assert_eq(reads, [1, 3])
    assert_eq(pauses, 2)
  }
}

///|
async test "unconfirmed, changed, reserved and timed out targets stay incomplete" {
  for failure in ["offline", "changed", "reserved", "timeout"] {
    let req = request(if failure == "reserved" { "auto" } else { "merge" })
    let mut reads = 0
    let mut submissions = 0
    let mut pauses = 0
    let send = fn(op : Operation) -> Json raise Failure {
      match op {
        Snapshot(_) => response(a, "riii111/example", false)
        Merge(_) | Auto(_, _) => {
          submissions += 1
          {
            "data": {
              "enablePullRequestAutoMerge": { "pullRequest": { "id": "pr2" } },
            },
          }
        }
        Result(_, target) => {
          reads += 1
          if target.number == 1 {
            result(target, target.head, "MERGED", false)
          } else if failure == "offline" {
            raise Refused("offline")
          } else {
            result(
              target,
              if failure == "changed" {
                a
              } else {
                b
              },
              if failure == "changed" {
                "MERGED"
              } else {
                "OPEN"
              },
              failure == "reserved",
            )
          }
        }
      }
    }
    let (output, complete) = execute(req, op => send(op), () => pauses += 1)
    assert_false(complete)
    assert_eq(output.field("completion").text(), Some("incomplete"))
    assert_eq(
      output.field("note").text(),
      Some(
        "Do not resend; inspect remaining pull requests. Lower stack heads are not atomically fixed.",
      ),
    )
    guard output.field("observed") is Array(items) &&
      output.field("remaining") is Array(remaining) else {
      abort("missing results")
    }
    assert_eq(items[0].field("status").text(), Some("merged"))
    assert_eq(
      items[1].field("status").text(),
      Some(
        match failure {
          "offline" => "unconfirmed"
          "changed" => "head_changed"
          "reserved" => "reserved"
          _ => "timed_out"
        },
      ),
    )
    assert_eq(remaining.length(), 1)
    assert_eq(remaining[0].field("number").int(), Some(2))
    assert_eq(submissions, 1)
    assert_eq(reads, if failure == "timeout" { 11 } else { 2 })
    assert_eq(pauses, if failure == "timeout" { 9 } else { 0 })
  }
}

///|
async test "changed snapshot refuses submission" {
  let mut snapshots = 0
  let mut submissions = 0
  let send = fn(op : Operation) -> Json {
    match op {
      Snapshot(_) => {
        snapshots += 1
        response(if snapshots == 1 { a } else { b }, "riii111/example", false)
      }
      _ => {
        submissions += 1
        Json::null()
      }
    }
  }
  let denied = try {
    let _ = execute(request("merge"), op => send(op), () => ())
    false
  } catch {
    Refused(_) => true
  }
  assert_true(denied)
  assert_eq(submissions, 0)
}

///|
async test "a stalled read respects the deadline and retains earlier results" {
  let started = @async.now()
  let send = async fn(op : Operation) -> Json raise Failure {
    match op {
      Snapshot(_) => response(a, "riii111/example", false)
      Merge(_) => { "uuid": "request-id" }
      Result(_, target) if target.number == 1 =>
        result(target, target.head, "MERGED", false)
      Result(_, _) => {
        @async.sleep(30000)
        Json::null()
      }
      _ => raise Refused("unexpected operation")
    }
  }
  let (output, complete) = execute(request("merge"), send, () => {
    @async.sleep(1000)
  })
  let elapsed = @async.now() - started
  assert_false(complete)
  assert_true(elapsed >= 9000 && elapsed < 15000)
  guard output.field("observed") is Array(items) else {
    abort("missing results")
  }
  assert_eq(items[0].field("status").text(), Some("merged"))
  assert_eq(items[1].field("status").text(), Some("timed_out"))
  assert_true(items[1].field("observation") is Null)
}

///|
test "only explicit dotfiles admin merges bypass rules and pin the head" {
  for mode in ["merge", "admin"] {
    let req = parse_request({
      "repo": "riii111/dotfiles",
      "operation": mode,
      "method": "squash",
      "targets": [{ "number": 1, "head": a }],
    })
    let args = gh_args(Merge(req))
    assert_true(args.contains("repos/riii111/dotfiles/pulls/1/merge-async"))
    assert_true(args.contains("sha=\{a}"))
    assert_true(
      args.contains(
        if mode == "admin" {
          "bypass_rules=true"
        } else {
          "bypass_rules=false"
        },
      ),
    )
  }
}
