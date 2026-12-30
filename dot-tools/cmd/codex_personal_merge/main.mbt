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
async fn execute(
  request : Request,
  send : async (Operation) -> Json raise Failure,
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
  let observed : Array[Json] = []
  let verification = try {
    let mut matched = true
    let mut auto_confirmed = true
    for target in before.targets {
      let repo = send(Result(request, target)).field("data").field("repository")
      check_repo(repo, request.repo)
      let item = repo.field("pullRequest")
      check_repo(item.field("baseRepository"), request.repo)
      if number(item, "number") != target.number {
        raise Refused("target repository changed")
      }
      let head = text(item, "headRefOid")
      let state = text(item, "state")
      let auto_merge = item.field("autoMergeRequest")
      if request.operation == "auto" &&
        state != "MERGED" &&
        auto_merge.field("mergeMethod").text() !=
        Some(request.merge_method.to_upper()) {
        auto_confirmed = false
      }
      observed.push({
        "number": target.number,
        "head": head,
        "state": state,
        "auto_merge": auto_merge,
      })
      if head != target.head {
        matched = false
      }
    }
    if !matched {
      "failed: head changed"
    } else if !auto_confirmed {
      "failed: auto-merge not confirmed"
    } else {
      "matched"
    }
  } catch {
    Refused(message) => "failed: \{message}"
  }
  let result : Json = {
    "request": outcome,
    "targets": before.targets.map(target_json),
    "observed": observed,
    "verification": verification,
    "note": "Submission is not completion. Do not resend; inspect GitHub. Lower stack heads are not atomically fixed.",
  }
  (result, verification == "matched")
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
    let (result, matched) = execute(request, gh_send)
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
