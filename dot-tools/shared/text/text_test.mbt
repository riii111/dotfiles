///|
test "word characters follow Python's \\w for ASCII and Japanese text" {
  for
    char in ['a', 'Z', '0', '_', 'あ', 'ア', 'ー', '漢', '々', '０', 'é'] {
    assert_true(@text.is_word_char(char))
  }
  for
    char in [
      '-', '.', ' ', '、', '。', '「', '・', '（', '＃', '\u{3000}', '→',
    ] {
    assert_false(@text.is_word_char(char))
  }
}

///|
test "word boundaries hold next to non-word characters" {
  assert_true(@text.has_word("cd x && gh pr edit", "gh"))
  assert_true(@text.has_word("「gh」", "gh"))
  assert_false(@text.has_word("ghx pr", "gh"))
  assert_false(@text.has_word("日本gh pr", "gh"))
  assert_eq(@text.word_at("ghx gh", "gh"), Some(4))
}

///|
test "lines split like Python's str.splitlines" {
  assert_eq(@text.split_lines("a\r\nb\rc\n\u{2028}d\n"), [
    "a", "b", "c", "", "d",
  ])
  assert_eq(@text.split_lines(""), [])
  assert_eq(@text.strip("\u{3000} a b\t\n"), "a b")
}

///|
test "writing spacing checks prose and both sides of inline code" {
  let body = [
    "terraform plan がコケませんか？", "ここで planコケませんか？",
    "エラー\u{3000}plan", "日本語 `terraform plan`がコケる", "``日本語 API `literal` yes`` を直す",
    "terraform planがコケませんか？", "日本語`terraform plan`がコケる",
    "terraform plan",
  ].join("\n")
  assert_eq(@text.mixed_space_lines(body), [1, 2, 3, 4, 5])
}

///|
test "writing spacing skips quoted text and code blocks without losing line numbers" {
  let body = [
    "> 日本語 API", "    日本語 API", "~~~suggestion", "日本語 API", "~~~",
    "````text", "```", "日本語 API", "````", "日本語 API",
  ].join("\n")
  assert_eq(@text.mixed_space_lines(body), [10])
}

///|
test "markdown indentation, lazy quotes and longer inline delimiters preserve prose checks" {
  let body = [
    "    API を含むコード", "", "- 確認したこと", "    - API を使う",
    "", "    API を含むリスト項目", "", "> 引用です", "API を含む引用の続き",
    "- API を含む別の項目", "", "```日本語 API``` を確認", "API を含む次の行",
  ].join("\n")
  assert_eq(@text.mixed_space_lines(body), [4, 6, 10, 12, 13])
}

///|
test "indented code is measured from the enclosing list item" {
  let body = [
    "- 外側のリスト", "", "      API を含むコード", "", "  - 内側のリスト",
    "", "        API を含むコード", "", "    API を使う本文", "", "API を使うリストの外",
  ].join("\n")
  assert_eq(@text.mixed_space_lines(body), [9, 11])
}

///|
test "multiline code spans retain only their prose edges and ordered list prose is checked" {
  let body = [
    "`日本語 API", "API を含むコード`", "", "日本語 `API", "日本語 API` を使う",
    "", "2. 親項目", "", "    - API を変える",
  ].join("\n")
  assert_eq(@text.mixed_space_lines(body), [4, 5, 9])
}
