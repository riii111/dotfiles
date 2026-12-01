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
fn mask_inline_code(paragraph : String) -> String {
  let chars = paragraph.iter().collect()
  let masked = StringBuilder()
  let mut index = 0
  while index < chars.length() {
    let char = chars[index]
    if char == '\\' && chars.get(index + 1) is Some('\\' | '\u{60}') {
      masked.write_char(char)
      masked.write_char(chars[index + 1])
      index += 2
      continue
    }
    if char == '\u{60}' {
      let end = run_end(chars, index, char)
      if code_span_end(chars, end, end - index) is Some(next) {
        // コード内の空白を除外しつつ境目を判定するため、コードの両端を英字で表す。
        masked.write_char('A')
        let mut multiple_lines = false
        for content in chars[end:next] {
          if content == '\n' {
            masked.write_char('\n')
            multiple_lines = true
          }
        }
        if multiple_lines {
          masked.write_char('A')
        }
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
fn indentation(line : StringView, from~ : Int32 = 0) -> Int32 {
  let mut column = from
  for char in line {
    match char {
      ' ' => column += 1
      '\t' => column += 4 - column % 4
      _ => break
    }
  }
  column - from
}

///|
fn list_marker_width(line : StringView) -> Int32 {
  let digits = line.iter().take_while(Char::is_ascii_digit).count()
  let width = if digits > 0 {
    if digits > 9 || !(line.get_char(digits) is Some('.' | ')')) {
      return 0
    }
    digits + 1
  } else if line.get_char(0) is Some('-' | '+' | '*') {
    1
  } else {
    return 0
  }
  if line.get_char(width) is (None | Some(' ' | '\t')) {
    width
  } else {
    0
  }
}

///|
fn starts_heading_or_rule(line : StringView) -> Bool {
  let marker = line.get_char(0).unwrap_or(' ')
  let rest = line.iter()
  if marker == '#' {
    let width = rest.take_while(char => char == '#').count()
    return width <= 6 && line.get_char(width) is (None | Some(' ' | '\t'))
  }
  marker is ('-' | '*' | '_') &&
  line.iter().filter(char => char == marker).count() >= 3 &&
  line.iter().all(char => char == marker || char == ' ' || char == '\t')
}

///|
fn opens_fence(line : StringView, marker : Char, width : Int32) -> Bool {
  width >= 3 &&
  (
    marker == '~' ||
    (
      marker == '\u{60}' &&
      !line.iter().drop(width).any(char => char == '\u{60}')
    )
  )
}

///|
fn check_paragraph(
  paragraph : Array[(Int32, String)],
  result : Array[Int32],
) -> Unit {
  guard !paragraph.is_empty() else { return }
  let masked = mask_inline_code(paragraph.map(item => item.1).join("\n"))
  for index, line in masked.split("\n").collect() {
    if has_mixed_space(line.to_owned(), unicode_space=true) {
      result.push(paragraph[index].0)
    }
  }
  paragraph.clear()
}

///|
pub fn mixed_space_lines(body : String) -> Array[Int32] {
  let result = []
  let paragraph : Array[(Int32, String)] = []
  let mut fence : (Char, Int32, Int32)? = None
  let list_indents : Array[Int32] = []
  let mut in_paragraph = false
  let mut in_quoted_paragraph = false
  for index, line in split_lines(body) {
    let trimmed = line.trim_start()
    let indent = indentation(line[:])
    let marker = trimmed.get_char(0).unwrap_or(' ')
    let length = trimmed.iter().take_while(char => char == marker).count()
    if fence is Some((opened, width, container_indent)) {
      if !trimmed.is_empty() && indent < container_indent {
        fence = None
      } else {
        if marker == opened &&
          length >= width &&
          indent < container_indent + 4 &&
          trimmed.iter().drop(length).all(is_python_whitespace) {
          fence = None
        }
        continue
      }
    }
    if trimmed.is_empty() {
      check_paragraph(paragraph, result)
      in_paragraph = false
      in_quoted_paragraph = false
      continue
    }
    while list_indents.last() is Some(parent) && indent < parent {
      ignore(list_indents.pop())
    }
    let container_indent = list_indents.last().unwrap_or(0)
    let indented = indent >= container_indent + 4
    if indented && !in_paragraph && !in_quoted_paragraph {
      continue
    }
    if !indented && trimmed.strip_prefix(">") is Some(quote) {
      check_paragraph(paragraph, result)
      let content = quote.trim_start()
      let opener = content.get_char(0).unwrap_or(' ')
      let width = content.iter().take_while(char => char == opener).count()
      in_quoted_paragraph = !content.is_empty() &&
        !starts_heading_or_rule(content) &&
        !opens_fence(content, opener, width)
      in_paragraph = false
      continue
    }
    if !indented && opens_fence(trimmed, marker, length) {
      check_paragraph(paragraph, result)
      fence = Some((marker, length, container_indent))
      in_paragraph = false
      in_quoted_paragraph = false
      continue
    }
    let heading_or_rule = starts_heading_or_rule(trimmed)
    let list_width = if indented { 0 } else { list_marker_width(trimmed) }
    let interrupts_quote = list_width == 1 || (list_width == 2 && marker == '1')
    if in_quoted_paragraph && !heading_or_rule && !interrupts_quote {
      continue
    }
    in_quoted_paragraph = false
    in_paragraph = !heading_or_rule
    if list_width > 0 || heading_or_rule {
      check_paragraph(paragraph, result)
    }
    if list_width > 0 && !heading_or_rule {
      let start = indent + list_width
      let padding = indentation(trimmed[list_width:], from=start)
      list_indents.push(
        start + (if padding >= 1 && padding <= 4 { padding } else { 1 }),
      )
      if padding > 4 {
        in_paragraph = false
        continue
      }
    }
    paragraph.push((index + 1, line))
    if heading_or_rule {
      check_paragraph(paragraph, result)
    }
  }
  check_paragraph(paragraph, result)
  result
}
