///|
extern "C" fn exit(code : Int32) = "exit"

///|
priv suberror GuardError {
  GuardError(String)
}

///|
priv struct PR {
  base : String
  oid : String
}

///|
priv enum Lookup {
  NoPR
  Fallback
  Found(PR)
}

///|
async fn main {
  let args = @env.args()
  if args.length() != 3 {
    @stdio.stderr.write("pre-push: expected remote and URL\n")
    exit(1)
  }
  let input = @stdio.stdin.read_all().text()
  let result = check_input(args[1], args[2], input) catch {
    GuardError(message) => {
      @stdio.stderr.write("pre-push: \{message}\n")
      1
    }
    error => {
      @stdio.stderr.write("pre-push: \{error}\n")
      1
    }
  }
  exit(result)
}

///|
async fn check_input(remote : String, url : String, input : String) -> Int32 {
  for line in input.split("\n") {
    if line == "" {
      continue
    }
    let fields = line.split(" ").filter(part => part != "").collect()
    guard fields.length() == 4 else { raise GuardError("invalid push input") }
    let new = fields[1].to_owned()
    let remote_ref = fields[2]
    let old = fields[3].to_owned()
    guard remote_ref.strip_prefix("refs/heads/") is Some(branch) else {
      continue
    }
    if old.iter().all(c => c == '0') || new.iter().all(c => c == '0') {
      continue
    }
    check(remote, url, branch.to_owned(), old, new)
  }
  0
}

///|
fn github_repo(url : String) -> String? {
  let rest = if url.strip_prefix("https://github.com") is Some(rest) {
    rest
  } else if url.strip_prefix("ssh://git@github.com") is Some(rest) {
    rest
  } else if url.strip_prefix("git@github.com") is Some(rest) {
    rest
  } else {
    return None
  }
  let rest = if rest.strip_prefix("-") is Some(host_alias) {
    let end = match (host_alias.find("/"), host_alias.find(":")) {
      (Some(a), Some(b)) => if a < b { a } else { b }
      (Some(a), None) | (None, Some(a)) => a
      _ => return None
    }
    let host = host_alias[:end]
    if host == "" || !host.iter().all(c => valid_repo_char(c)) {
      return None
    }
    host_alias[end:]
  } else {
    rest
  }
  let rest = if rest.strip_prefix("/") is Some(path) {
    path
  } else if rest.strip_prefix(":") is Some(path) {
    path
  } else {
    return None
  }
  let repo = rest.strip_suffix(".git").unwrap_or(rest)
  let parts = repo.split("/").collect()
  if parts.length() != 2 || parts[0] == "" || parts[1] == "" {
    return None
  }
  if !repo.iter().all(c => c == '/' || valid_repo_char(c)) {
    return None
  }
  Some(repo.to_owned())
}

///|
fn valid_repo_char(c : Char) -> Bool {
  c.is_digit(36) || c == '-' || c == '_' || c == '.' || c >= '\u{80}'
}

///|
async fn command(cmd : String, args : Array[String]) -> (Int32, Bytes) {
  let (reader, writer) = @process.read_from_process()
  @async.with_task_group() <| group => {
    let child = group.spawn(() => {
      @process.run(
        cmd,
        args,
        stdin=@process.redirect_from_file("/dev/null"),
        stdout=writer,
        stderr=@process.redirect_to_file("/dev/null"),
        cancel_handler=@process.hard_cancel(),
      )
    })
    let output = group.spawn(() => {
      defer reader.close()
      reader.read_all().binary()
    })
    (child.wait(), output.wait())
  }
}

///|
async fn git(args : Array[String]) -> String {
  let (status, output) = command("git", args)
  if status != 0 {
    raise GuardError("git \{args.join(" ")} failed (\{status})")
  }
  @utf8.decode_lossy(output).trim().to_owned()
}

///|
async fn ancestor(commit : String, tip : String) -> Bool {
  let (status, _) = command("git", ["merge-base", "--is-ancestor", commit, tip])
  if status != 0 && status != 1 {
    raise GuardError("git merge-base failed (\{status})")
  }
  status == 0
}

///|
async fn lookup(url : String, branch : String, old : String) -> Lookup {
  guard github_repo(url) is Some(repo) else { return NoPR }
  let result = @async.with_timeout_opt(5000, () => {
    command("gh", [
      "pr", "list", "--repo", repo, "--head", branch, "--json", "baseRefName,baseRefOid,headRefOid,isCrossRepository",
    ])
  }) catch {
    _ => None
  }
  if result is Some((0, bytes)) {
    let parsed = @json.parse(@utf8.decode_lossy(bytes)) catch {
      _ => Json::null()
    }
    if parsed is Array(prs) {
      let mut same_repo = 0
      let matches : Array[PR] = []
      let mut invalid = false
      for p in prs {
        let fields = if p is Object(fields) {
          fields
        } else {
          invalid = true
          continue
        }
        match
          (
            fields.get("baseRefName"),
            fields.get("baseRefOid"),
            fields.get("headRefOid"),
            fields.get("isCrossRepository"),
          ) {
          (
            Some(String(base)),
            Some(String(oid)),
            Some(String(head)),
            Some(False),
          ) => {
            same_repo += 1
            if head == old {
              matches.push({ base, oid, })
            }
          }
          (Some(String(_)), Some(String(_)), Some(String(_)), Some(True)) => ()
          _ => invalid = true
        }
      }
      if !invalid {
        if same_repo == 0 {
          return NoPR
        }
        if matches.length() == 1 {
          return Found(matches[0])
        }
        return Fallback
      }
    }
  }
  @stdio.stderr.write(
    "pre-push: PR情報を取得できないためローカルの追跡ブランチで確認します。\n",
  )
  Fallback
}

///|
async fn comparison_base(tracking : String, pr : PR?, url : String) -> String {
  let (_, bytes) = command("git", ["rev-parse", "--verify", "--quiet", tracking])
  let local_tip = @utf8.decode_lossy(bytes).trim().to_owned()
  guard pr is Some(pr) else { return local_tip }
  let (status, _) = command("git", ["cat-file", "-e", pr.oid])
  if status != 0 {
    let fetched = @async.with_timeout_opt(15000, () => {
      command("git", [
        "fetch",
        "--no-write-fetch-head",
        "--no-tags",
        "--no-recurse-submodules",
        url,
        pr.oid,
      ])
    }) catch {
      _ => None
    }
    guard fetched is Some((0, _)) else {
      raise GuardError(
        "\{tracking} を取得してから再試行してください。",
      )
    }
  }
  if local_tip != "" && local_tip != pr.oid && ancestor(pr.oid, local_tip) {
    return local_tip
  }
  pr.oid
}

///|
async fn count(base : String, tip : String) -> Int32 {
  let (status, output) = command("git", [
    "diff", "--no-ext-diff", "--name-only", "-z", base, tip,
  ])
  if status != 0 {
    raise GuardError("git diff failed (\{status})")
  }
  output.iter().filter(b => b == b'\x00').count()
}

///|
async fn check(
  remote : String,
  url : String,
  branch : String,
  old : String,
  new : String,
) -> Unit {
  let lookup = lookup(url, branch, old)
  if lookup is NoPR {
    return
  }
  let prefix = "refs/remotes/\{remote}/"
  let pr = match lookup {
    Found(pr) => Some(pr)
    _ => None
  }
  let name = match pr {
    Some(pr) => pr.base
    None => {
      let (_, value) = command("git", ["symbolic-ref", "-q", prefix + "HEAD"])
      let default = @utf8.decode_lossy(value).trim().to_owned()
      let name = default.strip_prefix(prefix).unwrap_or(default[:]).to_owned()
      if name == "" {
        "main"
      } else {
        name
      }
    }
  }
  if name == branch {
    return
  }
  let base = comparison_base(prefix + name, pr, url)
  if base == "" {
    @stdio.stderr.write(
      "pre-push: \{prefix}\{name} がなく、\{branch} の比較を省略します。\n",
    )
    return
  }
  let merges = git([
    "rev-list",
    "--first-parent",
    "--merges",
    "--parents",
    new,
    "^" + old,
    "^" + base,
  ])
  for line in merges.split("\n") {
    let parents = line.split(" ").collect()
    if parents.length() < 3 {
      continue
    }
    let first = parents[1].to_owned()
    if first == old || !ancestor(first, base) {
      continue
    }
    for parent in parents.iter().drop(2) {
      if ancestor(old, parent.to_owned()) {
        raise GuardError(
          "\{branch}: \{name} が第一親です。元の作業ブランチに \{name} を取り込んでください。",
        )
      }
    }
  }
  let before = count(git(["merge-base", base, old]), old)
  let after = count(git(["merge-base", base, new]), new)
  if after >= before * 5 && after - before >= 50 {
    raise GuardError(
      "\{branch}: 変更ファイルが \{before} → \{after} 件に増えました。\{name} との差分を確認してください。",
    )
  }
}
