#!/usr/bin/env python3
"""Reply once to an eligible CodeRabbit review comment on the viewer's PR."""

import hashlib
import json
import os
from pathlib import Path
import pwd
import re
import subprocess
import sys

GH = "@gh@"
MARKER = "<!-- bot-review-reply comment={} -->"


class Refused(Exception):
    pass


def api(path, body=None):
    args = [GH, "api", "--hostname", "github.com", path]
    if body is not None:
        args += ["--method", "POST", "--input", "-"]
    result = subprocess.run(
        args,
        input=None if body is None else json.dumps(body),
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=30,
        check=False,
    )
    if result.returncode:
        raise Refused("GitHub request failed; a submitted reply may have succeeded")
    try:
        return json.loads(result.stdout)
    except ValueError as error:
        raise Refused("GitHub returned invalid JSON") from error


def pages(path):
    for page in range(1, 101):
        values = api(f"{path}?per_page=100&page={page}")
        if not isinstance(values, list):
            raise Refused("unexpected paginated response")
        yield from values
        if len(values) < 100:
            return
    raise Refused("too many pages to verify")


def request(data):
    if not isinstance(data, dict) or set(data) - {
        "repo",
        "pr",
        "comment",
        "head",
        "body",
        "fix",
    }:
        raise Refused("expected repo, pr, comment, head, body and optional fix")
    repo, pr, comment = data.get("repo"), data.get("pr"), data.get("comment")
    if (
        not isinstance(repo, str)
        or not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo)
        or any(part in {".", ".."} for part in repo.split("/"))
    ):
        raise Refused("repo must be OWNER/REPO")
    if type(pr) is not int or pr < 1 or type(comment) is not int or comment < 1:
        raise Refused("pr and comment must be positive integers")
    head, fix, body = data.get("head"), data.get("fix"), data.get("body")
    if not isinstance(head, str) or not re.fullmatch(r"[0-9a-f]{40}", head):
        raise Refused("head must be a full lowercase SHA")
    if fix is not None and (
        not isinstance(fix, str) or not re.fullmatch(r"[0-9a-f]{40}", fix)
    ):
        raise Refused("fix must be a full lowercase SHA")
    if (
        not isinstance(body, str)
        or not body.strip()
        or len(body) > 10000
        or "<!-- bot-review-reply" in body
    ):
        raise Refused("body must be nonempty and contain no reply marker")
    return repo, pr, comment, head, fix, body.strip()


def require(condition, message):
    if not condition:
        raise Refused(message)


def reserve(repo, comment):
    # A reservation is never removed automatically: a process may die after GitHub accepted a reply.
    root = Path(pwd.getpwuid(os.getuid()).pw_dir) / ".local/state/bot-review-reply"
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    key = hashlib.sha256(f"github.com/review-comment/{comment}".encode()).hexdigest()
    path = root / key
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError as error:
        raise Refused(
            "reply already reserved; inspect the PR and reservation before any manual recovery"
        ) from error
    with os.fdopen(fd, "w") as file:
        file.write(json.dumps({"repo": repo, "comment": comment}) + "\n")
        file.flush()
        os.fsync(file.fileno())
    directory = os.open(root, os.O_RDONLY)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)


def check_watch(repo, pr):
    worker = os.environ.get("CODEX_THREAD_ID", "")
    if not re.fullmatch(r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}", worker):
        raise Refused("a local Codex worker ID is required")
    if os.environ.get("T3CODE_THREAD_ID"):
        raise Refused("only local Codex workers are supported")
    home = pwd.getpwuid(os.getuid()).pw_dir
    result = subprocess.run(
        [str(Path(home) / ".local/bin/pr-wake"), "watch", "status", "--json"],
        env={"HOME": home, "PATH": "/usr/bin:/bin"},
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=30,
        check=False,
    )
    if result.returncode:
        raise Refused("pr-wake status could not be verified")
    try:
        status = json.loads(result.stdout)
        entries = status["prs"]
        if (
            not isinstance(entries, list)
            or not status.get("sender")
            or status.get("senderError")
        ):
            raise Refused("pr-wake status is incomplete")
        matches = [
            entry
            for entry in entries
            if isinstance(entry, dict)
            and isinstance(entry.get("pr"), str)
            and entry["pr"].lower() == f"https://github.com/{repo}/pull/{pr}".lower()
        ]
        if len(matches) != 1:
            raise Refused("PR watch registration is missing or ambiguous")
        watch = matches[0]
        if not (
            watch.get("worker") == worker
            and watch.get("status") == "watching"
            and watch.get("reason") is None
            and watch.get("awaitingAnswer") is True
            and watch.get("handingOver") is False
        ):
            raise Refused("the current worker has no active PR notification")
    except (ValueError, KeyError, TypeError, AttributeError) as error:
        raise Refused("pr-wake returned invalid status") from error


def run(data):
    if (
        os.environ.get("HARNEXUS_EXECUTION_ENV") == "cloud"
        or os.environ.get("CODEX_ENVIRONMENT_ID")
        or os.environ.get("CLAUDE_CODE_REMOTE") == "true"
    ):
        raise Refused("automatic replies are limited to the local host")
    repo, pr, comment, head, fix, body = request(data)
    check_watch(repo, pr)
    base = f"repos/{repo}"
    pull = f"{base}/pulls/{pr}"
    marker = MARKER.format(comment)
    viewer = api("user")
    bot = api("users/coderabbitai%5Bbot%5D")
    details = api(pull)
    target = api(f"{base}/pulls/comments/{comment}")
    require(
        isinstance(viewer.get("id"), int)
        and viewer.get("id") == details.get("user", {}).get("id"),
        "PR is not authored by the authenticated user",
    )
    require(
        bot.get("login") == "coderabbitai[bot]"
        and bot.get("type") == "Bot"
        and isinstance(bot.get("id"), int),
        "CodeRabbit identity could not be verified",
    )
    require(
        target.get("user", {}).get("id") == bot["id"]
        and target.get("user", {}).get("type") == "Bot",
        "comment is not from CodeRabbit",
    )
    require(
        target.get("id") == comment
        and target.get("pull_request_url") == f"https://api.github.com/{pull}"
        and not target.get("in_reply_to_id"),
        "comment is not a root review comment on the target PR",
    )
    require(
        details.get("state") == "open" and details.get("head", {}).get("sha") == head,
        "PR is closed or head changed",
    )
    if fix is not None:
        require(
            any(c.get("sha") == fix for c in pages(f"{pull}/commits")),
            "fix commit is not in the PR",
        )
        require(
            f"https://github.com/{repo}/commit/{fix}" in body,
            "body must link the fix commit",
        )
    # Fail closed after reservation even on validation failures, to make recovery explicit.
    reserve(repo, comment)
    for existing in pages(f"{pull}/comments"):
        if existing.get("in_reply_to_id") == comment and (
            marker in existing.get("body", "")
            or existing.get("user", {}).get("id") == viewer["id"]
        ):
            raise Refused(
                "a reply from the viewer or the reply marker already exists on GitHub"
            )
    details = api(pull)
    require(
        details.get("user", {}).get("id") == viewer["id"]
        and details.get("state") == "open"
        and details.get("head", {}).get("sha") == head,
        "PR changed during verification",
    )
    check_watch(repo, pr)
    response = api(
        f"{pull}/comments/{comment}/replies", {"body": body + "\n\n" + marker}
    )
    require(
        response.get("in_reply_to_id") == comment
        and response.get("user", {}).get("id") == viewer["id"]
        and marker in response.get("body", ""),
        "reply response could not be verified",
    )
    return response.get("html_url", "")


def main():
    try:
        data = json.load(sys.stdin)
        print(run(data))
    except (
        Refused,
        ValueError,
        OSError,
        subprocess.SubprocessError,
        TypeError,
        AttributeError,
    ) as error:
        print(f"refused or unverified: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
