///|
test "invalid requests are refused with the expected reason" {
  let target = "{\"number\":NUMBER,\"head\":\"HEAD\"}"
  let base = "{\"repo\":\"REPO\",\"operation\":\"merge\",\"method\":\"squash\",\"targets\":[TARGET]}"
  let valid = target
    .replace_all(old="NUMBER", new="1")
    .replace_all(old="HEAD", new=a)
  let template = base.replace_all(old="REPO", new="riii111/example")
  let cases = [
    ("1.0", "invalid pull request number"),
    ("1e0", "invalid pull request number"),
    ("true", "invalid pull request number"),
    ("1", "a full head SHA is required"),
  ]
  for pair in cases {
    let (number, reason) = pair
    let bad = target
      .replace_all(old="NUMBER", new=number)
      .replace_all(old="HEAD", new="bad")
    let input = template.replace_all(old="TARGET", new=bad)
    assert_request_refused(input, reason)
  }
  for
    pair in [
      (
        base
        .replace_all(old="REPO", new="company/example")
        .replace_all(old="TARGET", new=valid),
        "only an explicit riii111 repository is allowed",
      ),
      (
        template
        .replace_all(old="merge", new="admin")
        .replace_all(old="TARGET", new=valid),
        "invalid operation or merge method",
      ),
      (
        template
        .replace_all(old="squash", new="invalid")
        .replace_all(old="TARGET", new=valid),
        "invalid operation or merge method",
      ),
      (
        template.replace_all(old="TARGET", new=valid + "," + valid),
        "duplicate targets",
      ),
      (
        template.replace_all(old="TARGET]}", new=valid + "],\"extra\":true}"),
        "expected repo, operation, method and targets",
      ),
    ] {
    let (input, reason) = pair
    assert_request_refused(input, reason)
  }
}

///|
fn assert_request_refused(input : String, reason : String) -> Unit raise {
  let value = @json.parse(input, preserve_number_repr=true) catch {
    _ => abort("invalid test fixture")
  }
  let actual = try {
    let _ = parse_request(value)
    None
  } catch {
    Refused(message) => Some(message)
  }
  assert_eq(actual, Some(reason))
}
