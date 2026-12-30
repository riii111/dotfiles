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
fn result(target : Target, head : String, auto : Bool) -> Json {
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
          "state": "OPEN",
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
async test "merge and auto preserve the receipt and verify every head" {
  for mode in ["merge", "auto"] {
    for failure in ["none", "changed", "offline", "before", "unconfirmed"] {
      if mode == "merge" && failure == "unconfirmed" {
        continue
      }
      let req = request(mode)
      let mut sent : Array[String] = []
      let mut reads = 0
      let mut snapshots = 0
      let send = fn(op : Operation) -> Json raise Failure {
        match op {
          Snapshot(_) => {
            snapshots += 1
            let head = if failure == "before" && snapshots == 2 { b } else { a }
            response(head, "riii111/example", false)
          }
          Merge(_) | Auto(_, _) => {
            if !sent.is_empty() {
              raise Refused("duplicate submission")
            }
            sent = gh_args(op)
            if mode == "merge" {
              { "uuid": "request-id" }
            } else {
              {
                "data": {
                  "enablePullRequestAutoMerge": {
                    "pullRequest": { "id": "pr2" },
                  },
                },
              }
            }
          }
          Result(_, target) => {
            reads += 1
            if failure == "offline" {
              raise Refused("offline")
            }
            let head = if failure == "changed" && target.number == 1 {
              b
            } else {
              target.head
            }
            result(target, head, mode == "auto" && failure != "unconfirmed")
          }
        }
      }
      let outcome = Some(execute(req, op => send(op))) catch {
        Refused(_) => None
      }
      if failure == "before" {
        assert_true(outcome is None && sent.is_empty())
        continue
      }
      let (output, matched) = outcome.unwrap()
      assert_eq(matched, failure == "none")
      assert_eq(
        output.field("verification").text(),
        Some(
          match failure {
            "none" => "matched"
            "changed" => "failed: head changed"
            "unconfirmed" => "failed: auto-merge not confirmed"
            _ => "failed: offline"
          },
        ),
      )
      assert_eq(reads, if failure == "offline" { 1 } else { 2 })
      assert_true(
        output.field("note").text().unwrap().contains("Do not resend"),
      )
      if mode == "merge" {
        assert_eq(
          output.field("request").field("uuid").text(),
          Some("request-id"),
        )
        assert_true(
          sent.contains("repos/riii111/example/pulls/2/merge-async") &&
          sent.contains("sha=\{b}") &&
          sent.contains("bypass_rules=false"),
        )
      } else {
        assert_true(sent.contains("head=\{b}") && sent.contains("stack=true"))
      }
    }
  }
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
