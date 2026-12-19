///|
fn is_pr_url(line : String) -> Bool {
  guard line.split("/").collect()
    is ["https:", "", "github.com", owner, repo, "pull", number] else {
    return false
  }
  for name in [owner, repo] {
    guard !name.is_empty() &&
      name.iter().all(c => c is ('.' | '-') || @text.is_word_char(c)) else {
      return false
    }
  }
  number.get_char(0) is Some('1'..<='9') && number.iter().all(@text.is_decimal)
}

///|
fn created_pr(event : Json) -> String? {
  guard event
    is {
      "tool_input": { "command": String(command), .. },
      "tool_response": String(output),
      ..
    } else {
    return None
  }
  guard @shell.split_on_whitespace(command) is ["gh", "pr", "create", ..] else {
    return None
  }
  let words = @shell.split_words(command, punctuation=";&|", comments=true) catch {
    _ => return None
  }
  for word in words {
    if word is ("--dry-run" | "--web" | "-w") ||
      (!word.is_empty() && word.iter().all(c => c is (';' | '&' | '|'))) {
      return None
    }
  }
  // gh can print its event-listen hint on either side of the URL.
  let mut url = None
  for line in @text.split_lines(@text.strip(output)) {
    if is_pr_url(line) {
      guard url is None else { return None }
      url = Some(line)
    } else if line != "" &&
      !line.has_prefix("hint:") &&
      !line.has_prefix("    gh event listen ") &&
      !line.has_prefix("  - ") {
      return None
    }
  }
  url
}

///|
async fn watch_created_pr(event : Json) -> Json? {
  guard created_pr(event) is Some(url) else { return None }
  let cli = @env.get_env_var("HOME").unwrap_or("") + "/.local/bin/harnexus-crew"
  let extra_env = Map([])
  if @env.get_env_var("CODEX_THREAD_ID").unwrap_or("") == "" &&
    event is { "session_id": String(id), .. } &&
    id != "" {
    extra_env["CODEX_THREAD_ID"] = id
  }
  fn failed(detail : String) -> Json? {
    Some({
      "systemMessage": Json::string(
        "\{url} の監視登録を確認できませんでした: \{detail}",
      ),
    })
  }

  let (status, stdout, stderr) = @process.collect_output(
    cli,
    ["watch", "--link", url],
    extra_env~,
  ) catch {
    e => return failed(e.to_string())
  }
  if status != 0 {
    let detail = stderr.text()
    return failed(
      if detail == "" {
        "harnexus-crew exit \{status}"
      } else {
        detail
      },
    )
  }
  let result = stdout.json() catch { _ => return failed("invalid JSON") }
  match result {
    { "warning": String(warning), .. } if warning != "" =>
      Some({ "systemMessage": Json::string(warning) })
    Object(_) => None
    _ => failed("expected a JSON object")
  }
}
