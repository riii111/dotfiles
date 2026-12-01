///|
pub fn is_japanese(char : Char) -> Bool {
  let code = char.to_int()
  (code >= 0x3040 && code <= 0x30FF) || (code >= 0x3400 && code <= 0x9FFF)
}

///|
pub fn is_ascii_word(char : Char) -> Bool {
  char.is_ascii_alphabetic() || char.is_ascii_digit()
}

///|
pub fn has_mixed_space(text : String, unicode_space~ : Bool = false) -> Bool {
  let mut before = ' '
  let mut in_space = false
  for char in text {
    if char == ' ' ||
      char == '\t' ||
      (unicode_space && is_python_whitespace(char)) {
      in_space = true
      continue
    }
    if in_space &&
      (
        (is_japanese(before) && is_ascii_word(char)) ||
        (is_ascii_word(before) && is_japanese(char))
      ) {
      return true
    }
    before = char
    in_space = false
  }
  false
}

///|
fn run_end(chars : Array[Char], start : Int32, delimiter : Char) -> Int32 {
  let mut end = start
  while chars.get(end) == Some(delimiter) {
    end += 1
  }
  end
}

///|
fn code_span_end(chars : Array[Char], start : Int32, length : Int32) -> Int32? {
  let mut index = start
  while index < chars.length() {
    if chars[index] != '\u{60}' {
      index += 1
      continue
    }
    let end = run_end(chars, index, '\u{60}')
    if end - index == length {
      return Some(end)
    }
    index = end
  }
  None
}

///|
fn mask_inline_code(line : String) -> String {
  let chars = line.iter().collect()
  let masked = StringBuilder()
  let mut index = 0
  while index < chars.length() {
    let char = chars[index]
    if char == '\\' && chars.get(index + 1) == Some('\u{60}') {
      masked.write_char(char)
      masked.write_char(chars[index + 1])
      index += 2
      continue
    }
    if char == '\u{60}' {
      let end = run_end(chars, index, char)
      if code_span_end(chars, end, end - index) is Some(next) {
        // コード内の空白を除外しつつ境目を判定するため、英字1文字で置き換える。
        masked.write_char('A')
        index = next
      } else {
        masked.write_string(String::from_array(chars[index:end]))
        index = end
      }
      continue
    }
    masked.write_char(char)
    index += 1
  }
  masked.to_string()
}

///|
pub fn mixed_space_lines(body : String) -> Array[Int32] {
  let result = []
  let mut fence : (Char, Int32)? = None
  for index, line in split_lines(body) {
    let trimmed = line.trim_start()
    let marker = trimmed.get_char(0).unwrap_or(' ')
    let length = trimmed.iter().take_while(char => char == marker).count()
    if fence is Some((opened, width)) {
      if marker == opened &&
        length >= width &&
        trimmed.iter().drop(length).all(is_python_whitespace) {
        fence = None
      }
      continue
    }
    if trimmed.has_prefix(">") ||
      line.has_prefix("\t") ||
      line.has_prefix("    ") {
      continue
    }
    if (marker == '\u{60}' || marker == '~') && length >= 3 {
      fence = Some((marker, length))
      continue
    }
    if has_mixed_space(mask_inline_code(line), unicode_space=true) {
      result.push(index + 1)
    }
  }
  result
}
