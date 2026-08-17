"""Git and GitHub operations for the factory line.

The Reviewer is the only station that touches the remote. It pushes the work
branch, opens the pull request, and posts its findings as a PR review — which
is why the repository needs a ``PULL_REQUEST_TOKEN`` with Contents, Pull
requests, and Issues read/write on the target repo. Merging stays behind the
human approval gate.
"""

from __future__ import annotations

import json
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

GITHUB_API = "https://api.github.com"


class GitError(RuntimeError):
    pass


def _git(repo: Path, *args: str, check: bool = True) -> str:
    proc = subprocess.run(  # noqa: S603
        ["git", *args], cwd=repo, capture_output=True, text=True
    )
    if check and proc.returncode != 0:
        raise GitError(f"git {' '.join(args)} failed: {proc.stderr.strip()}")
    return proc.stdout.strip()


@dataclass
class GitRepo:
    """Local git operations against the target repository."""

    root: Path

    def current_branch(self) -> str:
        return _git(self.root, "rev-parse", "--abbrev-ref", "HEAD")

    def default_branch(self) -> str:
        try:
            ref = _git(self.root, "symbolic-ref", "refs/remotes/origin/HEAD")
            return ref.rsplit("/", 1)[-1]
        except GitError:
            for name in ("main", "master"):
                if _git(self.root, "branch", "--list", name, check=False):
                    return name
            return "main"

    def is_dirty(self) -> bool:
        return bool(_git(self.root, "status", "--porcelain", check=False))

    def create_branch(self, name: str) -> str:
        _git(self.root, "checkout", "-B", name)
        return name

    def commit_all(self, message: str) -> str | None:
        _git(self.root, "add", "-A")
        if not _git(self.root, "diff", "--cached", "--name-only", check=False):
            return None
        _git(self.root, "commit", "-m", message)
        return _git(self.root, "rev-parse", "HEAD")

    def diff_against(self, base: str) -> str:
        return _git(self.root, "diff", f"{base}...HEAD", check=False)

    def changed_files(self, base: str) -> list[str]:
        out = _git(self.root, "diff", "--name-only", f"{base}...HEAD", check=False)
        return [line for line in out.splitlines() if line.strip()]

    def remote_url(self) -> str:
        return _git(self.root, "remote", "get-url", "origin", check=False)

    def slug(self) -> str | None:
        """Return ``owner/repo`` parsed from the origin remote."""
        url = self.remote_url()
        match = re.search(r"github\.com[:/](?P<owner>[^/]+)/(?P<repo>[^/.]+)", url)
        return f"{match['owner']}/{match['repo']}" if match else None

    def push(self, branch: str, token: str | None = None) -> str:
        """Push a branch, injecting the PAT into the URL when one is supplied."""
        if token:
            slug = self.slug()
            if not slug:
                raise GitError("cannot determine owner/repo from the origin remote")
            url = f"https://x-access-token:{token}@github.com/{slug}.git"
            return _git(self.root, "push", "--set-upstream", url, f"HEAD:{branch}")
        return _git(self.root, "push", "--set-upstream", "origin", f"HEAD:{branch}")


@dataclass
class GitHubClient:
    """The slice of the GitHub API the factory needs."""

    token: str
    repository: str

    def _request(self, method: str, path: str, body: dict[str, Any] | None = None) -> Any:
        import httpx

        headers = {
            "Authorization": f"Bearer {self.token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        url = f"{GITHUB_API}{path}"
        response = httpx.request(
            method, url, headers=headers, json=body, timeout=60.0
        )
        if response.status_code >= 400:
            raise GitError(
                f"GitHub {method} {path} -> {response.status_code}: {response.text[:500]}"
            )
        return response.json() if response.content else {}

    # -- issues -------------------------------------------------------------

    def get_issue(self, number: int) -> dict[str, Any]:
        return self._request("GET", f"/repos/{self.repository}/issues/{number}")

    def comment_on_issue(self, number: int, body: str) -> dict[str, Any]:
        return self._request(
            "POST", f"/repos/{self.repository}/issues/{number}/comments", {"body": body}
        )

    # -- pull requests ------------------------------------------------------

    def open_pull_request(
        self, *, title: str, head: str, base: str, body: str, draft: bool = False
    ) -> dict[str, Any]:
        return self._request(
            "POST",
            f"/repos/{self.repository}/pulls",
            {"title": title, "head": head, "base": base, "body": body, "draft": draft},
        )

    def find_pull_request(self, head_branch: str) -> dict[str, Any] | None:
        owner = self.repository.split("/")[0]
        results = self._request(
            "GET", f"/repos/{self.repository}/pulls?state=open&head={owner}:{head_branch}"
        )
        return results[0] if results else None

    def post_review(
        self, number: int, *, body: str, verdict: str = "comment"
    ) -> dict[str, Any]:
        """Post a PR review. ``verdict`` maps the factory's vocabulary to GitHub's."""
        event = {
            "approve": "APPROVE",
            "request_changes": "REQUEST_CHANGES",
            "reject": "REQUEST_CHANGES",
            "comment": "COMMENT",
        }.get(verdict, "COMMENT")
        return self._request(
            "POST",
            f"/repos/{self.repository}/pulls/{number}/reviews",
            {"body": body, "event": event},
        )

    def merge_pull_request(
        self, number: int, *, method: str = "squash", title: str | None = None
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {"merge_method": method}
        if title:
            payload["commit_title"] = title
        return self._request("PUT", f"/repos/{self.repository}/pulls/{number}/merge", payload)


def describe_token_requirements() -> str:
    """Human-readable reminder, used in CLI error messages."""
    return json.dumps(
        {
            "env_var": "PULL_REQUEST_TOKEN",
            "type": "fine-grained personal access token",
            "scopes": {
                "Contents": "Read and write",
                "Pull requests": "Read and write",
                "Issues": "Read and write",
            },
        },
        indent=2,
    )
