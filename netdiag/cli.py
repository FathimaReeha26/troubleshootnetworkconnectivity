"""Command-line interface for netdiag."""

from __future__ import annotations

import argparse
import json
import platform
import sys
from typing import Any, Callable, Sequence

from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from netdiag.checks import CHECK_ORDER, get_check
from netdiag.models import CheckResult, CheckStatus, DiagnosisReport
from netdiag.platform.net import run_command
from netdiag.runner import DiagnosticRunner

STATUS_STYLES: dict[CheckStatus, str] = {
    CheckStatus.PASS: "bold green",
    CheckStatus.WARN: "bold yellow",
    CheckStatus.FAIL: "bold red",
    CheckStatus.SKIPPED: "dim cyan",
}


def _extract_key_metric(result: CheckResult) -> str:
    """Format the primary metric for the summary table."""
    m = result.metrics
    if result.name == "interfaces":
        return f"{m.get('active_non_loopback_count', 0)} active"
    if result.name == "gateway":
        gw = m.get("gateway") or "none"
        lat = m.get("latency_ms")
        loss = m.get("packet_loss_pct")
        return f"{gw} ({lat} ms, {loss}% loss)" if lat is not None else f"{gw} ({loss}% loss)"
    if result.name == "ip_reachability":
        lat = m.get("avg_latency_ms")
        loss = m.get("packet_loss_pct")
        return f"{lat} ms, {loss}% loss" if lat is not None else f"{loss}% loss"
    if result.name == "dns":
        sys_ms = m.get("system_avg_ms")
        pub_ms = m.get("public_avg_ms")
        return f"sys: {sys_ms} ms | 1.1.1.1: {pub_ms} ms"
    if result.name == "routing_mtu":
        gw = m.get("gateway") or "none"
        mtu_ok = "MTU OK" if m.get("large_df_ok") else "DF fail"
        return f"{gw} ({mtu_ok})"
    if result.name == "http":
        code = m.get("status_code")
        avg_ms = m.get("avg_ms")
        return f"HTTP {code} ({avg_ms} ms)" if code is not None else f"failed ({avg_ms} ms)"
    if result.name == "proxy_vpn":
        if not m.get("active"):
            return "none"
        parts = []
        if m.get("proxy_env"):
            parts.append(f"{len(m['proxy_env'])} proxy")
        if m.get("vpn_interfaces"):
            parts.append(f"{len(m['vpn_interfaces'])} VPN")
        return ", ".join(parts)
    if result.name == "traceroute":
        return f"{m.get('hop_count', 0)} hops"
    return ""


def render_report(
    report: DiagnosisReport,
    console: Console,
    verbose: bool = False,
) -> None:
    """Render a DiagnosisReport to the terminal using rich."""
    table = Table(title="netdiag Connectivity Report", show_lines=False)
    table.add_column("Check", style="bold")
    table.add_column("Status", justify="center")
    table.add_column("Key Metric")
    table.add_column("Details")
    if verbose:
        table.add_column("Time (ms)", justify="right")

    for res in report.results:
        style = STATUS_STYLES.get(res.status, "")
        status_cell = f"[{style}]{res.status.value}[/{style}]"
        row = [
            res.name,
            status_cell,
            _extract_key_metric(res),
            res.message,
        ]
        if verbose:
            row.append(f"{res.duration_ms:.1f}")
        table.add_row(*row)

    console.print(table)

    if report.likely_cause_layer:
        console.print(
            Panel(
                f"[bold red]{report.likely_cause_layer}[/bold red]: {report.likely_cause}",
                title="Likely cause",
                border_style="red",
            )
        )
    elif report.exit_code == 1:
        console.print(
            Panel(
                "No hard failures detected, but one or more checks reported warnings.",
                title="Likely cause",
                border_style="yellow",
            )
        )
    else:
        console.print(
            Panel(
                "All checks passed. No connectivity issues detected.",
                title="Likely cause",
                border_style="green",
            )
        )

    if report.suggested_next_steps:
        steps_text = "\n".join(f"• {step}" for step in report.suggested_next_steps)
        console.print(Panel(steps_text, title="Suggested next steps", border_style="cyan"))

    if verbose:
        for res in report.results:
            if res.raw_output:
                console.print(
                    Panel(
                        res.raw_output,
                        title=f"Raw output: {res.name} ({res.duration_ms:.1f} ms)",
                        border_style="dim",
                    )
                )


def _exit_code_for_result(result: CheckResult) -> int:
    if result.status == CheckStatus.FAIL:
        return 2
    if result.status == CheckStatus.WARN:
        return 1
    return 0


def _get_fix_action(check_name: str) -> tuple[str, list[str] | None]:
    """Return (human description, optional safe OS command) for `netdiag fix`."""
    system = platform.system().lower()
    if check_name == "dns":
        if system == "windows":
            return ("Flush local DNS resolver cache (ipconfig /flushdns)", ["ipconfig", "/flushdns"])
        if system == "darwin":
            return ("Flush macOS DNS cache (dscacheutil -flushcache)", ["dscacheutil", "-flushcache"])
        return ("Restart/flush systemd-resolved cache (resolvectl flush-caches)", ["resolvectl", "flush-caches"])
    if check_name == "gateway":
        if system == "windows":
            return ("Renew DHCP lease (ipconfig /renew)", ["ipconfig", "/renew"])
        return ("Manual check required: verify router link or renew DHCP lease with dhclient/nmcli.", None)
    return (f"No automated command for '{check_name}'; follow the suggested next steps manually.", None)


def _handle_fix(
    check_name: str,
    runner: DiagnosticRunner,
    console: Console,
    assume_yes: bool = False,
    input_fn: Callable[[str], str] = input,
) -> int:
    """Run the target check, show suggested fix, and ask for confirmation before acting."""
    try:
        canonical = get_check(check_name).name
    except KeyError as exc:
        console.print(f"[bold red]Error:[/bold red] {exc}")
        return 2

    res = runner.run_single(canonical)
    console.print(f"[bold]Check:[/bold] {res.name} ([{STATUS_STYLES[res.status]}]{res.status.value}[/])")
    console.print(f"[bold]Finding:[/bold] {res.message}")
    if res.suggestion:
        console.print(f"[bold]Suggestion:[/bold] {res.suggestion}")

    if res.status == CheckStatus.PASS:
        console.print("[green]Check already passes; no changes needed.[/green]")
        return 0

    action_desc, cmd = _get_fix_action(canonical)
    console.print(f"[bold]Proposed action:[/bold] {action_desc}")
    if not cmd:
        return _exit_code_for_result(res)

    if not assume_yes:
        reply = input_fn("Apply this fix? [y/N]: ").strip().lower()
        if reply not in ("y", "yes"):
            console.print("[yellow]Aborted. No system settings were changed.[/yellow]")
            return _exit_code_for_result(res)

    cmd_res = run_command(cmd, timeout=15.0)
    if cmd_res.returncode == 0:
        console.print(f"[green]Applied:[/green] {' '.join(cmd)}")
        if cmd_res.stdout.strip():
            console.print(cmd_res.stdout.strip())
        return 0
    console.print(f"[red]Command failed (exit {cmd_res.returncode}):[/red] {cmd_res.combined}")
    return 2


def build_parser() -> argparse.ArgumentParser:
    """Build the argparse parser for netdiag."""
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--json", action="store_true", dest="as_json", help="Output JSON")
    common.add_argument("--verbose", action="store_true", help="Show raw command output and timings")

    parser = argparse.ArgumentParser(
        prog="netdiag",
        description="Network connectivity diagnostic tool.",
        parents=[common],
    )
    subparsers = parser.add_subparsers(dest="command")

    p_check = subparsers.add_parser("check", help="Run a single diagnostic check", parents=[common])
    p_check.add_argument("name", help=f"Check name ({', '.join(CHECK_ORDER)})")
    p_check.add_argument("target", nargs="?", help="Optional URL or host for the check")

    p_trace = subparsers.add_parser("trace", help="Run traceroute to a host", parents=[common])
    p_trace.add_argument("host", help="Destination host or IP")

    p_fix = subparsers.add_parser("fix", help="Show and optionally apply a fix", parents=[common])
    p_fix.add_argument("check", help=f"Check name ({', '.join(CHECK_ORDER)})")
    p_fix.add_argument("--yes", "-y", action="store_true", help="Confirm fix without prompt")

    p_serve = subparsers.add_parser("serve", help="Start the local web API server", parents=[common])
    p_serve.add_argument("--host", default="127.0.0.1", help="Bind host (default: 127.0.0.1)")
    p_serve.add_argument("--port", type=int, default=8000, help="Bind port (default: 8000)")
    p_serve.add_argument("--db", default="netdiag.db", help="SQLite database path")
    p_serve.add_argument(
        "--auth-token",
        default=None,
        help="Bearer token (required when binding to a non-loopback address)",
    )
    p_serve.add_argument(
        "--sample",
        action="store_true",
        help="Enable opt-in background gateway/DNS sampler",
    )
    p_serve.add_argument(
        "--sample-interval",
        type=float,
        default=30.0,
        help="Sampler interval in seconds (default: 30)",
    )
    p_serve.add_argument(
        "--retention-days",
        type=int,
        default=7,
        help="Retention period in days for sampled metrics (default: 7)",
    )

    return parser


def main(
    argv: Sequence[str] | None = None,
    runner: DiagnosticRunner | None = None,
    console: Console | None = None,
    input_fn: Callable[[str], str] = input,
) -> int:
    """CLI entry point returning process exit code."""
    parser = build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)
    console = console or Console()
    runner = runner or DiagnosticRunner()

    if args.command == "check":
        try:
            chk = get_check(args.name)
        except KeyError as exc:
            if args.as_json:
                print(json.dumps({"error": str(exc)}))
            else:
                console.print(f"[bold red]Error:[/bold red] {exc}")
            return 2

        kwargs: dict[str, Any] = {}
        if args.target:
            if chk.name == "http":
                kwargs["url"] = args.target
            elif chk.name == "dns":
                kwargs["domains"] = [args.target]
            else:
                kwargs["target"] = args.target
                kwargs["host"] = args.target

        res = runner.run_single(chk.name, **kwargs)
        if args.as_json:
            print(json.dumps(res.to_dict(), indent=2))
        else:
            report = DiagnosisReport(
                results=[res],
                likely_cause=res.message if res.status == CheckStatus.FAIL else None,
                likely_cause_layer=res.name if res.status == CheckStatus.FAIL else None,
                suggested_next_steps=[res.suggestion] if res.suggestion and res.status in (CheckStatus.FAIL, CheckStatus.WARN) else [],
                exit_code=_exit_code_for_result(res),
            )
            render_report(report, console=console, verbose=args.verbose)
        return _exit_code_for_result(res)

    if args.command == "trace":
        res = runner.run_single("traceroute", host=args.host)
        if args.as_json:
            print(json.dumps(res.to_dict(), indent=2))
        else:
            report = DiagnosisReport(
                results=[res],
                likely_cause=res.message if res.status == CheckStatus.FAIL else None,
                likely_cause_layer=res.name if res.status == CheckStatus.FAIL else None,
                suggested_next_steps=[res.suggestion] if res.suggestion and res.status != CheckStatus.PASS else [],
                exit_code=_exit_code_for_result(res),
            )
            render_report(report, console=console, verbose=args.verbose)
        return _exit_code_for_result(res)

    if args.command == "fix":
        return _handle_fix(
            args.check,
            runner=runner,
            console=console,
            assume_yes=bool(getattr(args, "yes", False)),
            input_fn=input_fn,
        )

    if args.command == "serve":
        loopback_hosts = {"127.0.0.1", "localhost", "::1"}
        if args.host not in loopback_hosts and not args.auth_token:
            console.print(
                "[bold red]Error:[/bold red] --auth-token is required when binding outside 127.0.0.1."
            )
            return 2
        try:
            import uvicorn
            from netdiag.api.app import create_app
            from netdiag.storage import Storage
        except ImportError as exc:
            console.print(
                f"[bold red]Error:[/bold red] Web API dependencies missing ({exc}). Install with `pip install -e .[api]`."
            )
            return 2

        storage = Storage(args.db)
        sampler = None
        if getattr(args, "sample", False):
            from netdiag.sampler import BackgroundSampler

            sampler = BackgroundSampler(
                storage=storage,
                adapter=runner.adapter,
                interval_seconds=args.sample_interval,
                retention_days=args.retention_days,
            )
        app = create_app(
            runner=runner,
            storage=storage,
            auth_token=args.auth_token,
            sampler=sampler,
        )
        if sampler is not None:
            sampler._on_status_change = app.state.status_broker.publish
        console.print(f"[green]Starting netdiag API on http://{args.host}:{args.port}[/green]")
        uvicorn.run(app, host=args.host, port=args.port)
        return 0

    report = runner.run_all()
    if args.as_json:
        print(json.dumps(report.to_dict(), indent=2))
    else:
        render_report(report, console=console, verbose=args.verbose)
    return report.exit_code


if __name__ == "__main__":
    sys.exit(main())
