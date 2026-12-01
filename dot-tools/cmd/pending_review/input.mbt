///|
let max_comments : Int32 = 30

///|
let max_body_length : Int32 = 60000

///|
priv struct Edit {
  id : String
  body : String
  verbatim : Bool
}

///|
priv struct Reply {
  thread : String
  body : String
  verbatim : Bool
}

///|
priv struct Request {
  target : Target
  sha : String
  owner : String?
  drafts : Array[Draft]
  replies : Array[Reply]
  edits : Array[Edit]
  deletes : Array[String]
}

///|
fn parse_reply(entry : Json) -> Reply raise Failure {
  check_keys(entry, ["thread", "body", "verbatim"])
  guard entry.field("thread").text() is Some(thread) && !thread.is_empty() else {
    raise Refused("every reply needs a thread id")
  }
  { thread, body: comment_body(entry), verbatim: verbatim_body(entry), }
}

///|
fn unknown_keys(json : Json, allowed : Array[String]) -> String? {
  guard json is Object(fields) else { return None }
  fields.keys().find_first(key => !allowed.contains(key))
}

///|
fn check_keys(json : Json, allowed : Array[String]) -> Unit raise Failure {
  if unknown_keys(json, allowed) is Some(key) {
    raise Refused("unknown input key \{key}")
  }
}

///|
fn list(json : Json, key : String) -> Array[Json] raise Failure {
  let items = match json.field(key) {
    Array(items) => items
    Null => []
    _ => raise Refused("\{key} is an array")
  }
  if items.length() > max_comments {
    raise Refused("\{key} takes at most \{max_comments} entries")
  }
  items
}

///|
fn[T] parse_all(
  items : Array[Json],
  parse : (Json) -> T raise Failure,
) -> Array[T] raise Failure {
  let parsed = []
  for item in items {
    parsed.push(parse(item))
  }
  parsed
}

///|
fn comment_body(entry : Json) -> String raise Failure {
  guard entry.field("body").text() is Some(body) else {
    raise Refused("every comment needs a text body")
  }
  let body = body.trim().to_owned()
  if body.is_empty() {
    raise Refused("a comment body is empty")
  }
  if body.length() > max_body_length {
    raise Refused("a comment body is longer than \{max_body_length} characters")
  }
  if body.contains(marker_prefix) {
    raise Refused("a comment body contains the marker of this command")
  }
  body
}

///|
fn verbatim_body(entry : Json) -> Bool raise Failure {
  match entry.field("verbatim") {
    True => true
    False | Null => false
    _ => raise Refused("verbatim is a boolean")
  }
}

///|
let levels : Array[String] = [
  "[must]", "[should]", "[imo]", "[nits]", "[suggest]", "[Q]", "[tweet]",
]

///|
fn has_level(body : String) -> Bool {
  levels
  .iter()
  .any(level => body.has_prefix(level + " ") || body.has_prefix(level + "\n"))
}

///|
fn check_level(body : String) -> Unit raise Failure {
  if !has_level(body) {
    raise Refused(
      "a comment saved by this command starts with one of \{levels.join(", ")} and a space",
    )
  }
}

///|
fn parse_draft(entry : Json) -> Draft raise Failure {
  check_keys(entry, ["path", "line", "side", "body", "verbatim"])
  let path = match entry.field("path").text() {
    Some(path) if !path.is_empty() && !path.contains("\n") => path
    _ => raise Refused("every comment needs a one-line path")
  }
  let line = match entry.field("line") {
    Number(number, ..) if number == number.to_int().to_double() && number >= 1.0 =>
      number.to_int()
    _ => raise Refused("every comment needs a line number of 1 or more")
  }
  let side = match entry.field("side") {
    Null | String("RIGHT") => Right
    String("LEFT") => Left
    _ => raise Refused("side is LEFT or RIGHT")
  }
  let body = comment_body(entry)
  check_level(body)
  { path, line, side, body, verbatim: verbatim_body(entry), }
}

///|
fn parse_edit(entry : Json) -> Edit raise Failure {
  check_keys(entry, ["id", "body", "verbatim"])
  guard entry.field("id").text() is Some(id) && !id.is_empty() else {
    raise Refused("every edit needs a comment id")
  }
  { id, body: comment_body(entry), verbatim: verbatim_body(entry), }
}

///|
fn parse_delete(entry : Json) -> String raise Failure {
  check_keys(entry, ["id"])
  guard entry.field("id").text() is Some(id) && !id.is_empty() else {
    raise Refused("every deletion needs a comment id")
  }
  id
}

///|
fn is_name_char(char : Char) -> Bool {
  char.is_ascii_alphabetic() ||
  char.is_ascii_digit() ||
  char == '-' ||
  char == '_' ||
  char == '.'
}

///|
fn parse_target(json : Json) -> Target raise Failure {
  guard json.field("repo").text() is Some(repo) &&
    repo.split("/").collect() is [owner, name] &&
    !owner.is_empty() &&
    !name.is_empty() &&
    owner.iter().all(is_name_char) &&
    name.iter().all(is_name_char) else {
    raise Refused("repo is OWNER/REPO")
  }
  guard json.field("pr").int() is Some(number) && number > 0 else {
    raise Refused("pr is a positive number")
  }
  { owner: owner.to_owned(), name: name.to_owned(), number, }
}

///|
fn parse_request(json : Json, default_owner : String?) -> Request raise Failure {
  check_keys(json, [
    "repo", "pr", "sha", "owner", "add", "reply", "update", "delete",
  ])
  let sha = match json.field("sha").text() {
    Some(sha) if sha.length() == 40 &&
      sha
      .iter()
      .all(char => char.is_ascii_digit() || (char >= 'a' && char <= 'f')) => sha
    _ => raise Refused("sha is the full 40-character commit ID in lowercase")
  }
  let owner = match json.field("owner") {
    String(owner) => Some(owner)
    Null => default_owner
    _ => raise Refused("owner is a string")
  }
  if owner is Some(owner) &&
    (owner.is_empty() || owner.length() > 64 || !owner.iter().all(is_name_char)) {
    raise Refused(
      "owner is 1 to 64 letters, digits, '-', '_' or '.'; it defaults to CODEX_THREAD_ID",
    )
  }
  let drafts = parse_all(list(json, "add"), parse_draft)
  let replies = parse_all(list(json, "reply"), parse_reply)
  let edits = parse_all(list(json, "update"), parse_edit)
  let deletes = parse_all(list(json, "delete"), parse_delete)
  // A chat that only edits or reads has no comments of its own to tell apart, so only additions need an owner.
  if (!drafts.is_empty() || !replies.is_empty()) && owner is None {
    raise Refused("add and reply need an owner; it defaults to CODEX_THREAD_ID")
  }
  { target: parse_target(json), sha, owner, drafts, replies, edits, deletes, }
}
