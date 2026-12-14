"""Map active harnexus assignments from stdin to scheduled dispatch keys."""

import json
import re
import sys


def issue_key(issue, repositories):
    issue = issue.strip().lower()
    url = re.fullmatch(r"https://github\.com/([^/]+/[^/]+)/issues/(\d+)/?", issue)
    if url:
        issue = f"{url[1]}#{url[2]}"
    elif re.fullmatch(r"#?\d+", issue) and len(repositories) == 1:
        issue = f"{repositories[0].lower()}#{issue.lstrip('#')}"
    issue = issue.removeprefix("gh:")
    if re.fullmatch(r"[a-z0-9-]+/[a-z0-9_.-]+#[1-9]\d*", issue):
        return "gh:" + issue
    if re.fullmatch(r"manual:[a-z0-9-]+", issue):
        return issue
    return None


def assignments(rows):
    if not isinstance(rows, list):
        raise ValueError("expected harnexus autonomy list output")
    owners = {}
    unresolved = []
    for row in rows:
        if row["active"] is False:
            continue
        issues, repos = row["issues"], row["repositories"]
        if (
            row["active"] is not True
            or not isinstance(issues, list)
            or not isinstance(repos, list)
        ):
            raise ValueError("invalid registration")
        thread = row["threadId"]
        for issue in issues:
            key = issue_key(issue, repos)
            if key is None:
                unresolved.append({"threadId": thread, "issue": issue})
            elif thread not in owners.setdefault(key, []):
                owners[key].append(thread)
    return {"owners": owners, "unresolved": unresolved}


if __name__ == "__main__":
    print(json.dumps(assignments(json.load(sys.stdin)), sort_keys=True))
