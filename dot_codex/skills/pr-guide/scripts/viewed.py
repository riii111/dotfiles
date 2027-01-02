import argparse
import hashlib
import json
import re
import subprocess
import sys

QUERY = """
query($owner:String!, $repo:String!, $number:Int!, $endCursor:String) {
  viewer { id login }
  repository(owner:$owner, name:$repo) {
    pullRequest(number:$number) {
      id baseRefOid headRefOid changedFiles
      files(first:100, after:$endCursor) {
        pageInfo { hasNextPage endCursor }
        nodes { path viewerViewedState }
      }
    }
  }
}
"""


def api(query, variables):
    result = subprocess.run(
        ["gh", "api", "--hostname", "github.com", "graphql", "--input", "-"],
        input=json.dumps(dict(query=query, variables=variables)),
        capture_output=True,
        text=True,
        timeout=45,
    )
    if result.returncode:
        raise RuntimeError(result.stderr or "GitHub API failed")
    response = json.loads(result.stdout)
    if response.get("errors"):
        raise RuntimeError(response["errors"])
    return response["data"]


def snapshot(url):
    owner, repo, _, number = url.split("/")[3:]
    args = dict(owner=owner, repo=repo, number=int(number))
    states = {}
    version = None
    while True:
        data = api(QUERY, args)
        pr = data["repository"]["pullRequest"]
        files = pr["files"]
        current = [
            data["viewer"],
            pr["id"],
            pr["headRefOid"],
            pr["baseRefOid"],
            pr["changedFiles"],
        ]
        if version and version != current:
            raise RuntimeError("取得中にPRまたは利用者が変わりました")
        version = current
        for node in files["nodes"]:
            path = node["path"]
            if path in states or node["viewerViewedState"] not in (
                "VIEWED",
                "UNVIEWED",
                "DISMISSED",
            ):
                raise RuntimeError(f"不正なファイル情報 {path!r}")
            states[path] = node["viewerViewedState"]
        if not files["pageInfo"]["hasNextPage"]:
            break
        cursor = files["pageInfo"]["endCursor"]
        if not cursor or cursor == args.get("endCursor"):
            raise RuntimeError("ページを取得できません")
        args["endCursor"] = cursor
    if len(states) != pr["changedFiles"]:
        raise RuntimeError("ファイル一覧が不完全です")
    key = json.dumps([url, version, sorted(states)], sort_keys=True)
    return dict(
        version=hashlib.sha256(key.encode()).hexdigest()[:24],
        viewer=data["viewer"]["login"],
        id=pr["id"],
        head=pr["headRefOid"],
        base=pr["baseRefOid"],
        files=states,
    )


def mark(pr_id, paths):
    variables = {"id": pr_id}
    fields = []
    params = ["$id:ID!"]
    for i, path in enumerate(paths):
        variables[f"p{i}"] = path
        params.append(f"$p{i}:String!")
        fields.append(
            f"f{i}:markFileAsViewed(input:{{pullRequestId:$id,path:$p{i}}}){{clientMutationId}}"
        )
    api("mutation(" + ",".join(params) + "){" + " ".join(fields) + "}", variables)


ERRORS = (
    RuntimeError,
    OSError,
    subprocess.TimeoutExpired,
    ValueError,
    KeyError,
    TypeError,
    AttributeError,
)


def apply(url, version, paths):
    before = snapshot(url)
    if before["version"] != version:
        raise RuntimeError("版が異なります。差分を再確認してください")
    if not paths or any(
        not isinstance(p, str) or p not in before["files"] for p in paths
    ):
        raise ValueError("対象のパスを確認してください")
    selected = list(dict.fromkeys(paths))
    already = [p for p in selected if before["files"][p] == "VIEWED"]
    pending = [p for p in selected if before["files"][p] != "VIEWED"]
    report = dict(already=len(already), marked=0, remaining=pending)
    while pending:
        batch = pending[:50]
        try:
            mark(before["id"], batch)
        except ERRORS as error:
            report["error"] = str(error)
        try:
            after = snapshot(url)
            if after["version"] != version:
                raise RuntimeError("処理中に版が変わりました。差分を再確認してください")
        except ERRORS as error:
            report.update(
                unverified=batch,
                remaining=pending[len(batch) :],
                verificationError=str(error),
            )
            break
        failed = [p for p in batch if after["files"][p] != "VIEWED"]
        report["marked"] += len(batch) - len(failed)
        rest = pending[len(batch) :]
        pending = [p for p in rest if after["files"][p] != "VIEWED"]
        report["already"] += len(rest) - len(pending)
        report["remaining"] = failed + pending
        if "error" in report or failed:
            break
    return report


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("url")
    parser.add_argument("--mark", metavar="VERSION")
    args = parser.parse_args()
    url = args.url.rstrip("/")
    if not re.fullmatch(r"https://github\.com/[\w.-]+/[\w.-]+/pull/[1-9]\d*", url):
        parser.error("GitHub PR URL required")
    try:
        if args.mark:
            paths = json.load(sys.stdin)
            if not isinstance(paths, list):
                raise ValueError("JSON array required")
            result = apply(url, args.mark, paths)
        else:
            result = snapshot(url)
    except ERRORS as error:
        sys.exit(str(error))
    print(json.dumps(result, ensure_ascii=False))
    return int(
        bool(result.get("remaining") or "unverified" in result or "error" in result)
    )


if __name__ == "__main__":
    sys.exit(main())
