///|
test "denies comment posting commands" {
  let commands = [
    "gh pr comment 1 --body hi", "gh pr review 1 --comment -b hi", "/opt/homebrew/bin/gh -R owner/repo pr comment 1 -b hi",
    "GH_HOST=github.com gh pr comment 1 -b hi", "git status && gh pr comment 1 --body-file draft.md",
    "gh pr view 1\ngh pr comment 1 -b hi", "bash -lc 'gh pr comment 1 -b hi'", "gh pr close 1 --comment hi",
    "gh api repos/a/b/issues/1/comments -f body=hi", "gh api -X POST repos/a/b/pulls/1/comments --input draft.json",
    "gh api repos/a/b/pulls/1/comments/2/replies -f body=hi", "gh api --method PATCH repos/a/b/issues/comments/2 -f body=hi",
    "gh api -XPOST repos/a/b/pulls/1/reviews/2/events -f event=COMMENT", "gh api graphql -f 'query=mutation { addComment(input: {}) { clientMutationId } }'",
    "bash -o pipefail -c 'gh pr comment 1 -b hi'", "dash -c 'gh pr comment 1 -b hi'",
    "eval 'gh pr comment 1 -b hi'",
    // A body fed to a shell runs as commands.
     "bash <<'EOF'\ngh pr comment 12 --body done\nEOF", "cat <<EOF | sudo sh\ngh pr comment 1 -b hi\nEOF",
    "ssh h <<EOF\ngh pr comment 1 --body x\nEOF",
    // Accepted false positive: a body that only quotes a comment command is still denied.
     "gh pr create --draft --body-file - <<'EOF'\ngh pr comment 1 -b hi\nEOF",
  ]
  for command in commands {
    assert_true(@github_comment.is_comment_request(bash(command)), msg=command)
  }
}

///|
test "allows reads and unrelated commands" {
  let commands = [
    "gh pr view 1 --json title,body", "gh-loupe pr show 1", "gh api repos/a/b/issues/1/comments",
    "gh api -X GET repos/a/b/pulls/1/comments -f per_page=100", "gh api -X DELETE repos/a/b/pulls/1/reviews/2",
    "gh api graphql -f 'query={ repository(owner: \"a\", name: \"b\") { name } }'",
    "gh pr create --draft --title 'fix: title' --body hi", "gh issue comment 1 -b hi",
    "gh issue close 1 --comment hi", "rg 'gh pr comment' tests", "echo gh pr comment 1",
  ]
  for command in commands {
    assert_false(@github_comment.is_comment_request(bash(command)), msg=command)
  }
}

///|
test "denies the review mutations that the pending-review command wraps, and allows the command itself" {
  let denied = [
    "gh api graphql -f 'query=mutation { addPullRequestReviewThread(input: {}) { thread { id } } }'",
    "gh api graphql -f 'query=mutation { addPullRequestReviewThreadReply(input: {}) { comment { id } } }'",
    "gh api graphql -f 'query=mutation { updatePullRequestReviewComment(input: {}) { clientMutationId } }'",
    "gh api graphql -f 'query=mutation { addPullRequestReview(input: {}) { clientMutationId } }'",
    "gh api graphql -f 'query=mutation { submitPullRequestReview(input: {}) { clientMutationId } }'",
  ]
  for command in denied {
    assert_true(@github_comment.is_comment_request(bash(command)), msg=command)
  }
  // The command saves only into the user's pending review and cannot submit it, so it is the one exception.
  let allowed = [
    "pending-review <<'JSON'\n{\"repo\":\"a/b\",\"pr\":1}\nJSON", "~/.nix-profile/bin/pending-review < request.json",
    "bot-review-reply < request.json", "~/.nix-profile/bin/bot-review-reply < request.json",
  ]
  for command in allowed {
    assert_false(@github_comment.is_comment_request(bash(command)), msg=command)
  }
}

///|
test "denies the comment tools of the Codex connector and the GitHub MCP server" {
  let denied = [
    "mcp__github__add_issue_comment", "mcp__github__add_comment_to_pending_review",
    "mcp__github__add_reply_to_pull_request_comment", "mcp__github__pull_request_review_write",
    "mcp__github__resolve_review_thread",
  ]
  for
    operation in [
      "add_comment_to_issue", "add_review_to_pr", "reply_to_review_comment", "update_issue_comment",
      "update_review_comment", "add_issue_comment", "add_comment_to_pending_review",
      "add_reply_to_pull_request_comment", "pull_request_review_write", "resolve_review_thread",
    ] {
    denied.push("mcp__codex_apps__github_\{operation}")
    denied.push("mcp__codex_apps__github.\{operation}")
  }
  let allowed = [
    "mcp__codex_apps__github_fetch_pr_comments", "mcp__codex_apps__github_create_pull_request",
    "mcp__codex_apps__github.fetch_pr_comments", "mcp__codex_app__send_message_to_thread",
    "mcp__github__pull_request_read", "mcp__github__create_pull_request", "mcp__github__issue_write",
    "mcp__linear__add_issue_comment",
  ]
  for name in denied {
    assert_true(
      @github_comment.is_comment_request({ "tool_name": name }),
      msg=name,
    )
  }
  for name in allowed {
    let event : Json = { "tool_name": name, "tool_input": { "body": "hi" } }
    assert_false(@github_comment.is_comment_request(event), msg=name)
  }
}

///|
test "falls back to whitespace splitting on unbalanced quotes" {
  assert_true(
    @github_comment.is_comment_request(bash("gh pr comment 1 -b 'unclosed")),
  )
}

///|
test "skips a prefix assignment whose name has non-ASCII characters" {
  // zsh runs `gh` after such an assignment.
  assert_true(
    @github_comment.is_comment_request(bash("FÖO=1 gh pr comment 1 -b hi")),
  )
}

///|
fn bash(command : String) -> Json {
  { "tool_name": "Bash", "tool_input": { "command": command } }
}
