#!@python@
import json
import re
import subprocess
import sys

GH = "@gh@"
QUERY = """query($repo:String!, $number:Int!) {
  repository(owner:"riii111", name:$repo) {
    nameWithOwner
    pullRequest(number:$number) {
      id number state headRefOid baseRepository { nameWithOwner }
      stackEntry { position }
      stack { id size entries(first:100) {
        totalCount pageInfo { hasNextPage }
        nodes { position pullRequest { number state headRefOid baseRepository { nameWithOwner } } }
      } }
    }
  }
}"""
AUTO = """mutation($id:ID!, $head:GitObjectID!, $method:PullRequestMergeMethod!, $stack:Boolean!) {
  enablePullRequestAutoMerge(input:{pullRequestId:$id, expectedHeadOid:$head, mergeMethod:$method, includeStack:$stack}) {
    pullRequest { id }
  }
}"""
RESULT = """query($repo:String!, $number:Int!) {
  repository(owner:"riii111", name:$repo) {
    nameWithOwner pullRequest(number:$number) { number state headRefOid baseRepository { nameWithOwner } }
  }
}"""


class Refused(Exception):
    pass


def api(args, payload=None):
    result = subprocess.run(
        [GH, "api", "--hostname", "github.com", *args],
        input=None if payload is None else json.dumps(payload),
        text=True,
        capture_output=True,
        timeout=30,
        check=False,
    )
    if result.returncode:
        raise Refused("GitHub request failed; result may be unknown")
    try:
        data = json.loads(result.stdout)
    except ValueError as error:
        raise Refused("GitHub returned an invalid response") from error
    if not isinstance(data, dict) or data.get("errors"):
        raise Refused("GitHub returned an error")
    return data


def graphql(query, variables):
    return api(["graphql", "--input", "-"], {"query": query, "variables": variables})[
        "data"
    ]


def validate_request(request):
    if not isinstance(request, dict) or set(request) != {
        "repo",
        "operation",
        "method",
        "targets",
    }:
        raise Refused("expected repo, operation, method and targets")
    repo, operation, method, targets = (
        request[key] for key in ("repo", "operation", "method", "targets")
    )
    if (
        not isinstance(repo, str)
        or not re.fullmatch(r"riii111/[A-Za-z0-9_.-]+", repo)
        or repo.endswith(".git")
    ):
        raise Refused("only an explicit riii111 repository is allowed")
    if operation not in ("merge", "auto") or method not in (
        "merge",
        "squash",
        "rebase",
    ):
        raise Refused("invalid operation or merge method")
    if not isinstance(targets, list) or not targets or len(targets) > 100:
        raise Refused("explicit targets are required")
    for target in targets:
        if not isinstance(target, dict) or set(target) != {"number", "head"}:
            raise Refused("each target must contain number and head")
        if type(target["number"]) is not int or target["number"] <= 0:
            raise Refused("invalid pull request number")
        if not isinstance(target["head"], str) or not re.fullmatch(
            r"[0-9a-f]{40}", target["head"]
        ):
            raise Refused("a full head SHA is required")
    if len({target["number"] for target in targets}) != len(targets):
        raise Refused("duplicate targets")


def snapshot(request):
    repo = request["repo"]
    number = request["targets"][-1]["number"]
    result = graphql(QUERY, {"repo": repo.split("/")[1], "number": number})[
        "repository"
    ]
    if not result or result["nameWithOwner"].lower() != repo.lower():
        raise Refused("base repository is unknown or changed")
    pr = result["pullRequest"]
    if not pr or pr["number"] != number or pr["state"] != "OPEN":
        raise Refused("target pull request is unavailable or not open")
    if pr["baseRepository"]["nameWithOwner"].lower() != repo.lower():
        raise Refused("base owner is not the requested repository")
    stack, entry = pr["stack"], pr["stackEntry"]
    if stack is None and entry is None:
        actual = [{"number": number, "head": pr["headRefOid"]}]
    elif stack and entry:
        entries = stack["entries"]
        nodes = entries["nodes"]
        if (
            entries["pageInfo"]["hasNextPage"]
            or entries["totalCount"] != stack["size"]
            or len(nodes) != stack["size"]
        ):
            raise Refused("complete stack is unavailable")
        nodes = sorted(nodes, key=lambda node: node["position"])
        if [node["position"] for node in nodes] != list(range(1, stack["size"] + 1)):
            raise Refused("stack positions are incomplete")
        position = entry["position"]
        if (
            not 1 <= position <= len(nodes)
            or nodes[position - 1]["pullRequest"]["number"] != number
        ):
            raise Refused("stack target is inconsistent")
        actual = []
        for node in nodes[:position]:
            item = node["pullRequest"]
            if (
                not item
                or item["baseRepository"]["nameWithOwner"].lower() != repo.lower()
            ):
                raise Refused("stack repository is unknown or changed")
            if item["state"] == "OPEN":
                actual.append({"number": item["number"], "head": item["headRefOid"]})
            elif item["state"] != "MERGED":
                raise Refused("stack contains an unmerged closed pull request")
    else:
        raise Refused("stack membership is incomplete")
    if actual != request["targets"]:
        raise Refused("targets or head SHAs changed")
    return {"id": pr["id"], "targets": actual, "stack": stack is not None}


def execute(request):
    validate_request(request)
    before = snapshot(request)
    if snapshot(request) != before:
        raise Refused("target changed before submission")
    top = request["targets"][-1]
    if request["operation"] == "auto":
        result = graphql(
            AUTO,
            {
                "id": before["id"],
                "head": top["head"],
                "method": request["method"].upper(),
                "stack": before["stack"],
            },
        )
        if result["enablePullRequestAutoMerge"]["pullRequest"]["id"] != before["id"]:
            raise Refused("auto-merge result is unknown")
        outcome = {"status": "auto_merge_requested"}
    else:
        endpoint = f"repos/{request['repo']}/pulls/{top['number']}/merge-async"
        outcome = api(
            ["-X", "PUT", endpoint, "--input", "-"],
            {
                "sha": top["head"],
                "merge_method": request["method"],
                "merge_action": "default",
                "bypass_rules": False,
            },
        )
    observed = []
    verification = "matched"
    try:
        for target in before["targets"]:
            repo = graphql(
                RESULT,
                {"repo": request["repo"].split("/")[1], "number": target["number"]},
            )["repository"]
            if not repo or repo["nameWithOwner"].lower() != request["repo"].lower():
                raise Refused("base repository changed")
            item = repo["pullRequest"]
            if (
                not item
                or item["number"] != target["number"]
                or item["baseRepository"]["nameWithOwner"].lower()
                != request["repo"].lower()
            ):
                raise Refused("target repository changed")
            observed.append(
                {
                    "number": item["number"],
                    "head": item["headRefOid"],
                    "state": item["state"],
                }
            )
        if any(
            actual["head"] != expected["head"]
            for actual, expected in zip(observed, before["targets"])
        ):
            verification = "failed: head changed"
    except (Refused, KeyError, TypeError, OSError, subprocess.TimeoutExpired) as error:
        verification = f"failed: {error}"
    return {
        "request": outcome,
        "targets": before["targets"],
        "observed": observed,
        "verification": verification,
        "note": "Submission is not completion. Do not resend; inspect GitHub. Lower stack heads are not atomically fixed.",
    }


def main():
    if len(sys.argv) != 1:
        raise Refused("pass one JSON request on standard input")
    request = json.load(sys.stdin)
    result = execute(request)
    print(json.dumps(result))
    if result["verification"] != "matched":
        sys.exit(2)


if __name__ == "__main__":
    try:
        main()
    except (
        Refused,
        KeyError,
        TypeError,
        ValueError,
        OSError,
        subprocess.TimeoutExpired,
    ) as error:
        print(f"refused or result unknown: {error}", file=sys.stderr)
        sys.exit(1)
