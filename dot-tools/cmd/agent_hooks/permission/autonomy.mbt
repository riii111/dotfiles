///|
/// Approves only direct autonomy requests whose remaining authority is checked by harnexus.
async fn safe_autonomy_request(
  command : String,
  home : String,
  environment : Map[String, String],
) -> Bool {
  if command.iter().any(char => char == '\n' || char == '\r') {
    return false
  }
  let words = @shell.split_on_whitespace(command)
  let executable = match words {
    [executable, "autonomy", "list"] => executable
    [executable, "autonomy", "status" | "history"] => executable
    [executable, "autonomy", "status" | "history", thread] =>
      if safe_autonomy_token(thread) {
        executable
      } else {
        return false
      }
    [executable, "autonomy", "event" | "continue" | "delegate", "<", path] =>
      if path.has_prefix("/") && safe_autonomy_token(path) {
        executable
      } else {
        return false
      }
    _ => return false
  }
  trusted_harnexus(executable, home, environment)
}

///|
/// Restricts unquoted shell words to characters without expansion or control syntax.
fn safe_autonomy_token(value : String) -> Bool {
  value != "" &&
  value
  .iter()
  .all(char => {
    char.is_ascii_alphabetic() ||
    char.is_ascii_digit() ||
    char == '/' ||
    char == '_' ||
    char == '-' ||
    char == '.'
  })
}

///|
/// A bare command must resolve to the same installed harnexus as its absolute path.
async fn trusted_harnexus(
  executable : String,
  home : String,
  environment : Map[String, String],
) -> Bool {
  if home == "" || !home.has_prefix("/") {
    return false
  }
  let installed = home.trim_end(chars="/").to_owned() + "/.local/bin/harnexus"
  if executable == installed {
    return true
  }
  if executable != "harnexus" {
    return false
  }
  let search_path = environment.get("PATH").unwrap_or("")
  for directory in search_path.split(":") {
    if !directory.has_prefix("/") {
      return false
    }
    let candidate = directory.to_owned() + "/harnexus"
    let kind = @fs.kind(candidate) catch { _ => Unknown }
    if kind == Unknown || kind == Directory {
      continue
    }
    let actual = @fs.realpath(candidate) catch { _ => return false }
    let expected = @fs.realpath(installed) catch { _ => return false }
    return actual == expected
  }
  false
}
