"""ssh-mcp: SSH to James's servers for Hermes Agent, split into a read tool and a run tool.

James, 2026-12-28: "add all of my servers as ssh hosts to hermes", then chose
"SSH through gated read/run tools": read-only commands run unattended, any
other command asks him first. Hermes gives each tool its own trust level:

  list_hosts  the servers, what each one is, who logs in       (readOnlyHint)
  ssh_read    one read-only command from a fixed allow-list     (readOnlyHint)
  ssh_run     any command, run as written                       (no hint)

Hermes lists ssh_read under a `trust: full` entry and ssh_run under a
`trust: untrusted` one, so ssh_run waits for James every time and is refused
in an unattended run. The private key lives only in this pod.

ssh_read checks the command here, before anything is sent:
  - no shell syntax at all: no ; & | ` $ < > ( ) { } \\ or newline;
  - the first word is an allowed program, and programs with write modes
    (systemctl, docker, qm, zpool, git, ...) only with a listed subcommand;
  - flags that write (find -delete, journalctl --vacuum-*, dmesg -c, ...) are
    refused, and so are paths that look like credentials;
  - the words are shell-quoted again before ssh hands them to the remote
    shell, so the remote side runs exactly that one program.

Environment:
  SSH_CONFIG         ssh_config with one Host block per server (required)
  SSH_HOSTS          comma-separated `name=description` list, in order
  MCP_ALLOWED_HOSTS  comma-separated Host headers to accept
"""

from __future__ import annotations

import os
import re
import shlex
import subprocess

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings
from mcp_types import ToolAnnotations

SSH_CONFIG = os.environ.get("SSH_CONFIG", "/etc/ssh-mcp/ssh_config")
MAX_OUTPUT = 64 * 1024
DEFAULT_TIMEOUT = 60
MAX_TIMEOUT = 600


def _hosts() -> dict[str, str]:
    hosts: dict[str, str] = {}
    for entry in os.environ.get("SSH_HOSTS", "").split(","):
        name, _, desc = entry.partition("=")
        if name.strip():
            hosts[name.strip()] = desc.strip()
    return hosts


HOSTS = _hosts()

# Shell syntax of any kind: ssh_read runs one program with literal arguments.
SHELL_CHARS = re.compile(r"[;&|`$<>(){}\\\n\r]")

# Programs that only read, with any arguments not refused below.
PLAIN = {
    "cat", "head", "tail", "grep", "egrep", "zgrep", "wc", "ls", "stat", "file", "find", "du",
    "df", "free", "uptime", "uname", "hostname", "id", "whoami", "who", "w", "last", "date", "ps",
    "pgrep", "top", "vmstat", "iostat", "mpstat", "lsblk", "blkid", "findmnt", "lscpu", "lsusb",
    "lspci", "sensors", "ss", "netstat", "ping", "dig", "nslookup", "host", "getent", "journalctl",
    "dmesg", "smartctl", "ip", "pveversion", "nixos-version", "sw_vers", "readlink", "realpath",
    "md5sum", "sha256sum", "which",
}

# Programs with write modes: only these subcommands (the first word that is
# not a flag, or one of the listed flags).
SUBCOMMANDS = {
    "systemctl": {"status", "is-active", "is-enabled", "is-failed", "list-units", "list-timers",
                  "list-unit-files", "list-dependencies", "show", "cat"},
    "docker": {"ps", "logs", "inspect", "images", "stats", "version", "info", "top", "port", "df"},
    "podman": {"ps", "logs", "inspect", "images", "stats", "version", "info", "top", "port"},
    "qm": {"list", "status", "config", "pending", "listsnapshot"},
    "pct": {"list", "status", "config", "pending", "listsnapshot", "df"},
    "pvesm": {"status", "list"},
    "pvecm": {"status", "nodes"},
    "zpool": {"status", "list", "iostat", "history", "get"},
    "zfs": {"list", "get"},
    "git": {"status", "log", "diff", "show", "rev-parse", "describe"},
    "nix-store": {"--query", "-q", "--verify-path"},
    "mdadm": {"--detail", "-D", "--examine", "-E"},
    "launchctl": {"list", "print"},
    "tmutil": {"status", "listbackups", "latestbackup"},
    "tailscale": {"status", "ip", "netcheck", "version", "whois"},
    "hostnamectl": {"status"},
    "timedatectl": {"status", "show", "show-timesync", "timesync-status"},
    "diskutil": {"list", "info"},
}

# Flags or words that write, delete or follow forever.
REFUSED_FLAGS = {
    "find": ("-delete", "-exec", "-execdir", "-ok", "-okdir", "-fprint", "-fprintf", "-fls"),
    "journalctl": ("--vacuum", "--rotate", "--flush", "--sync", "--relinquish", "--setup-keys",
                   "-f", "--follow"),
    "dmesg": ("-c", "-C", "--clear", "--read-clear", "-w", "--follow"),
    "tail": ("-f", "-F", "--follow"),
    "smartctl": ("-t", "--test", "-s", "--smart", "-o", "--offlineauto", "-S", "--saveauto",
                 "-X", "--abort"),
    "docker": ("--follow", "-f"),
    "ping": ("-f", "--flood"),
    "ip": ("add", "del", "delete", "change", "replace", "set", "flush", "append", "prepend",
           "save", "restore", "exec", "netns"),
}

# Words that look like credentials: reading them takes ssh_run (James's OK).
SECRET_PATHS = re.compile(
    r"(shadow|gshadow|\.ssh|id_rsa|id_ed25519|id_ecdsa|authorized_keys|ssh_host_|"
    r"secret|token|passw|credential|\.env\b|\.pem\b|\.key\b|private|1password|op-connect|"
    r"\.netrc|\.pgpass|kubeconfig|talosconfig|vault)",
    re.I,
)


def _check_read(command: str) -> list[str]:
    if SHELL_CHARS.search(command):
        raise ToolError("ssh_read takes one plain command: no ; & | ` $ < > ( ) { } \\ or newlines. "
                        "Use ssh_run (James approves it) for anything else.")
    try:
        words = shlex.split(command)
    except ValueError as e:
        raise ToolError(f"cannot parse the command: {e}")
    if not words:
        raise ToolError("empty command")
    prog = words[0]
    if "/" in prog:
        raise ToolError("name the program, not a path (e.g. `df`, not `/bin/df`)")
    args = words[1:]
    if prog in SUBCOMMANDS:
        sub = next((a for a in args if not a.startswith("-") or a in SUBCOMMANDS[prog]), None)
        if sub not in SUBCOMMANDS[prog]:
            raise ToolError(f"`{prog}` is read-only here only as: {', '.join(sorted(SUBCOMMANDS[prog]))}. "
                            "Use ssh_run (James approves it) for anything else.")
    elif prog not in PLAIN:
        raise ToolError(f"`{prog}` is not on the read-only list. Use ssh_run (James approves it).")
    if prog == "top" and not ({"-b", "-bn1", "-l1", "-l", "-n"} & set(args)):
        raise ToolError("run top in batch mode: `top -b -n 1` (Linux) or `top -l 1` (macOS)")
    for flag in REFUSED_FLAGS.get(prog, ()):
        for a in args:
            # Short flags combine (`dmesg -Tc`, `tail -fn 50`), so a one-letter
            # flag is refused anywhere in a single-dash word.
            combined = (len(flag) == 2 and flag[0] == "-" and a.startswith("-")
                        and not a.startswith("--") and flag[1] in a[1:])
            if a == flag or combined or a.startswith(flag + "=") or (flag.startswith("--") and a.startswith(flag)):
                raise ToolError(f"`{prog} {flag}` writes or never returns; use ssh_run if James should approve it.")
    for a in args:
        if SECRET_PATHS.search(a):
            raise ToolError(f"`{a}` looks like a credential; reading it needs ssh_run (James approves it).")
    return words


def _host(host: str) -> str:
    if host not in HOSTS:
        raise ToolError(f"unknown host {host!r}; known: {', '.join(HOSTS)}")
    return host


def _ssh(host: str, remote: str, timeout: int) -> dict:
    timeout = max(1, min(int(timeout or DEFAULT_TIMEOUT), MAX_TIMEOUT))
    argv = ["ssh", "-F", SSH_CONFIG, "-T", "-o", "BatchMode=yes", _host(host), "--", remote]
    try:
        p = subprocess.run(argv, capture_output=True, timeout=timeout, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired as e:
        return {"host": host, "command": remote, "exit_code": None, "timed_out": True,
                "stdout": (e.stdout or b"")[-MAX_OUTPUT:].decode(errors="replace"),
                "stderr": (e.stderr or b"")[-MAX_OUTPUT:].decode(errors="replace")}
    out, err = p.stdout, p.stderr
    return {
        "host": host,
        "command": remote,
        "exit_code": p.returncode,
        "stdout": out[-MAX_OUTPUT:].decode(errors="replace"),
        "stderr": err[-MAX_OUTPUT:].decode(errors="replace"),
        "truncated": len(out) > MAX_OUTPUT or len(err) > MAX_OUTPUT,
    }


READ_ONLY = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=True)
RUN = ToolAnnotations(readOnlyHint=False, destructiveHint=True, idempotentHint=False, openWorldHint=True)

mcp = MCPServer(
    "ssh",
    instructions=(
        "SSH to James's servers. list_hosts says what each one is. ssh_read runs one read-only "
        "command (no pipes or redirects) and needs no approval. ssh_run runs any command and James "
        "approves each call; say why in the same message. Read before you change anything."
    ),
)


@mcp.tool(annotations=READ_ONLY)
def list_hosts() -> dict:
    """James's servers you can reach, with what each one is."""
    return {"hosts": [{"name": n, "about": d} for n, d in HOSTS.items()]}


@mcp.tool(annotations=READ_ONLY)
def ssh_read(host: str, command: str, timeout: int = DEFAULT_TIMEOUT) -> dict:
    """Run one read-only command on a server, e.g. `systemctl status postgresql`,
    `journalctl -u nginx -n 200`, `df -h`, `qm list`, `zpool status`, `docker ps`.
    No pipes, redirects, `;` or `$`. Programs with write modes are limited to their
    read subcommands. Anything else goes through ssh_run."""
    words = _check_read(command)
    return _ssh(host, shlex.join(words), timeout)


@mcp.tool(annotations=RUN)
def ssh_run(host: str, command: str, timeout: int = DEFAULT_TIMEOUT) -> dict:
    """Run any shell command on a server, exactly as written. James approves every
    call, so state what it changes and why. Use ssh_read for plain reads."""
    if not command.strip():
        raise ToolError("empty command")
    return _ssh(host, command, timeout)


def _allowed_hosts() -> list[str]:
    raw = os.environ.get("MCP_ALLOWED_HOSTS", "")
    return [h.strip() for h in raw.split(",") if h.strip()]


def main() -> None:
    hosts = _allowed_hosts()
    security = (
        TransportSecuritySettings(enable_dns_rebinding_protection=True, allowed_hosts=hosts)
        if hosts
        else None
    )
    mcp.run(
        "streamable-http",
        host="0.0.0.0",
        port=int(os.environ.get("PORT", "8000")),
        stateless_http=True,
        transport_security=security,
    )


if __name__ == "__main__":
    main()
