///|
fn Json::field(self : Json, key : String) -> Json {
  match self {
    Object(fields) => fields.get(key).unwrap_or(Json::null())
    _ => Json::null()
  }
}

///|
fn Json::text(self : Json) -> String? {
  match self {
    String(text) => Some(text)
    _ => None
  }
}

///|
fn Json::int(self : Json) -> Int32? {
  match self {
    Number(n, ..) if n >= 0.0 &&
      n <= 2147483647.0 &&
      n == n.to_int().to_double() => Some(n.to_int())
    _ => None
  }
}
