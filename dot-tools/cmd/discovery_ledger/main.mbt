///|
extern "C" fn exit(code : Int32) = "exit"

///|
let usage =
  #|discovery-ledger --ledger PATH show | put | propose [--with-status] --week YYYY-Www [ID...]
  #|put replaces one candidate from stdin. Preserve decision and cost fields from show.
  #|{"id":"a","category":"product","hypothesis":"cause","falsification":"counterexample","origin":"logs","check":"unknown","assessment":"initial","evidence":[{"occurrence":"event","source":"local:link"}]}
  #|category: product (default) or harness. origin: logs or owner. check: unknown, duplicate, resolved, rejected or clear.
  #|propose accepts cleared candidates with two independent occurrences (owner: one), up to three IDs per category per ISO week. Only changed assessments are returned.
  #|--with-status reads a workflow map on stdin and returns {status, proposals}. Omitted workflows keep their previous state.
  #|If records cannot be fetched, keep the workflow ID and set operation to unavailable with a local source for the failed check.
  #|{"patrol":{"revision":"v1-configured","operation":"ran-no-advice","assessment":"pending","source":"local:run-42"}}
  #|Use stable IDs and state keys. Only revision, operation or assessment changes trigger a report.

///|
async fn save(path : String, data : Json) -> Unit {
  if path.rev_find("/") is Some(i) && i > 0 {
    @fs.mkdir(path[:i], recursive=true, allow_exist=true, permission=0o700)
  }
  let tmp = path + ".tmp-" + @env.now().to_string()
  let file = @fs.open(
    tmp,
    mode=WriteOnly,
    create_mode=CreateNew,
    permission=0o600,
  )
  defer file.close()
  let mut saved = false
  defer (if !saved { @fs.remove(tmp) })
  file.write(data.stringify() + "\n")
  @fs.rename(tmp, path, replace=true)
  saved = true
}

///|
async fn run(path : String, args : ArrayView[String], input : String) -> String {
  let data : Json = if @fs.exists(path) {
    @json.parse(@fs.read_file(path).text())
  } else {
    { "candidates": Json::empty_object(), "weeks": Json::empty_object() }
  }
  let ledger = load(data)
  let output = match args {
    ["show"] => return ToJson::to_json(ledger).stringify()
    ["put"] => {
      ledger.put(@json.parse(input))
      ""
    }
    ["propose", "--week", week, .. ids] =>
      ledger.propose(week, ids.to_owned()).stringify()
    ["propose", "--with-status", "--week", week, .. ids] => {
      let status = ledger.status_changes(@json.parse(input))
      let proposals = ledger.propose(week, ids.to_owned())
      let result : Json = { "status": status, "proposals": proposals }
      result.stringify()
    }
    _ => raise Invalid(usage)
  }
  save(path, ToJson::to_json(ledger))
  output
}

///|
async fn main {
  let args = @env.args().iter().drop(1).collect()
  if args is ["--help"] {
    @stdio.stdout.write(usage + "\n")
    return
  }
  guard args is ["--ledger", path, .. command] && !path.is_empty() else {
    @stdio.stderr.write(usage + "\n")
    exit(2)
    return
  }
  let input = if command is ["put"] ||
    command is ["propose", "--with-status", ..] {
    @stdio.stdin.read_all().text()
  } else {
    ""
  }
  let result = run(path, command, input) catch {
    err => {
      @stdio.stderr.write("discovery-ledger: \{err}\n")
      exit(2)
      return
    }
  }
  if !result.is_empty() {
    @stdio.stdout.write(result + "\n")
  }
}
