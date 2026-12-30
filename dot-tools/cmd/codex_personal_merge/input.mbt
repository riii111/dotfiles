///|
priv suberror Failure {
  Refused(String)
}

///|
priv struct Target {
  number : Int32
  head : String
} derive(Eq)

///|
priv struct Request {
  repo : String
  name : String
  operation : String
  merge_method : String
  targets : Array[Target]
}

///|
fn keys(value : Json, expected : Array[String]) -> Bool {
  match value {
    Object(fields) =>
      fields.length() == expected.length() &&
      fields.keys().all(key => expected.contains(key))
    _ => false
  }
}

///|
fn parse_request(value : Json) -> Request raise Failure {
  guard keys(value, ["repo", "operation", "method", "targets"]) else {
    raise Refused("expected repo, operation, method and targets")
  }
  guard value.field("repo").text() is Some(repo) &&
    repo.split("/").collect() is ["riii111", name] &&
    !name.is_empty() &&
    !repo.has_suffix(".git") &&
    name
    .iter()
    .all(c => {
      c.is_ascii_alphabetic() ||
      c.is_ascii_digit() ||
      c == '_' ||
      c == '-' ||
      c == '.'
    }) else {
    raise Refused("only an explicit riii111 repository is allowed")
  }
  guard value.field("operation").text() is Some(operation) &&
    (
      ["merge", "auto"].contains(operation) ||
      (operation == "admin" && repo == "riii111/dotfiles")
    ) &&
    value.field("method").text() is Some(merge_method) &&
    ["merge", "squash", "rebase"].contains(merge_method) else {
    raise Refused("invalid operation or merge method")
  }
  guard value.field("targets") is Array(items) &&
    !items.is_empty() &&
    items.length() <= 100 else {
    raise Refused("explicit targets are required")
  }
  let targets : Array[Target] = []
  for item in items {
    guard keys(item, ["number", "head"]) else {
      raise Refused("each target must contain number and head")
    }
    guard item.field("number") is Number(n, repr~) &&
      !repr.unwrap_or("").contains(".") &&
      !repr.unwrap_or("").contains("e") &&
      !repr.unwrap_or("").contains("E") &&
      n >= 1.0 &&
      n <= 2147483647.0 &&
      n == n.to_int().to_double() else {
      raise Refused("invalid pull request number")
    }
    guard item.field("head").text() is Some(head) &&
      head.length() == 40 &&
      head.iter().all(c => c.is_ascii_digit() || (c >= 'a' && c <= 'f')) else {
      raise Refused("a full head SHA is required")
    }
    let number = n.to_int()
    if targets.iter().any(target => target.number == number) {
      raise Refused("duplicate targets")
    }
    targets.push({ number, head, })
  }
  { repo, name: name.to_owned(), operation, merge_method, targets, }
}
