///|
let a : String = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"

///|
let b : String = "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"

///|
let other : String = "cccccccccccccccccccccccccccccccccccccccc"

///|
fn request_json() -> Json {
  {
    "repo": "riii111/example",
    "operation": "merge",
    "method": "squash",
    "targets": [{ "number": 1, "head": a }, { "number": 2, "head": b }],
  }
}

///|
fn pull(number : Int32, head : String, repo : String) -> Json {
  {
    "number": number,
    "state": "OPEN",
    "headRefOid": head,
    "baseRepository": { "nameWithOwner": repo },
  }
}

///|
fn stack_response(
  first_head : String,
  first_repo : String,
  next_page : Bool,
) -> Json {
  let one = pull(1, first_head, first_repo)
  let two = pull(2, b, "riii111/example")
  let pr : Json = {
    "id": "pr2",
    "number": 2,
    "state": "OPEN",
    "headRefOid": b,
    "baseRepository": { "nameWithOwner": "riii111/example" },
    "stackEntry": { "position": 2 },
    "stack": {
      "size": 2,
      "entries": {
        "totalCount": 2,
        "pageInfo": { "hasNextPage": next_page },
        "nodes": [
          { "position": 1, "pullRequest": one },
          { "position": 2, "pullRequest": two },
        ],
      },
    },
  }
  {
    "data": {
      "repository": { "nameWithOwner": "riii111/example", "pullRequest": pr },
    },
  }
}

///|
fn result_response(target : Target, head : String) -> Json {
  {
    "data": {
      "repository": {
        "nameWithOwner": "riii111/example",
        "pullRequest": pull(target.number, head, "riii111/example"),
      },
    },
  }
}

///|
fn refused(f : () -> Unit raise Failure) -> Bool {
  try {
    f()
    false
  } catch {
    Refused(_) => true
  }
}

///|
test "strict requests reject unauthorized, duplicate and malformed targets" {
  let valid = request_json()
  let fields = match valid {
    Object(fields) => fields
    _ => abort("test")
  }
  let cases : Array[(String, Json)] = [
    ("repo", "company/example"),
    ("repo", "riii111/example.git"),
    ("operation", "admin"),
    ("method", "delete"),
    ("extra", true),
    ("targets", []),
    ("targets", [{ "number": true, "head": a }]),
    ("targets", [{ "number": 1, "head": "abc" }]),
    ("targets", [{ "number": 1, "head": a }, { "number": 1, "head": b }]),
  ]
  for (key, value) in cases {
    let copy = fields.copy()
    copy[key] = value
    assert_true(
      refused(() => {
        let _ = parse_request(Json::object(copy))
      }),
      msg=key,
    )
  }
}

///|
test "stack must be complete, authorized and match all heads" {
  let req = parse_request(request_json())
  let good = stack_response(a, "riii111/example", false)
  assert_true(parse_snapshot(good.field("data"), req).targets == req.targets)
  for
    bad in [
      stack_response(a, "company/example", false),
      stack_response(other, "riii111/example", false),
      stack_response(a, "riii111/example", true),
    ] {
    assert_true(
      refused(() => {
        let _ = parse_snapshot(bad.field("data"), req)
      }),
    )
  }
  let incomplete : Json = {
    "repository": {
      "nameWithOwner": "riii111/example",
      "pullRequest": {
        "id": "pr2",
        "number": 2,
        "state": "OPEN",
        "headRefOid": b,
        "baseRepository": { "nameWithOwner": "riii111/example" },
      },
    },
  }
  assert_true(
    refused(() => {
      let _ = parse_snapshot(incomplete, req)
    }),
  )
}

///|
async test "changed stack stops before mutation" {
  let req = parse_request(request_json())
  let mut reads = 0
  let mut writes = 0
  let send = fn(op : Operation) -> Json {
    match op {
      Snapshot(_) => {
        reads += 1
        if reads == 1 {
          stack_response(a, "riii111/example", false)
        } else {
          stack_response(other, "riii111/example", false)
        }
      }
      _ => {
        writes += 1
        {}
      }
    }
  }
  let failed = try {
    let _ = execute(req, op => send(op))
    false
  } catch {
    Refused(_) => true
  }
  assert_true(failed)
  assert_eq(writes, 0)
}

///|
async test "submission fixes top head and preserves uncertain observation" {
  let req = parse_request(request_json())
  let mut writes = 0
  let mut sent_args : Array[String] = []
  let send = fn(op : Operation) -> Json raise Failure {
    match op {
      Snapshot(_) => stack_response(a, "riii111/example", false)
      Merge(request) => {
        writes += 1
        sent_args = gh_args(Merge(request))
        { "uuid": "request-id" }
      }
      Result(_, target) =>
        if target.number == 1 {
          result_response(target, other)
        } else {
          raise Refused("offline")
        }
      _ => abort("unexpected")
    }
  }
  let (result, matched) = execute(req, op => send(op))
  assert_false(matched)
  assert_eq(writes, 1)
  assert_true(sent_args.contains("repos/riii111/example/pulls/2/merge-async"))
  assert_true(sent_args.contains("sha=\{b}"))
  assert_true(sent_args.contains("bypass_rules=false"))
  assert_true(sent_args.contains("merge_method=squash"))
  assert_eq(result.field("request").field("uuid").text(), Some("request-id"))
  assert_eq(result.field("verification").text(), Some("failed: offline"))
  assert_true(result.field("note").text().unwrap().contains("Do not resend"))
}

///|
async test "auto merge uses exact head, stack and verifies every target" {
  let fields = match request_json() {
    Object(fields) => fields
    _ => abort("test")
  }
  fields["operation"] = "auto"
  let req = parse_request(Json::object(fields))
  let mut results = 0
  let mut sent_args : Array[String] = []
  let send = fn(op : Operation) -> Json {
    match op {
      Snapshot(_) => stack_response(a, "riii111/example", false)
      Auto(_, _) => {
        sent_args = gh_args(op)
        {
          "data": {
            "enablePullRequestAutoMerge": { "pullRequest": { "id": "pr2" } },
          },
        }
      }
      Result(_, target) => {
        results += 1
        result_response(target, target.head)
      }
      _ => abort("unexpected")
    }
  }
  let (result, matched) = execute(req, op => send(op))
  assert_true(matched)
  assert_eq(results, 2)
  assert_true(sent_args.contains("head=\{b}"))
  assert_true(sent_args.contains("stack=true"))
  assert_eq(
    result.field("request").field("status").text(),
    Some("auto_merge_requested"),
  )
}

///|
test "a non-stacked pull checks its base repository and exact head" {
  let fields = match request_json() {
    Object(fields) => fields
    _ => abort("test")
  }
  fields["targets"] = [{ "number": 1, "head": a }]
  let req = parse_request(Json::object(fields))
  let data : Json = {
    "repository": {
      "nameWithOwner": "riii111/example",
      "pullRequest": {
        "id": "pr1",
        "number": 1,
        "state": "OPEN",
        "headRefOid": a,
        "baseRepository": { "nameWithOwner": "riii111/example" },
        "stack": null,
        "stackEntry": null,
      },
    },
  }
  assert_false(parse_snapshot(data, req).stack)
}

///|
async test "changed head after submission is reported without losing the receipt" {
  let req = parse_request(request_json())
  let send = fn(op : Operation) -> Json {
    match op {
      Snapshot(_) => stack_response(a, "riii111/example", false)
      Merge(_) => { "uuid": "request-id" }
      Result(_, target) =>
        result_response(
          target,
          if target.number == 1 {
            other
          } else {
            target.head
          },
        )
      _ => abort("unexpected")
    }
  }
  let (result, matched) = execute(req, op => send(op))
  assert_false(matched)
  assert_eq(result.field("verification").text(), Some("failed: head changed"))
  assert_eq(result.field("request").field("uuid").text(), Some("request-id"))
}
