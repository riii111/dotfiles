// Isolated prototype: no production hook invokes this policy.

///|
priv enum ReservationAction {
  GitHubWrite(String)
  DraftPr(String)
  Merge(String)
  Unclassified
}

///|
pub(all) enum ReservationDecision {
  PassToExistingPolicy
  PermitClassifiedOperation
  RejectReservationOperation
}

///|
fn reservation_repo(owner : String, repo : String) -> String? {
  let valid = fn(name : String) {
    name != "" &&
    name != "." &&
    name != ".." &&
    name
    .iter()
    .all(c => {
      c.is_ascii_alphabetic() ||
      c.is_ascii_digit() ||
      c == '-' ||
      c == '_' ||
      c == '.'
    })
  }
  if valid(owner) && valid(repo) {
    Some(owner + "/" + repo)
  } else {
    None
  }
}

///|
fn reservation_action(event : Json) -> ReservationAction {
  guard event is { "tool_name": String(name), "tool_input": input, .. } else {
    return Unclassified
  }
  if name == "mcp__github__create_pull_request" &&
    input is { "owner": String(owner), "repo": String(repo), "draft": True, .. } &&
    reservation_repo(owner, repo) is Some(repo) {
    return DraftPr(repo)
  }
  if name == "mcp__github__merge_pull_request" &&
    input is { "owner": String(owner), "repo": String(repo), .. } &&
    reservation_repo(owner, repo) is Some(repo) {
    return Merge(repo)
  }
  if name == "Bash" &&
    input is { "command": String(command), .. } &&
    !command.contains_any(chars="\n\r\t") {
    let words = @shell.split_on_whitespace(command)
    if words is ["gh", "issue", "close", number, "--repo", full_repo] &&
      number != "" &&
      number.iter().all(c => c.is_ascii_digit()) &&
      full_repo.split_once("/") is Some((owner, repo)) &&
      reservation_repo(owner.to_owned(), repo.to_owned()) is Some(repo) {
      return GitHubWrite(repo)
    }
  }
  Unclassified
}

///|
// The caller must provide an independently authenticated source; event fields are not credentials.
pub async fn reservation_decision(
  event : Json,
  source : String?,
  lookup : async (String, String, String?) -> String,
) -> ReservationDecision {
  guard source is Some(source) && source != "" else {
    return RejectReservationOperation
  }
  let action = reservation_action(event)
  let (operation, repo) = match action {
    GitHubWrite(repo) => ("github_write", Some(repo))
    DraftPr(repo) => ("draft_pr", Some(repo))
    Merge(repo) => ("merge", Some(repo))
    Unclassified => ("unknown", None)
  }
  let result = lookup(source, operation, repo) catch { _ => "unknown" }
  if result == "not_reserved" {
    return PassToExistingPolicy
  }
  if result == "allowed" && (action is GitHubWrite(_) || action is DraftPr(_)) {
    return PermitClassifiedOperation
  }
  RejectReservationOperation
}

///|
// A notification identifies an already approved reservation; it cannot grant authority.
pub fn valid_reservation_notification(input : Json) -> Bool {
  guard input is Object(fields) &&
    fields.length() == 2 &&
    fields.get("reservationId") is Some(String(id)) &&
    id != "" &&
    id
    .iter()
    .all(c => {
      c.is_ascii_alphabetic() || c.is_ascii_digit() || c == '-' || c == '_'
    }) &&
    fields.get("version") is Some(Number(version, ..)) else {
    return false
  }
  version > 0.0 && version <= 9007199254740991.0 && version == version.floor()
}
