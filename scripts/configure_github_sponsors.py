"""
Enable the repository Sponsor button across the `TypenApp` GitHub organisation
(`https://github.com/TypenApp`).

The button is driven by `.github/FUNDING.yml`, which points at
https://typen.org/donate. This script sets `hasSponsorshipsEnabled: true` on
every `TypenApp` repository and prints the funding links GitHub resolved.

Usage:
    python scripts/configure_github_sponsors.py [--org TypenApp]
"""

from __future__ import annotations

import argparse
import os
import subprocess
from typing import Any

import httpx

ORG_DEFAULT = "TypenApp"
REPOS_DEFAULT = [".github", "typen", "language-data", "model-resources", "docs"]


def get_github_token() -> str:
    env_tok = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if env_tok:
        return env_tok.strip()
    proc = subprocess.run(
        ["git", "credential", "fill"],
        input=b"protocol=https\nhost=github.com\n\n",
        capture_output=True,
        check=True,
    )
    for line in proc.stdout.decode("utf-8", errors="replace").splitlines():
        if line.startswith("password="):
            return line.split("=", 1)[1].strip()
    raise RuntimeError("Could not obtain GitHub token from GITHUB_TOKEN or git credential fill")


def _graphql(client: httpx.Client, query: str, variables: dict[str, Any] | None = None) -> dict[str, Any]:
    resp = client.post(
        "https://api.github.com/graphql",
        json={"query": query, "variables": variables or {}},
    )
    resp.raise_for_status()
    return dict(resp.json())


def enable_repo_sponsorships(
    client: httpx.Client,
    org: str = ORG_DEFAULT,
    repos: list[str] | None = None,
) -> list[dict[str, Any]]:
    target_repos = repos or REPOS_DEFAULT
    results: list[dict[str, Any]] = []
    for name in target_repos:
        q_repo = """
        query($owner: String!, $name: String!) {
          repository(owner: $owner, name: $name) {
            id
            name
          }
        }
        """
        r_info = _graphql(client, q_repo, {"owner": org, "name": name})
        repo_node = (r_info.get("data") or {}).get("repository")
        if not repo_node:
            continue

        mut = """
        mutation($repoId: ID!, $discussions: Boolean!) {
          updateRepository(input: {
            repositoryId: $repoId,
            hasSponsorshipsEnabled: true,
            hasDiscussionsEnabled: $discussions
          }) {
            repository {
              name
              hasSponsorshipsEnabled
              hasDiscussionsEnabled
              fundingLinks {
                platform
                url
              }
            }
          }
        }
        """
        updated = _graphql(
            client,
            mut,
            {
                "repoId": repo_node["id"],
                "discussions": name in ("typen", ".github"),
            },
        )
        repo_state = ((updated.get("data") or {}).get("updateRepository") or {}).get("repository") or {}
        results.append(repo_state)
        print(
            f"[{org}/{name}] hasSponsorshipsEnabled={repo_state.get('hasSponsorshipsEnabled')} "
            f"fundingLinks={repo_state.get('fundingLinks')}"
        )
    return results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--org", default=ORG_DEFAULT, help="GitHub organisation handle")
    args = parser.parse_args(argv)

    token = get_github_token()
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    with httpx.Client(headers=headers, timeout=30.0) as client:
        enable_repo_sponsorships(client, org=args.org)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
