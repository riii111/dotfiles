///|
let good_body : String =
  #|close #12
  #|
  #|ログが長く失敗箇所を探しにくいため、成功テストの出力を省く
  #|
  #|- 失敗したテストだけを出力する
  #|- 既定の詳細度は変えない
  #|

///|
fn create_command(
  body : String,
  title~ : String = "ci: テストのログを減らす",
) -> String {
  "gh pr create --draft --title \"\{title}\" --body \"$(cat <<'EOF'\n\{body}EOF\n)\""
}

///|
async fn problems(
  event : Json,
  language~ : String? = Some("ja"),
) -> Array[String] {
  @pr_format.check(event, "/tmp", (_, _) => language)
}

///|
async fn denies(command : String, language~ : String? = Some("ja")) -> Bool {
  !problems({ "tool_input": { "command": command } }, language~).is_empty()
}

///|
async fn denies_mcp(
  operation : String,
  input : Json,
  language~ : String? = Some("ja"),
) -> Bool {
  !problems(
    { "tool_name": "mcp__github__" + operation, "tool_input": input },
    language~,
  ).is_empty()
}

///|
async test "an issue is referenced with a closing keyword" {
  assert_true(
    denies(create_command(good_body.replace(old="close #12", new="Refs #12"))),
  )
  assert_false(
    denies(create_command(good_body.replace(old="close #12", new="Close #12"))),
  )
  assert_false(
    denies(create_command(good_body.replace(old="close #12", new=""))),
  )
}

///|
async test "a conforming pull request and other commands pass" {
  assert_false(denies(create_command(good_body)))
  assert_false(denies("git status"))
  assert_false(denies("gh pr edit 1 --add-label bug"))
  assert_false(denies("gh pr create --draft --fill", language=None))
}

///|
async test "a body the command does not contain is denied" {
  assert_true(
    denies("gh pr create --title \"ci: 軽くする\" --body-file body.md"),
  )
  assert_true(
    denies("gh pr create --title \"ci: 軽くする\" --body \"$BODY\""),
  )
}

///|
async test "a heredoc passed to --body-file is read" {
  let event = (body : String) => {
    let event : Json = {
      "tool_input": {
        "command": "gh pr create --title \"ci: 軽くする\" --body-file - <<'EOF'\n\{body}EOF\n",
      },
    }
    event
  }
  assert_eq(problems(event(good_body)), [])
  assert_eq(problems(event(good_body + "- 補足（理由）\n")), [
    "カッコによる補足を使わない。補足は別の文にする",
  ])
}

///|
async test "an edit is checked when it sets the title or body" {
  assert_true(denies("gh pr edit 1 --title \"軽くする\""))
}

///|
async test "the command is found inside a chain" {
  let command = "git push -u origin HEAD && " +
    create_command(good_body + "- 補足（理由）\n")
  assert_true(denies(command))
}

///|
async test "the configured language is required and followed" {
  for language in [None, Some("fr")] {
    assert_true(denies(create_command(good_body), language~))
  }
  assert_true(denies(create_command(good_body, title="ci: trim test logs")))
  assert_true(denies(create_command(good_body), language=Some("en")))
  let english = "close #12\n\nThe log is noisy. Trimming it makes failures visible.\n"
  assert_false(
    denies(
      create_command(english, title="ci: trim test logs"),
      language=Some("en"),
    ),
  )
}

///|
async test "Japanese sentences end with a predicate and hold one clause" {
  for
    tail in [
      "省く。守る対象は保存期間とバケット名。", "省くので、集約すれば、確認は不要になる。",
    ] {
    assert_true(
      denies(create_command(good_body.replace(old="省く", new=tail))),
    )
  }
  assert_false(
    denies(
      create_command(
        good_body.replace(
          old="省く",
          new="省く。確認は不要になる。",
        ),
      ),
    ),
  )
}

///|
async test "a pull request through GitHub MCP is checked and must be a draft" {
  let good : Json = {
    "title": "ci: テストのログを減らす",
    "body": good_body,
    "draft": true,
  }
  assert_false(denies_mcp("create_pull_request", good))
  assert_true(
    denies_mcp("create_pull_request", {
      "title": "trim logs",
      "body": good_body,
      "draft": true,
    }),
  )
  assert_true(
    denies_mcp("create_pull_request", {
      "title": "ci: テストのログを減らす",
      "body": good_body + "- 3\n- 4\n",
      "draft": true,
    }),
  )
  assert_true(
    denies_mcp("create_pull_request", {
      "title": "ci: テストのログを減らす",
      "body": good_body,
    }),
  )
  assert_true(
    denies_mcp("create_pull_request", {
      "title": "ci: テストのログを減らす",
      "body": good_body,
      "draft": false,
    }),
  )
}

///|
async test "a GitHub MCP edit is checked only for what it changes" {
  assert_false(
    denies_mcp("update_pull_request", { "pullNumber": 3 }, language=None),
  )
  assert_false(
    denies_mcp("update_pull_request", { "title": "fix: 失敗を出力する" }),
  )
  assert_true(denies_mcp("update_pull_request", { "title": "Update things" }))
  assert_false(
    denies_mcp("pull_request_read", { "title": "anything", "body": "x" }),
  )
}

///|
/// Whether a problem of `body` contains `key`, which tells the rule apart without fixing its wording.
fn has_problem(body : String, key : String) -> Bool {
  @pr_format.check_body(body).iter().any(problem => problem.contains(key))
}

///|
test "each rule names its problem" {
  let cases : Array[(String, String)] = [
    ("- 句点で終わる。", "句点"),
    ("- [ ] 確認する", "チェックリスト"),
    ("補足(理由)を書く", "カッコ"),
    ("org/repo#12 を参照する", "番号を文中に"),
    ("https://github.com/o/r/pull/3 を見る", "番号を文中に"),
    ("日本語 English 混在", "スペース"),
    ("Generated with [Claude Code](https://claude.ai/code)", "署名"),
  ]
  for case in cases {
    let (body, key) = case
    assert_true(has_problem(body, key), msg=body)
  }
  for
    body in [
      "`code（x）` を使う", "[リンク](https://example.com/a_b) を貼る",
      "x#12", "issue#5", "```\nコード（中）\n```",
    ] {
    assert_eq(@pr_format.check_body(body), [])
  }
}

///|
test "titles follow Conventional Commits" {
  for
    title in [
      "feat(scope): 追加する", "fix!: 直す", "fix(x)!: 直す", "revert: 戻す",
    ] {
    assert_eq(@pr_format.check_title(title), [])
  }
  for
    title in [
      "trim logs", "feat(sc ope): x", "fix: ", "fixup: x", "feat(): 空", "feat:x",
      "fix:  空白",
    ] {
    assert_true(!@pr_format.check_title(title).is_empty())
  }
}

///|
test "references and bullets use Python's Unicode word and digit classes" {
  for body in ["#12™ を見る", "#12\u{FE0F} を見る", "#١ を見る"] {
    assert_true(has_problem(body, "番号を文中に"), msg=body)
  }
  assert_true(has_problem("١. one\n٢. two\n٣. three\n٤. four", "4個"))
}

///|
/// Returns the folder whose language the check reads for `event`, with the session in `/work/session`.
async fn language_folder(event : Json, home : String) -> String {
  let folder = Ref("")
  let _ = @pr_format.check(
    event,
    "/work/session",
    (path, _) => {
      folder.val = path
      Some("ja")
    },
    home~,
  )
  folder.val
}

///|
fn pr_event(prefix : String, args : String) -> Json {
  {
    "tool_input": {
      "command": prefix +
      "gh pr " +
      args +
      " --title \"ci: 軽くする\" --body \"$(cat <<'EOF'\n--repo other/repo\nEOF\n)\"",
    },
  }
}

///|
async test "the language is read from the pull request's repository" {
  let home = @fs.realpath(@fs.tmpdir(prefix="pr-format-"))
  let checkout = home + "/ghq/github.com/acme/app"
  @fs.mkdir(checkout, recursive=true)
  let session = "/work/session"
  let command = (text : String) => {
    let event : Json = { "tool_input": { "command": text } }
    event
  }
  let cases : Array[(Json, String)] = [
    (pr_event("", "create"), session),
    (pr_event("", "create --repo acme/missing"), home),
    // Text in the body or in a later command names no repository.
    (
      command(
        "gh pr create --body \"$(cat <<'EOF'\nDescription\nEOF\n)\" --repo acme/app --title \"fix: 直す\"",
      ),
      checkout,
    ),
    (
      command(
        "gh pr create --body 'Use --repo acme/other here' --repo acme/app --title 'fix: 直す'",
      ),
      checkout,
    ),
    (
      command(
        "gh pr create --body 'Explain <<EOF'\\\n --repo acme/app --title 'fix: 直す'",
      ),
      checkout,
    ),
    (
      command(
        "gh pr create --title 'fix: 直す' && gh repo view --repo acme/app",
      ),
      session,
    ),
    (
      command(
        "gh pr create --title 'fix: 直す'\ngh repo view --repo acme/app",
      ),
      session,
    ),
    // A `cd` before gh moves the folder, unless it runs in a subshell, a pipeline or the background.
    (pr_event("cd ~/ghq/github.com/acme/app && ", "create"), checkout),
    (pr_event("cd /srv && cd app; ", "create"), "/srv/app"),
    (pr_event("cd /srv\ncd app\n", "create"), "/srv/app"),
    (pr_event("cd -LP -- /srv/app; ", "create"), "/srv/app"),
    (pr_event("cd /srv && ", "create --repo acme/app"), checkout),
    (pr_event("cd /srv && (cd /other && make) && ", "create"), "/srv"),
    (pr_event("cd /other | cat; ", "create"), session),
    (pr_event("cd /other & ", "create"), session),
  ]
  for
    args in [
      "create --repo acme/app", "create -R acme/app", "create --repo=acme/app", "create -Racme/app",
      "create --repo 'https://github.com/acme/app.git'", "edit 3 --repo github.com/acme/app",
      "edit https://github.com/acme/app/pull/3",
    ] {
    cases.push((pr_event("", args), checkout))
  }
  for case in cases {
    let (event, expected) = case
    assert_eq(language_folder(event, home), expected, msg=event.stringify())
  }
  let mcp_create = (owner : String, repo : String) => {
    let event : Json = {
      "tool_name": "mcp__github__create_pull_request",
      "tool_input": {
        "owner": owner,
        "repo": repo,
        "title": "ci: 軽くする",
      },
    }
    event
  }
  assert_eq(language_folder(mcp_create("acme", "app"), home), checkout)
  assert_eq(language_folder(mcp_create("acme", "missing"), home), home)
  // Both identities would reach this folder through the checkout path, so it is created to show that neither is probed.
  @fs.mkdir(home + "/ghq/elsewhere")
  for identity in [("..", "elsewhere"), ("acme", "../../elsewhere")] {
    let (owner, repo) = identity
    assert_eq(
      language_folder(mcp_create(owner, repo), home),
      session,
      msg="\{owner}/\{repo}",
    )
  }
  @fs.rmdir(home, recursive=true)
}

///|
async test "repository and owner keys override the default language" {
  let event : Json = {
    "tool_name": "mcp__github__update_pull_request",
    "tool_input": {
      "owner": "acme",
      "repo": "app",
      "pullNumber": 3,
      "title": "ci: 軽くする",
    },
  }
  let passes = (config : Array[(String, String)]) => {
    let config = Map::from_array(config)
    @pr_format.check(event, "/tmp", (_, key) => config.get(key)).is_empty()
  }
  assert_true(passes([("pr.language", "en"), ("pr.acme.language", "ja")]))
  assert_false(passes([("pr.language", "ja"), ("pr.acme.language", "en")]))
  assert_true(
    passes([("pr.acme.language", "en"), ("pr.acme/app.language", "ja")]),
  )
  assert_true(passes([("pr.acme/other.language", "en"), ("pr.language", "ja")]))
}

///|
async test "preflight and create resolve the same language and body requirements" {
  let english = "close #12\n\nTrim the logs to make failures visible.\n"
  for
    pair in [
      ("ja", good_body, "ci: テストのログを減らす"),
      ("en", english, "ci: trim test logs"),
    ] {
    let (language, body, title) = pair
    let event : Json = {
      "tool_input": {
        "command": "gh pr create --repo acme/app --draft --title \"\{title}\" --body \"$(cat <<'EOF'\n\{body}EOF\n)\"",
      },
    }
    let config : async (String, String) -> String? = (_, key) => {
      if key == "pr.acme/app.language" {
        Some(language)
      } else {
        None
      }
    }
    let result = @pr_format.preflight(event, "/tmp", config, home="/tmp")
    assert_true(
      result is { "status": "ok", "language": String(found), .. } &&
      found == language,
    )
    assert_eq(@pr_format.check(event, "/tmp", config, home="/tmp"), [])
    let file_event : Json = {
      "tool_input": {
        "command": "gh pr create --repo acme/app --title \"\{title}\" --body-file body.md",
      },
    }
    assert_true(
      !@pr_format.check(file_event, "/tmp", config, home="/tmp").is_empty(),
    )
  }
  let event : Json = { "tool_input": { "command": "gh pr create" } }
  for value in [None, Some("fr")] {
    let result = @pr_format.preflight(event, "/tmp", (_, _) => value)
    assert_true(result is { "status": "unset", .. })
  }
}

///|
async test "preflight reference guidance agrees with the creation check" {
  let event : Json = { "tool_input": { "command": "gh pr create --draft" } }
  let guidance = @pr_format.preflight(event, "/tmp", (_, _) => Some("en"))
  assert_true(
    guidance is { "references": String(text), .. } &&
    text.contains("Close #N") &&
    text.contains("Refs"),
  )
  for
    body in [
      "Close #12\n\nTrim logs to make failures visible.\n", "Trim logs to make failures visible.\n",
    ] {
    assert_false(
      denies(create_command(body, title="ci: trim logs"), language=Some("en")),
    )
  }
  for
    body in [
      "Refs #12\n\nTrim logs to make failures visible.\n", "See https://github.com/acme/app/pull/12 for context.\n",
    ] {
    assert_true(
      denies(create_command(body, title="ci: trim logs"), language=Some("en")),
    )
  }
}
