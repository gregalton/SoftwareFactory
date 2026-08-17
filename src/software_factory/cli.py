"""``factory`` — the command line for the shop floor."""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from .config import ConfigError, load_config
from .git_ops import GitHubClient, describe_token_requirements
from .orchestrator import Factory
from .pipeline import Pipeline


def _setup_logging(level: str) -> None:
    logging.basicConfig(
        level=getattr(logging, level, logging.INFO),
        format="%(asctime)s  %(name)-16s  %(message)s",
        datefmt="%H:%M:%S",
    )


def _read_issue(args: argparse.Namespace, config) -> tuple[str, str]:
    """Resolve the work order from a spec file, an issue number, or stdin."""
    if args.spec:
        path = Path(args.spec)
        if not path.is_file():
            raise ConfigError(f"spec file not found: {path}")
        return f"spec:{path.name}", path.read_text(encoding="utf-8")

    if args.issue:
        token = config.pull_request_token()
        repository = config.github_repository()
        if not token or not repository:
            raise ConfigError(
                "reading a GitHub issue needs PULL_REQUEST_TOKEN and "
                "GITHUB_REPOSITORY.\n" + describe_token_requirements()
            )
        issue = GitHubClient(token=token, repository=repository).get_issue(int(args.issue))
        body = f"# {issue.get('title', '')}\n\n{issue.get('body') or ''}"
        return f"issue-{args.issue}", body

    if args.text:
        return "adhoc", args.text

    if not sys.stdin.isatty():
        piped = sys.stdin.read()
        if piped.strip():
            return "adhoc", piped

    raise ConfigError("give the factory work: --spec FILE, --issue N, or --text '...'")


def _preflight(config) -> None:
    """Fail fast and legibly on missing credentials, before any work starts."""
    import os

    missing = sorted(
        {
            agent.api_key_env
            for agent in config.agents.values()
            if not os.getenv(agent.api_key_env)
        }
    )
    if missing:
        raise ConfigError(
            "missing API key(s): "
            + ", ".join(missing)
            + ".\nCopy .env.example to .env and fill them in, then re-run "
            "`factory config` to confirm."
        )


def cmd_run(args: argparse.Namespace) -> int:
    config = load_config(args.root)
    _setup_logging(args.log_level or config.log_level)
    _preflight(config)
    issue_ref, issue_body = _read_issue(args, config)

    factory = Factory(config)
    report = factory.run(
        issue_ref=issue_ref,
        issue_body=issue_body,
        branch=args.branch,
        skip_engineer=args.skip_engineer,
        open_pr=not args.no_pr,
    )

    print("\n" + "=" * 72)
    print(f"run {report.run_id}  —  {report.issue_ref}")
    print(f"phase:    {report.phase}")
    print(f"verdict:  {report.verdict}")
    print(f"cycles:   {report.tdd_cycles} TDD, {report.rework_rounds} rework")
    print(f"PR:       {report.pull_request_url or '(none)'}")
    print(f"merged:   {report.merged}")
    tokens = report.tokens()
    print(f"tokens:   {tokens['input']} in / {tokens['output']} out")
    if report.blocked_on:
        print(f"blocked:  {report.blocked_on}")
    for note in report.notes:
        print(f"  - {note}")
    print("=" * 72)
    return 0 if report.verdict == "approve" or report.merged else 1


def cmd_engineer(args: argparse.Namespace) -> int:
    """Send the Engineer to the lunch room without running a build."""
    config = load_config(args.root)
    _setup_logging(args.log_level or config.log_level)
    pipeline = Pipeline(config.pipeline_dir)
    pipeline.ensure()
    result = Factory(config, pipeline=pipeline).run_engineer()
    print(result.artifact or "(the Engineer had nothing to say)")
    return 0


def cmd_config(args: argparse.Namespace) -> int:
    """Show the resolved configuration — the fastest way to debug a bad .env."""
    config = load_config(args.root)
    print(f"factory root:   {config.root}")
    print(f"target repo:    {config.target_repo}")
    print(f"pipeline dir:   {config.pipeline_dir}")
    print(f"test command:   {config.test_command}")
    print(f"max TDD cycles: {config.max_tdd_cycles}")
    print(f"human approval: {config.require_human_approval}")
    print(f"PR token set:   {bool(config.pull_request_token())}")
    print(f"repository:     {config.github_repository() or '(from git origin)'}")
    print("\nagents")
    for role, agent in config.agents.items():
        import os

        key_present = bool(os.getenv(agent.api_key_env))
        print(
            f"  {role:<16} {agent.provider:<10} {agent.model:<22} "
            f"temp={agent.temperature:<4} key={'set' if key_present else 'MISSING'}"
        )
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    """Report where the current run stands, straight out of .pipelines/."""
    config = load_config(args.root)
    pipeline = Pipeline(config.pipeline_dir)
    state = pipeline.read_state()
    if not state:
        print("no active run — .pipelines/ is empty")
        return 0
    print(f"run {state.get('run_id')}  issue {state.get('issue_ref')}")
    print(f"phase: {state.get('phase')}  verdict: {state.get('verdict', '(none)')}")
    print(f"tdd cycles: {state.get('tdd_cycles', 0)}  rework: {state.get('rework_rounds', 0)}")
    print("\napprovals")
    for gate, record in (state.get("approvals") or {}).items():
        print(f"  {gate:<32} {'yes' if record.get('approved') else 'no':<4} {record.get('note', '')}")
    print("\nartifacts")
    for key in ("issue", "policies", "plan", "tests", "implementation", "review", "engineer"):
        mark = "x" if pipeline.exists(key) else " "
        print(f"  [{mark}] {pipeline.path(key).name}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="factory",
        description="A test-driven, multi-agent software factory.",
    )
    parser.add_argument("--root", type=Path, default=None, help="factory root (contains factory.yaml)")
    parser.add_argument("--log-level", default=None, help="DEBUG | INFO | WARNING")
    sub = parser.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", help="run one work order through the line")
    source = run.add_mutually_exclusive_group()
    source.add_argument("--spec", help="path to a spec file")
    source.add_argument("--issue", help="GitHub issue number")
    source.add_argument("--text", help="the work order as inline text")
    run.add_argument("--branch", default=None, help="branch name (default: factory/<issue>-<run>)")
    run.add_argument("--no-pr", action="store_true", help="review locally, do not touch GitHub")
    run.add_argument("--skip-engineer", action="store_true", help="skip the retrospective")
    run.set_defaults(func=cmd_run)

    eng = sub.add_parser("engineer", help="send the Engineer to look at the factory")
    eng.set_defaults(func=cmd_engineer)

    cfg = sub.add_parser("config", help="show the resolved configuration")
    cfg.set_defaults(func=cmd_config)

    sta = sub.add_parser("status", help="show the current run's pipeline state")
    sta.set_defaults(func=cmd_status)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except ConfigError as exc:
        print(f"configuration error: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("\ninterrupted — .pipelines/ still holds the run state", file=sys.stderr)
        return 130


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
