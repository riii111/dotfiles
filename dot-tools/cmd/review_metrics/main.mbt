///|
extern "C" fn exit(code : Int32) = "exit"

///|
async fn main {
  let code = run(@env.args().iter().drop(1).collect()) catch {
    error => {
      @stdio.stderr.write("review-metrics: \{error}\n")
      1
    }
  }
  exit(code)
}

///|
priv suberror Invalid {
  Invalid(String)
}

///|
fn Json::field(self : Json, key : String) -> Json {
  match self {
    Object(fields) => fields.get(key).unwrap_or(Json::null())
    _ => Json::null()
  }
}

///|
fn Json::text(self : Json) -> String? {
  match self {
    String(text) => Some(text)
    _ => None
  }
}

///|
fn required(value : Json, key : String) -> String raise Invalid {
  guard value.field(key).text() is Some(text) && !text.trim().is_empty() else {
    raise Invalid("\{key} must be a nonempty string")
  }
  text
}

///|
fn sha(value : String) -> Bool {
  value.length() == 40 &&
  value.iter().all(c => c.is_ascii_digit() || (c >= 'a' && c <= 'f'))
}

///|
fn validate_review(value : Json) -> Unit raise Invalid {
  ignore(required(value, "repo"))
  ignore(required(value, "manager"))
  ignore(required(value, "task"))
  ignore(required(value, "reviewer"))
  ignore(required(value, "source"))
  if !sha(required(value, "base")) || !sha(required(value, "head")) {
    raise Invalid("base and head must be full lowercase commit IDs")
  }
  match required(value, "verdict") {
    "lgtm" | "changes" | "pending" => ()
    _ => raise Invalid("verdict must be lgtm, changes, or pending")
  }
  match value.field("at") {
    Number(n, ..) if n > 0.0 && n == n.floor() => ()
    _ => raise Invalid("at must be a positive Unix timestamp in milliseconds")
  }
}

///|
async fn run(args : Array[String]) -> Int32 {
  guard args is [command] && (command == "record" || command == "capture") else {
    @stdio.stderr.write("usage: review-metrics record|capture < input.json\n")
    return 2
  }
  let input = @stdio.stdin.read_all().text()
  let value = @json.parse(input) catch {
    _ => raise Invalid("input is not JSON")
  }
  if value is Object(fields) && !fields.contains("at") {
    fields["at"] = Json::number(@env.now().to_double())
  }
  let home = @env.get_env_var("HOME").unwrap_or("")
  guard home != "" else { raise Invalid("HOME is not set") }
  let state = @env.get_env_var("XDG_STATE_HOME").unwrap_or(
    home + "/.local/state",
  )
  let dir = state + "/review-metrics"
  let path = dir + "/reviews.jsonl"
  @fs.mkdir(dir, recursive=true, allow_exist=true, permission=0o700)
  if command == "record" {
    validate_review(value)
    @fs.write_file(
      path,
      value.stringify() + "\n",
      create_mode=OpenOrCreate,
      append=true,
      permission=0o600,
    )
    @stdio.stdout.write("recorded\n")
  } else {
    @fs.write_file(
      path,
      "",
      create_mode=OpenOrCreate,
      append=true,
      permission=0o600,
    )
    let contents = @fs.read_file(path).text()
    let result = report(value, contents, None)
    @fs.write_file(
      dir + "/captures.jsonl",
      result.stringify() + "\n",
      create_mode=OpenOrCreate,
      append=true,
      permission=0o600,
    )
    @stdio.stdout.write(result.stringify() + "\n")
  }
  0
}

///|
async fn report(input : Json, contents : String, cwd : String?) -> Json {
  let repo = required(input, "repo")
  let manager = required(input, "manager")
  let task = required(input, "task")
  let pr = required(input, "pr")
  let head = required(input, "head")
  let source = required(input, "source")
  let history = required(input, "history")
  let prefix = "https://github.com/" + repo + "/pull/"
  if !pr.has_prefix(prefix) ||
    pr.length() == prefix.length() ||
    !pr[prefix.length():].iter().all(c => c.is_ascii_digit()) {
    raise Invalid("pr must be a GitHub PR URL in repo")
  }
  if history != "complete" && history != "partial" {
    raise Invalid("history must be complete or partial")
  }
  let at = match input.field("at") {
    Number(n, ..) if n > 0.0 && n == n.floor() => n
    _ => raise Invalid("at must be a positive Unix timestamp in milliseconds")
  }
  if !sha(head) {
    raise Invalid("head must be a full lowercase commit ID")
  }
  let reviews : Array[Json] = []
  for line in contents.split("\n") {
    if line.is_empty() {
      continue
    }
    let entry = @json.parse(line) catch {
      _ => raise Invalid("invalid review record")
    }
    validate_review(entry)
    if entry.field("repo").text() == Some(repo) &&
      entry.field("manager").text() == Some(manager) &&
      entry.field("task").text() == Some(task) {
      match entry.field("at") {
        Number(time, ..) if time <= at => reviews.push(entry)
        _ => ()
      }
    }
  }
  reviews.sort_by((a, b) => {
    let a = match a.field("at") {
      Number(n, ..) => n
      _ => 0.0
    }
    let b = match b.field("at") {
      Number(n, ..) => n
      _ => 0.0
    }
    a.compare(b)
  })
  let passing = reviews
    .iter()
    .filter(x => x.field("verdict").text() == Some("lgtm"))
    .collect()
  let first = if passing.is_empty() { None } else { Some(passing[0]) }
  let last = if passing.is_empty() {
    None
  } else {
    Some(passing[passing.length() - 1])
  }
  let ambiguous = reviews
    .iter()
    .zip(reviews.iter().drop(1))
    .any(pair => pair.0.field("at") == pair.1.field("at"))
  let observed_first : Json = if ambiguous {
    { "status": "incomplete_history" }
  } else {
    comparison(first, head, cwd)
  }
  let observed_last : Json = if ambiguous {
    { "status": "incomplete_history" }
  } else if first == last {
    observed_first
  } else {
    comparison(last, head, cwd)
  }
  let initial : Json = if history == "partial" {
    { "status": "incomplete_history" }
  } else {
    observed_first
  }
  let final_result : Json = if history == "partial" {
    { "status": "incomplete_history" }
  } else {
    observed_last
  }
  {
    "repo": Json::string(repo),
    "manager": Json::string(manager),
    "task": Json::string(task),
    "pr": Json::string(pr),
    "head": Json::string(head),
    "at": Json::number(at),
    "source": Json::string(source),
    "history": Json::string(history),
    "reviews": Json::array(reviews),
    "afterFirstPass": initial,
    "afterLastPass": final_result,
    "afterFirstObservedPass": observed_first,
    "afterLastObservedPass": observed_last,
  }
}

///|
async fn comparison(review : Json?, head : String, cwd : String?) -> Json {
  guard review is Some(review) else { return { "status": "missing_review" } }
  let reviewed = required(review, "head")
  let (status, _, _) = @process.collect_output(
    "git",
    ["merge-base", "--is-ancestor", reviewed, head],
    cwd?=cwd.map(x => x[:]),
  )
  if status != 0 {
    return {
      "status": "not_ancestor_or_missing",
      "reviewed": Json::string(reviewed),
    }
  }
  let (status, stdout, _) = @process.collect_output(
    "git",
    ["rev-list", "--reverse", "--topo-order", reviewed + ".." + head],
    cwd?=cwd.map(x => x[:]),
  )
  if status != 0 {
    return { "status": "git_error", "reviewed": Json::string(reviewed) }
  }
  let commits = stdout
    .text()
    .split("\n")
    .filter(x => !x.is_empty())
    .map(x => Json::string(x.to_owned()))
    .collect()
  {
    "status": "known",
    "reviewed": Json::string(reviewed),
    "commits": Json::array(commits),
  }
}
