///|
priv struct Snapshot {
  id : String
  targets : Array[Target]
  stack : Bool
} derive(Eq)

///|
fn text(value : Json, field : String) -> String raise Failure {
  match value.field(field).text() {
    Some(s) => s
    None => raise Refused("GitHub returned an incomplete response")
  }
}

///|
fn number(value : Json, field : String) -> Int32 raise Failure {
  match value.field(field).int() {
    Some(n) => n
    None => raise Refused("GitHub returned an incomplete response")
  }
}

///|
fn check_repo(value : Json, repo : String) -> Unit raise Failure {
  if text(value, "nameWithOwner").to_lower() != repo.to_lower() {
    raise Refused("base repository is unknown or changed")
  }
}

///|
fn parse_snapshot(data : Json, request : Request) -> Snapshot raise Failure {
  let repository = data.field("repository")
  check_repo(repository, request.repo)
  let pr = repository.field("pullRequest")
  let top = request.targets[request.targets.length() - 1]
  if number(pr, "number") != top.number || text(pr, "state") != "OPEN" {
    raise Refused("target pull request is unavailable or not open")
  }
  check_repo(pr.field("baseRepository"), request.repo)
  let id = text(pr, "id")
  guard pr is Object(fields) &&
    fields.get("stack") is Some(stack) &&
    fields.get("stackEntry") is Some(entry) else {
    raise Refused("stack membership is incomplete")
  }
  let actual : Array[Target] = []
  if stack is Null && entry is Null {
    actual.push({ number: top.number, head: text(pr, "headRefOid"), })
  } else if stack is Object(_) && entry is Object(_) {
    let entries = stack.field("entries")
    let size = number(stack, "size")
    guard entries.field("pageInfo").field("hasNextPage") is False &&
      entries.field("nodes") is Array(nodes) &&
      number(entries, "totalCount") == size &&
      nodes.length() == size &&
      size > 0 &&
      size <= 100 else {
      raise Refused("complete stack is unavailable")
    }
    let position = number(entry, "position")
    if position < 1 || position > size {
      raise Refused("stack target is inconsistent")
    }
    for index in 1..<=size {
      let matches = nodes.filter(node => {
        node.field("position").int() == Some(index)
      })
      guard matches is [node] else {
        raise Refused("stack positions are incomplete")
      }
      let item = node.field("pullRequest")
      if index == position && number(item, "number") != top.number {
        raise Refused("stack target is inconsistent")
      }
      if index <= position {
        check_repo(item.field("baseRepository"), request.repo)
        match text(item, "state") {
          "OPEN" =>
            actual.push({
              number: number(item, "number"),
              head: text(item, "headRefOid"),
            })
          "MERGED" => ()
          _ => raise Refused("stack contains an unmerged closed pull request")
        }
      }
    }
  } else {
    raise Refused("stack membership is incomplete")
  }
  if actual != request.targets {
    raise Refused("targets or head SHAs changed")
  }
  { id, targets: actual, stack: stack is Object(_), }
}
