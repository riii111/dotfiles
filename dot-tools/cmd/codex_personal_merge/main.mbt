///|
extern "C" fn exit(code : Int32) = "exit"

///|
let query : String =
  #|query($repo:String!, $number:Int!) {
  #|  repository(owner:"riii111", name:$repo) {
  #|    nameWithOwner
  #|    pullRequest(number:$number) {
  #|      id number state headRefOid baseRepository { nameWithOwner }
  #|      stackEntry { position }
  #|      stack { id size entries(first:100) {
  #|        totalCount pageInfo { hasNextPage }
  #|        nodes { position pullRequest { number state headRefOid baseRepository { nameWithOwner } } }
  #|      } }
  #|    }
  #|  }
  #|}

///|
let auto_query : String =
  #|mutation($id:ID!, $head:GitObjectID!, $method:PullRequestMergeMethod!, $stack:Boolean!) {
  #|  enablePullRequestAutoMerge(input:{pullRequestId:$id, expectedHeadOid:$head, mergeMethod:$method, includeStack:$stack}) {
  #|    pullRequest { id }
  #|  }
  #|}

///|
let result_query : String =
  #|query($repo:String!, $number:Int!) {
  #|  repository(owner:"riii111", name:$repo) {
  #|    nameWithOwner pullRequest(number:$number) {
  #|      number state headRefOid baseRepository { nameWithOwner }
  #|      autoMergeRequest { mergeMethod }
  #|    }
  #|  }
  #|}

///|
priv enum Operation {
  Snapshot(Request)
  Auto(Request, Snapshot)
  Merge(Request)
  Result(Request, Target)
}

///|
fn gh_args(operation : Operation) -> Array[String] {
  let args = ["api", "--hostname", "github.com"]
  match operation {
    Snapshot(request) | Result(request, _) => {
      let top = match operation {
        Snapshot(_) => request.targets[request.targets.length() - 1]
        Result(_, target) => target
        _ => abort("unreachable")
      }
      let q = match operation {
        Snapshot(_) => query
        _ => result_query
      }
      args.push("graphql")
      args.push("-f")
      args.push("query=\{q}")
      args.push("-f")
      args.push("repo=\{request.name}")
      args.push("-F")
      args.push("number=\{top.number}")
    }
    Auto(request, snapshot) => {
      let top = request.targets[request.targets.length() - 1]
      args.push("graphql")
      args.push("-f")
      args.push("query=\{auto_query}")
      args.push("-f")
      args.push("id=\{snapshot.id}")
      args.push("-f")
      args.push("head=\{top.head}")
      args.push("-f")
      args.push("method=\{request.merge_method.to_upper()}")
      args.push("-F")
      args.push("stack=\{snapshot.stack}")
    }
    Merge(request) => {
      let top = request.targets[request.targets.length() - 1]
      args.push("-X")
      args.push("PUT")
      args.push("repos/\{request.repo}/pulls/\{top.number}/merge-async")
      args.push("-f")
      args.push("sha=\{top.head}")
      args.push("-f")
      args.push("merge_method=\{request.merge_method}")
      args.push("-f")
      args.push("merge_action=default")
      args.push("-F")
      let bypass = request.operation == "admin"
      args.push("bypass_rules=\{bypass}")
    }
  }
  args
}

///|
async fn gh_send(operation : Operation) -> Json raise Failure {
  let outcome = @async.with_timeout_opt(30000, () => {
    @process.collect_output("@gh@", gh_args(operation))
  }) catch {
    _ => raise Refused("GitHub request failed; result may be unknown")
  }
  guard outcome is Some((status, stdout, _)) && status == 0 else {
    raise Refused("GitHub request failed; result may be unknown")
  }
  let data = @json.parse(@utf8.decode_lossy(stdout.binary())) catch {
    _ => raise Refused("GitHub returned an invalid response")
  }
  guard data is Object(_) &&
    (data.field("errors") is Null || data.field("errors") is Array([])) else {
    raise Refused("GitHub returned an error")
  }
  data
}

///|
fn target_json(target : Target) -> Json {
  { "number": target.number, "head": target.head }
}

///|
priv struct Observation {
  target : Target
  mut status : String
  mut observed : Json
  mut error : String?
}

///|
async fn observe(
  request : Request,
  observations : Array[Observation],
  send : async (Operation) -> Json raise Failure,
  pause : async () -> Unit,
) -> Unit {
  for round in 0..<10 {
    for entry in observations {
      if entry.status != "pending" {
        continue
      }
      try {
        let repo = send(Result(request, entry.target))
          .field("data")
          .field("repository")
        check_repo(repo, request.repo)
        let item = repo.field("pullRequest")
        check_repo(item.field("baseRepository"), request.repo)
        if number(item, "number") != entry.target.number {
          raise Refused("target repository changed")
        }
        let head = text(item, "headRefOid")
        let state = text(item, "state")
        let auto_merge = item.field("autoMergeRequest")
        entry.observed = {
          "head": head,
          "state": state,
          "auto_merge": auto_merge,
        }
        entry.status = if head != entry.target.head {
          "head_changed"
        } else if state == "MERGED" {
          "merged"
        } else if state == "OPEN" &&
          request.operation == "auto" &&
          auto_merge.field("mergeMethod").text() ==
          Some(request.merge_method.to_upper()) {
          "reserved"
        } else if state == "OPEN" {
          "pending"
        } else {
          "unconfirmed"
        }
      } catch {
        Refused(message) => {
          entry.status = "unconfirmed"
          entry.error = Some(message)
        }
      }
    }
    if !observations.iter().any(entry => entry.status == "pending") {
      return
    }
    if round < 9 {
      pause()
    }
  }
}

///|
async fn execute(
  request : Request,
  send : async (Operation) -> Json raise Failure,
  pause : async () -> Unit,
) -> (Json, Bool) raise Failure {
  let before = parse_snapshot(send(Snapshot(request)).field("data"), request)
  if parse_snapshot(send(Snapshot(request)).field("data"), request) != before {
    raise Refused("target changed before submission")
  }
  let outcome : Json = if request.operation == "auto" {
    let data = send(Auto(request, before)).field("data")
    if text(data.field("enablePullRequestAutoMerge").field("pullRequest"), "id") !=
      before.id {
      raise Refused("auto-merge result is unknown")
    }
    { "status": "auto_merge_requested" }
  } else {
    send(Merge(request))
  }
  let observations = before.targets.map(target => {
    target,
    status: "pending",
    observed: Json::null(),
    error: None,
  })
  let _ = @async.with_timeout_opt(10000, () => {
    observe(request, observations, send, pause)
  }) catch {
    _ => raise Refused("observation failed")
  }
  for entry in observations {
    if entry.status == "pending" {
      entry.status = "timed_out"
    }
  }
  let complete = observations.iter().all(entry => entry.status == "merged")
  let observed : Array[Json] = observations.map(entry => {
    "number": entry.target.number,
    "expected_head": entry.target.head,
    "status": entry.status,
    "observation": entry.observed,
    "error": match entry.error {
      Some(message) => Json::string(message)
      None => Json::null()
    },
  })
  let remaining = observations
    .filter(entry => entry.status != "merged")
    .map(entry => target_json(entry.target))
  let result : Json = {
    "request": outcome,
    "targets": before.targets.map(target_json),
    "observed": observed,
    "completion": if complete {
      "complete"
    } else {
      "incomplete"
    },
    "remaining": remaining,
    "note": if complete {
      "Lower stack heads are not atomically fixed."
    } else {
      "Do not resend; inspect remaining pull requests. Lower stack heads are not atomically fixed."
    },
  }
  (result, complete)
}

///|
async fn main {
  if @env.args().length() != 1 {
    @stdio.stderr.write(
      "refused or result unknown: pass one JSON request on standard input\n",
    )
    exit(1)
  }
  let status = try {
    let input = @stdio.stdin.read_all().text()
    let value = @json.parse(input, preserve_number_repr=true) catch {
      _ => raise Refused("invalid JSON")
    }
    let request = parse_request(value)
    let (result, matched) = execute(request, gh_send, () => @async.sleep(1000))
    @stdio.stdout.write(result.stringify() + "\n")
    if matched {
      0
    } else {
      2
    }
  } catch {
    Refused(message) => {
      @stdio.stderr.write("refused or result unknown: \{message}\n")
      1
    }
    _ => {
      @stdio.stderr.write("refused or result unknown: input or output failed\n")
      1
    }
  }
  exit(status)
}
