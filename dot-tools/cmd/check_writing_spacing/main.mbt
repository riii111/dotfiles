///|
extern "C" fn exit(code : Int32) = "exit"

///|
async fn main {
  let body = @stdio.stdin.read_all().text()
  let lines = @text.mixed_space_lines(body)
  if !lines.is_empty() {
    @stdio.stderr.write(
      "Remove spaces between Japanese and English on lines \{lines.map(line => line.to_string()).join(", ")}.\n",
    )
    exit(1)
  }
}
