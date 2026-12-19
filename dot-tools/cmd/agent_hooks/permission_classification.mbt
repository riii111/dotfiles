///|
fn denial_cause(reason : Json) -> String {
  guard reason is String(reason) && !reason.is_empty() else { return "unknown" }
  if reason.has_prefix("Classifier unavailable") {
    "classifier unavailable"
  } else if reason.has_prefix("Auto mode could not evaluate") {
    "no verdict"
  } else if reason.split_once("[") is Some((_, rest)) &&
    rest.split_once("]") is Some((rule, _)) &&
    !rule.is_empty() {
    "rule"
  } else {
    "other"
  }
}

///|
// Keep in sync with agents-retro's known_heads.
let known_heads : Array[String] = [
  "git add", "git branch", "git checkout", "git commit", "git diff", "git fetch",
  "git log", "git merge", "git pull", "git push", "git rebase", "git restore", "git show",
  "git status", "git switch", "git worktree", "gh api", "gh issue", "gh pr", "gh repo",
  "gh run", "bun install", "bun run", "bun test", "npm ci", "npm install", "npm run",
  "npm test", "cargo build", "cargo check", "cargo clippy", "cargo fmt", "cargo run",
  "cargo test", "go build", "go run", "go test", "nix build", "nix develop", "nix run",
  "uv run", "uv sync",
]

///|
fn literal_path(word : String) -> Bool {
  !word.has_prefix("-") &&
  word
  .iter()
  .all(c => {
    c.is_ascii_alphabetic() ||
    c.is_ascii_digit() ||
    c is ('/' | '.' | '_' | '-')
  })
}

///|
fn command_head(words : Array[String]) -> String {
  let mut i = 0
  let mut env_options = false
  let mut in_env = false
  while i < words.length() {
    let word = words[i]
    // Expansions can span multiple words or change how many operands env consumes.
    if word.contains("$") || word.contains("`") || word.contains("{") {
      return "unknown"
    }
    if @shell.assignment(word) is Some(_) {
      env_options = false
    } else if !in_env && literal_path(word) && @shell.basename(word) == "env" {
      in_env = true
      env_options = true
    } else if env_options && word.has_prefix("-") {
      match word {
        "-i" | "--ignore-environment" => ()
        "--" => env_options = false
        "-u" | "--unset" | "-C" | "--chdir" => {
          i += 1
          guard words.get(i) is Some(value) && literal_path(value) else {
            return "unknown"
          }
        }
        _ => return "unknown"
      }
    } else {
      guard literal_path(word) else { return "unknown" }
      let name = @shell.basename(word)
      guard !name.is_empty() && name.length() <= 32 && !name.has_prefix("-") else {
        return "unknown"
      }
      let next = if name == "git" &&
        words.get(i + 1) == Some("-C") &&
        words.get(i + 2) is Some(path) &&
        literal_path(path) {
        i + 3
      } else {
        i + 1
      }
      if words.get(next) is Some(arg) {
        let head = name + " " + arg
        if known_heads.contains(head) {
          return head
        }
      }
      return name
    }
    i += 1
  }
  "unknown"
}

///|
fn classify_command(command : String) -> (String, String) {
  // shlex removes quotes and escapes, which would turn 'A=x' into an assignment
  // and expose the next argument as a command. Mask them before tokenization.
  let syntax = StringBuilder()
  let mut quote : Char? = None
  let mut escaped = false
  let mut substitution = false
  let mut dollar = false
  for c in command {
    if escaped {
      escaped = false
      continue
    }
    if c == '\\' && quote != Some('\'') {
      syntax.write_char('?')
      escaped = true
      dollar = false
      continue
    }
    if quote != Some('\'') && (c == '`' || (dollar && c == '(')) {
      substitution = true
    }
    dollar = c == '$'
    if quote is Some(q) {
      if c == q {
        quote = None
      } else if q == '"' && c is ('$' | '`') {
        syntax.write_char(c)
      }
    } else if c is ('\'' | '"') {
      quote = Some(c)
      syntax.write_char('?')
    } else {
      syntax.write_char(if c == '\n' { ';' } else { c })
    }
  }
  guard quote is None && !escaped && !command.contains("\r") else {
    return ("unknown", "unknown")
  }
  let words = @shell.split_words(
    syntax.to_string(),
    punctuation=";&|()<>",
    comments=false,
  ) catch {
    _ => return ("unknown", "unknown")
  }
  if words.is_empty() {
    return ("unknown", "unknown")
  }
  let mut start = true
  let mut assignment = false
  let mut compound = false
  for word in words {
    if start && word is ("for" | "while" | "until") {
      return ("unknown", "loop")
    }
    if start && @shell.assignment(word) is Some(_) {
      assignment = true
    }
    start = word.get_char(0) is Some(';' | '&' | '|' | '(')
    if start && word != "(" {
      compound = true
    }
  }
  let shape = if substitution {
    "command substitution"
  } else if assignment {
    "variable assignment"
  } else if compound {
    "compound"
  } else {
    "single command"
  }
  (command_head(words), shape)
}
