///|
fn candidate(
  id : String,
  category~ : String = "product",
  origin~ : String = "owner",
  check~ : String = "clear",
  assessment~ : String = "initial",
  events~ : Array[String] = ["one"],
) -> Json {
  {
    "id": Json::string(id),
    "category": Json::string(category),
    "origin": Json::string(origin),
    "check": Json::string(check),
    "assessment": Json::string(assessment),
    "hypothesis": "cause",
    "falsification": "counterexample",
    "evidence": Json::array(
      events.map(e => {
        "occurrence": Json::string(e),
        "source": "local:record",
      }),
    ),
    "selection": { "decision": "selected" },
    "policy": { "decision": "accepted" },
    "cost": 0.5,
    "tokens": 1000,
  }
}

///|
async fn reject(
  path : String,
  args : ArrayView[String],
  input~ : String = "",
) -> Unit {
  let before = @fs.read_file(path).text()
  let failed = try {
    ignore(run(path, args, input))
    false
  } catch {
    _ => true
  }
  assert_true(failed)
  assert_eq(@fs.read_file(path).text(), before)
}

///|
async test "only cleared independent evidence qualifies, even owner ideas need a source" {
  let root = @fs.tmpdir(prefix="discovery-")
  defer @fs.rmdir(root, recursive=true)
  let path = root + "/ledger.json"
  let args = ["propose", "--week", "2026-W51", "a"]
  for
    item in [
      candidate("a", events=[]),
      candidate("a", origin="logs", events=["one", "one"]),
      ..["duplicate", "rejected", "resolved", "unknown"].map(check => {
        candidate("a", check~)
      }),
    ] {
    ignore(run(path, ["put"], item.stringify()))
    reject(path, args[:])
  }
  let valid = candidate("a", origin="logs", events=["one", "two"])
  ignore(run(path, ["put"], valid.stringify()))
  assert_eq(@json.parse(run(path, args[:], "")), Json::array([valid]))
}

///|
async test "category limits persist even when the other category has room" {
  let root = @fs.tmpdir(prefix="discovery-")
  defer @fs.rmdir(root, recursive=true)
  let path = root + "/nested/ledger.json"
  for id in ["a", "b", "c", "d"] {
    ignore(run(path, ["put"], candidate(id).stringify()))
    ignore(
      run(path, ["put"], candidate("h" + id, category="harness").stringify()),
    )
  }
  ignore(run(path, ["propose", "--week", "2026-W51", "ha", "hb", "hc"], ""))
  reject(path, ["propose", "--week", "2026-W51", "hd"])
  reject(path, ["put"], input=candidate("ha").stringify())
  ignore(run(path, ["propose", "--week", "2026-W51", "a", "b"], ""))
  assert_eq(
    @json.parse(run(path, ["propose", "--week", "2026-W51", "b", "c"], "")),
    Json::array([candidate("c")]),
  )
  reject(path, ["propose", "--week", "2026-W51", "d"])
  for week in ["2026-W 1", "2026-W５１", "2026-W+1", "2025-W53", "0000-W01"] {
    reject(path, ["propose", "--week", week, "d"])
  }
  ignore(run(path, ["propose", "--week", "2026-W53", "d"], ""))
}

///|
async test "legacy proposals stay quiet until the assessment changes" {
  let root = @fs.tmpdir(prefix="discovery-")
  defer @fs.rmdir(root, recursive=true)
  let path = root + "/ledger.json"
  let original = candidate("a")
  fields(original).remove("category")
  fields(original).remove("assessment")
  let legacy : Json = {
    "candidates": { "a": original },
    "weeks": { "2026-W51": ["a"] },
  }
  @fs.write_file(path, legacy.stringify())
  let args = ["propose", "--week", "2026-W52", "a"]
  assert_eq(run(path, args[:], ""), "[]")
  let saved = load(@json.parse(run(path, ["show"], "")))
  assert_eq(saved.candidates["a"], original)
  assert_eq(saved.weeks["2026-W52"], Json::array([]))
  let changed = candidate("a", assessment="cost-increased")
  ignore(run(path, ["put"], changed.stringify()))
  assert_eq(@json.parse(run(path, args[:], "")), Json::array([changed]))
  assert_eq(run(path, args[:], ""), "[]")
}

///|
async test "workflow changes are independent of proposals and evidence link rotation" {
  let root = @fs.tmpdir(prefix="discovery-")
  defer @fs.rmdir(root, recursive=true)
  let path = root + "/ledger.json"
  let patrol : Json = {
    "revision": "configured-v1",
    "operation": "no-opportunity",
    "assessment": "pending",
    "source": "local:settings",
  }
  let status : Json = { "patrol": patrol }
  let quiet : Json = {
    "status": Json::empty_object(),
    "proposals": Json::array([]),
  }
  let update : Json = { "status": status, "proposals": Json::array([]) }
  let args = ["propose", "--with-status", "--week", "2026-W51"]
  assert_eq(@json.parse(run(path, args[:], status.stringify())), update)
  assert_eq(@json.parse(run(path, args[:], status.stringify())), quiet)
  args[3] = "2026-W52"
  for
    (key, value) in [
      ("operation", "ran-no-advice"),
      ("operation", "unavailable"),
      ("operation", "ran-no-advice"),
      ("operation", "failed"),
      ("operation", "recovered"),
      ("assessment", "effective"),
      ("revision", "v2"),
    ] {
    fields(patrol)[key] = Json::string(value)
    assert_eq(@json.parse(run(path, args[:], status.stringify())), update)
    assert_eq(@json.parse(run(path, args[:], status.stringify())), quiet)
  }
  assert_eq(@json.parse(run(path, args[:], "{}")), quiet)
  fields(patrol)["source"] = "local:new"
  assert_eq(@json.parse(run(path, args[:], status.stringify())), quiet)
  reject(path, args[:], input="{\"patrol\":{}}")
  reject(
    path,
    ["propose", "--with-status", "--week", "2026-W52", "missing"],
    input="{\"new\":" + patrol.stringify() + "}",
  )
}
