///|
async fn git(cwd : String, args : Array[String]) -> String {
  let (status, stdout, stderr) = @process.collect_output(
    "git",
    args,
    cwd=cwd[:],
    extra_env={
      "GIT_CONFIG_GLOBAL": "/dev/null",
      "GIT_CONFIG_NOSYSTEM": "1",
      "GIT_AUTHOR_NAME": "test",
      "GIT_AUTHOR_EMAIL": "test@example.com",
      "GIT_COMMITTER_NAME": "test",
      "GIT_COMMITTER_EMAIL": "test@example.com",
    },
  )
  assert_eq(status, 0, msg=stderr.text())
  stdout.text().trim().to_owned()
}

///|
fn review(head : String, at : Double, verdict : String) -> Json {
  {
    "repo": "owner/repo",
    "manager": "plan-a",
    "task": "1",
    "reviewer": "reviewer",
    "source": "test",
    "base": Json::string(head),
    "head": Json::string(head),
    "at": Json::number(at),
    "verdict": Json::string(verdict),
  }
}

///|
fn capture(head : String, history : String) -> Json {
  {
    "repo": "owner/repo",
    "manager": "plan-a",
    "task": "1",
    "pr": "https://github.com/owner/repo/pull/1",
    "head": Json::string(head),
    "history": Json::string(history),
    "source": "test",
    "at": 10,
  }
}

///|
async test "captures both review intervals and keeps missing history distinct" {
  let root = @fs.realpath(@fs.tmpdir(prefix="review-metrics-"))
  ignore(git(root, ["init", "-q", "-b", "main"]))
  ignore(git(root, ["commit", "-q", "--allow-empty", "-m", "one"]))
  let first = git(root, ["rev-parse", "HEAD"])
  ignore(git(root, ["commit", "-q", "--allow-empty", "-m", "two"]))
  let second = git(root, ["rev-parse", "HEAD"])
  ignore(git(root, ["commit", "-q", "--allow-empty", "-m", "three"]))
  let third = git(root, ["rev-parse", "HEAD"])
  let records = review(first, 1.0, "lgtm").stringify() +
    "\n" +
    review(second, 2.0, "lgtm").stringify()
  let result = report(capture(third, "complete"), records, Some(root))
  assert_eq(
    result.field("afterFirstPass").field("commits"),
    Json::array([Json::string(second), Json::string(third)]),
  )
  assert_eq(
    result.field("afterLastPass").field("commits"),
    Json::array([Json::string(third)]),
  )
  let unchanged = report(capture(second, "complete"), records, Some(root))
  assert_eq(unchanged.field("afterLastPass").field("commits"), Json::array([]))
  let partial = report(capture(third, "partial"), records, Some(root))
  assert_eq(
    partial.field("afterFirstPass").field("status").text(),
    Some("incomplete_history"),
  )
  assert_eq(
    partial.field("afterLastObservedPass").field("commits"),
    Json::array([Json::string(third)]),
  )
  let other = review(third, 3.0, "changes")
  if other is Object(fields) {
    fields["manager"] = Json::string("plan-b")
  }
  let other_capture = capture(third, "complete")
  if other_capture is Object(fields) {
    fields["manager"] = Json::string("plan-b")
  }
  let separate = report(
    other_capture,
    records + "\n" + other.stringify(),
    Some(root),
  )
  assert_eq(
    separate.field("afterFirstPass").field("status").text(),
    Some("missing_review"),
  )
  assert_eq(separate.field("reviews"), Json::array([other]))
  let missing = report(capture(third, "complete"), "", Some(root))
  assert_eq(
    missing.field("afterLastPass").field("status").text(),
    Some("missing_review"),
  )
  ignore(git(root, ["checkout", "-q", "--orphan", "rebased"]))
  ignore(git(root, ["commit", "-q", "--allow-empty", "-m", "rebased"]))
  let rebased = git(root, ["rev-parse", "HEAD"])
  let result = report(capture(rebased, "complete"), records, Some(root))
  assert_eq(
    result.field("afterLastPass").field("status").text(),
    Some("not_ancestor_or_missing"),
  )
  @fs.rmdir(root, recursive=true)
}
