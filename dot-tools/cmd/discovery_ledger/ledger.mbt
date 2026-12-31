///|
priv suberror Invalid {
  Invalid(String)
}

///|
priv struct Ledger {
  candidates : Map[String, Json]
  weeks : Map[String, Json]
  reported : Map[String, Json]
  status : Map[String, Json]
} derive(ToJson)

///|
fn fields(value : Json) -> Map[String, Json] raise Invalid {
  guard value is Object(obj) else { raise Invalid("expected object") }
  obj
}

///|
fn required(obj : Map[String, Json], key : String) -> String raise Invalid {
  guard obj.get(key) is Some(String(value)) && !value.trim().is_empty() else {
    raise Invalid("\{key} must be nonempty text")
  }
  value
}

///|
fn category(item : Map[String, Json]) -> String raise Invalid {
  match item.get("category") {
    None | Some(String("product")) => "product"
    Some(String("harness")) => "harness"
    _ => raise Invalid("invalid category")
  }
}

///|
fn validate(item : Map[String, Json]) -> Unit raise Invalid {
  for key in ["id", "hypothesis", "falsification"] {
    ignore(required(item, key))
  }
  ignore(category(item))
  if item.contains("assessment") {
    ignore(required(item, "assessment"))
  }
  guard required(item, "origin") is ("owner" | "logs") else {
    raise Invalid("invalid origin")
  }
  guard required(item, "check")
    is ("unknown" | "clear" | "duplicate" | "resolved" | "rejected") else {
    raise Invalid("invalid check")
  }
  guard item.get("evidence") is Some(Array(evidence)) else {
    raise Invalid("missing evidence")
  }
  for entry in evidence {
    let e = fields(entry)
    ignore(required(e, "occurrence"))
    ignore(required(e, "source"))
  }
}

///|
fn check_week(week : String) -> Unit raise {
  guard week.length() == 8 &&
    week[4:6] == "-W" &&
    week[:4].iter().all(c => c.is_ascii_digit()) &&
    week[6:].iter().all(c => c.is_ascii_digit()) else {
    raise Invalid("expected ISO week YYYY-Www")
  }
  let year = @string.parse_int(week[:4])
  let n = @string.parse_int(week[6:])
  // 1月1日が木曜、またはうるう年の水曜なら第53週がある。
  let y = year - 1
  let jan1 = (y + y / 4 - y / 100 + y / 400) % 7
  let leap = year % 4 == 0 && (year % 100 != 0 || year % 400 == 0)
  let last = if jan1 == 3 || (jan1 == 2 && leap) { 53 } else { 52 }
  guard year > 0 && n >= 1 && n <= last else {
    raise Invalid("invalid ISO week")
  }
}

///|
fn Ledger::check_limits(self : Ledger, ids : Array[Json]) -> Unit raise Invalid {
  let seen : Set[String] = Set([])
  let counts : Map[String, Int32] = Map([])
  for id in ids {
    guard id is String(key) &&
      !seen.contains(key) &&
      self.candidates.get(key) is Some(item) else {
      raise Invalid("invalid proposal history")
    }
    seen.add(key)
    let group = category(fields(item))
    let count = counts.get(group).unwrap_or(0) + 1
    if count > 3 {
      raise Invalid("at most three proposals per category per week")
    }
    counts[group] = count
  }
}

///|
fn validate_status(status : Map[String, Json]) -> Unit raise Invalid {
  for key, item in status {
    if key.trim().is_empty() {
      raise Invalid("missing workflow ID")
    }
    let obj = fields(item)
    for field in ["revision", "operation", "assessment", "source"] {
      ignore(required(obj, field))
    }
  }
}

///|
fn load(value : Json) -> Ledger raise {
  let obj = fields(value)
  let ledger : Ledger = {
    candidates: fields(obj.get("candidates").unwrap_or(Json::null())),
    weeks: fields(obj.get("weeks").unwrap_or(Json::null())),
    reported: fields(obj.get("reported").unwrap_or(Json::empty_object())),
    status: fields(obj.get("status").unwrap_or(Json::empty_object())),
  }
  validate_status(ledger.status)
  for key, value in ledger.candidates {
    let item = fields(value)
    validate(item)
    if required(item, "id") != key {
      raise Invalid("candidate id mismatch")
    }
  }
  let history : Set[String] = Set([])
  for week, value in ledger.weeks {
    check_week(week)
    guard value is Array(ids) else { raise Invalid("invalid week history") }
    ledger.check_limits(ids)
    for id in ids {
      guard id is String(key) else { raise Invalid("invalid id") }
      history.add(key)
      // 旧台帳の提案を再通知しないように、当時の評価を初回扱いにする。
      if !obj.contains("reported") {
        ledger.reported[key] = { "assessment": "initial" }
      }
    }
  }
  if history.length() != ledger.reported.length() {
    raise Invalid("missing report history")
  }
  for id, report in ledger.reported {
    if !history.contains(id) {
      raise Invalid("unknown report")
    }
    ignore(required(fields(report), "assessment"))
  }
  ledger
}

///|
fn Ledger::put(self : Ledger, value : Json) -> Unit raise Invalid {
  let item = fields(value)
  validate(item)
  let key = required(item, "id")
  if self.candidates.get(key) is Some(old) &&
    category(fields(old)) != category(item) {
    raise Invalid("category cannot change")
  }
  self.candidates[key] = value
}

///|
fn Ledger::propose(
  self : Ledger,
  week : String,
  ids : Array[String],
) -> Json raise {
  check_week(week)
  let seen : Set[String] = Set([])
  let updates = []
  guard self.weeks.get(week).unwrap_or(Json::array([])) is Array(prior) else {
    raise Invalid("invalid history")
  }
  for key in ids {
    if seen.contains(key) {
      raise Invalid("duplicate proposal id")
    }
    seen.add(key)
    guard self.candidates.get(key) is Some(value) else {
      raise Invalid("unknown candidate")
    }
    let item = fields(value)
    guard required(item, "check") == "clear" &&
      item.get("evidence") is Some(Array(evidence)) else {
      raise Invalid("\{key}: not cleared")
    }
    let occurrences : Set[String] = Set([])
    for entry in evidence {
      occurrences.add(required(fields(entry), "occurrence"))
    }
    let minimum = if required(item, "origin") == "owner" { 1 } else { 2 }
    if occurrences.length() < minimum {
      raise Invalid("\{key}: insufficient evidence")
    }
    let assessment = item.get("assessment").unwrap_or(Json::string("initial"))
    if self.reported.get(key) is Some(prev) &&
      fields(prev).get("assessment") == Some(assessment) {
      continue
    }
    updates.push(value)
    self.reported[key] = {
      "assessment": assessment,
      "evidence": Json::array(evidence),
    }
    if !prior.contains(Json::string(key)) {
      prior.push(Json::string(key))
    }
  }
  self.check_limits(prior)
  self.weeks[week] = Json::array(prior)
  Json::array(updates)
}

///|
fn Ledger::status_changes(self : Ledger, value : Json) -> Json raise Invalid {
  let current = fields(value)
  validate_status(current)
  let changed = Map([])
  for key, item in current {
    let old = fields(self.status.get(key).unwrap_or(Json::empty_object()))
    let next = fields(item)
    if ["revision", "operation", "assessment"].any(k => {
        old.get(k) != next.get(k)
      }) {
      changed[key] = item
    }
    self.status[key] = item
  }
  Json::object(changed)
}
