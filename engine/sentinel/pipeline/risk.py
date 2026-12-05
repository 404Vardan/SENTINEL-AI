"""Conservative command-risk policy.

* ``high``   - destructive or irreversible, or downloads code and runs it (always needs approval).
* ``low``    - provably read-only: every stage of the pipeline is a known inspection command, with no writes,
               no redirection to files and no command substitution.
* ``medium`` - everything else. A command the policy does not recognise is never assumed safe.

Nothing here executes anything; this only labels commands copied verbatim from runbooks.
"""

from __future__ import annotations

import re
import shlex

# ---------------------------------------------------------------------------------------------- high risk
_HIGH = [
    r"(^|[\s;&|(])(sudo\s+)?rm\s",                                     # rm as a command / subcommand
    r"\b(shred|wipefs|fdisk|sfdisk|parted|mkfs(\.\w+)?)\b",
    r"\bdd\s+[^|;&]*\bof=",
    r"\b(delete|del|drop|truncate|destroy|uninstall|prune|purge|terminate|unlink|deregister)\b",
    r"\bpg_(terminate|cancel)_backend\b|\bpg_reload_conf\b",
    r"\b(update\s+\w+\s+set|alter\s+(table|system|user|role|database)|grant\s|revoke\s|insert\s+into|"
    r"create\s+(table|user|role|database)|vacuum\s+full|reindex)\b",
    r"\b(kill|killall|pkill|reboot|shutdown|halt|poweroff)\b",
    r"\bsystemctl\s+(stop|disable|mask|kill)\b",
    r"\bkubectl\s+(\S+\s+)*?(drain|replace)\b",
    r"--force\b|--grace-period[= ]0\b",
    r"\bflush(all|db)\b|\bdebug\s+(segfault|sleep)\b",
    r"\bdocker\s+compose\s+down\b[^|;&]*(\s-v\b|--volumes)",
    r"\b(chmod|chown|chattr)\b[^|;&]*(\s-R\b|\s0?[0-7]?777\b|\s0?666\b|\s/(etc|usr|bin|sbin|boot|root|var/lib)\b)",
    r"\biptables\s+(-F|--flush|-X|-P)\b|\bufw\s+disable\b|\bsetenforce\s+0\b",
    r"\bterraform\s+(apply|destroy)\b|\bpulumi\s+(up|destroy)\b",
    r"\baws\b[^|;&]*\b(stop-instances|detach|revoke)",
    r"\bkafka-(topics|consumer-groups)(\.sh)?\b[^|;&]*--(reset-offsets|alter)\b",
    # download and execute
    r"\b(curl|wget)\b[^|\n]*\|\s*(sudo\s+)?(\w*sh|python\d?|perl|ruby|node|php)\b",
    r"\b(curl|wget)\b.*(&&|;|\|\|)\s*(sudo\s+)?(\w*sh|python\d?|perl|ruby|node|php|chmod|source|\.)\s",
    r"\b(curl|wget)\b.*(&&|;|\|\|)\s*(sudo\s+)?\./",
    r"\b\w*sh\s+<\(\s*(curl|wget)|\beval\s+\"?\$\(\s*(curl|wget)|\bsource\s+<\(",
    r">\s*/(etc|boot|usr|bin|sbin)/",
    r":\(\)\s*\{",
]
HIGH_RISK = re.compile("|".join(f"(?:{p})" for p in _HIGH), re.I)

# ---------------------------------------------------------------------------------------------- read-only
# tool -> allowed first argument (verb). A dict value lists allowed sub-verbs.
_VERBS: dict[str, set[str] | dict[str, set[str]]] = {
    "kubectl": {"get", "describe", "logs", "top", "explain", "version", "cluster-info", "api-resources",
                "rollout"},
    "helm": {"list", "ls", "status", "history", "get", "show", "version"},
    "docker": {"ps", "logs", "inspect", "stats", "images", "version", "info", "top"},
    "crictl": {"ps", "pods", "logs", "inspect", "inspectp", "images", "stats", "info", "version"},
    "cmctl": {"status", "check", "version", "inspect"},
    "systemctl": {"status", "is-active", "is-enabled", "is-failed", "list-units", "list-timers", "show"},
    "openssl": {"s_client", "x509", "verify", "version"},
}
_SUBVERBS = {("kubectl", "rollout"): {"status", "history"}}
# read-only utilities: any arguments are fine (unless listed in _UNSAFE_ARGS)
_PLAIN = {"df", "du", "free", "uptime", "ps", "ls", "cat", "zcat", "head", "tail", "grep", "egrep", "zgrep", "awk",
          "sort", "uniq", "wc", "cut", "jq", "echo", "date", "hostname", "whoami", "id", "nslookup", "dig", "host",
          "ping", "traceroute", "ss", "netstat", "lsof", "journalctl", "dmesg", "iostat", "vmstat", "mpstat", "stat",
          "file", "getent", "findmnt", "lsblk", "nproc", "tr", "sed", "find", "true", "column", "less", "more"}
_UNSAFE_ARGS = {
    "sed": re.compile(r"^-i|^--in-place"),
    "find": re.compile(r"^-(delete|exec|execdir|ok|okdir|fprint\w*|fls)$"),
    "awk": re.compile(r"system\s*\(|\|\s*\"|>\s*\""),
    "curl": re.compile(r"^(-X|--request|-d|--data.*|-F|--form.*|-T|--upload-file|-o|--output|-O|--remote-name.*|"
                       r"-K|--config)$|^-[a-zA-Z]*[XdFTOoK][a-zA-Z]*$"),
}
_READ_SQL = re.compile(r"\s*(select|show|explain|with)\b", re.I)
_WRITE_SQL = re.compile(r"\b(insert|update|delete|drop|alter|truncate|grant|revoke|create|copy|vacuum|reindex|"
                        r"cluster|lock|call|do|set_config|pg_\w+backend|pg_reload_conf|lo_\w+)\b", re.I)
_REDIS_READ = {"INFO", "PING", "DBSIZE", "SLOWLOG", "CLIENT", "MEMORY", "TTL", "PTTL", "TYPE", "EXISTS", "SCAN",
               "--BIGKEYS", "--MEMKEYS", "--HOTKEYS", "--LATENCY", "--STAT", "--SCAN", "CONFIG"}
_REDIS_VALUE_FLAGS = {"-h", "-p", "-a", "-n", "-u", "--user", "--pass", "--tls", "--cacert"}
_SEPARATORS = {"|", "||", "&&", ";", "&"}
_PLACEHOLDER = re.compile(r"<[A-Za-z][\w.-]*>")


def classify_risk(command: str) -> str:
    """``high``, ``medium`` or ``low``; unknown commands are ``medium``, never ``low``."""
    if HIGH_RISK.search(command):
        return "high"
    return "low" if is_read_only(command) else "medium"


def is_read_only(command: str) -> bool:
    text = _PLACEHOLDER.sub("PLACEHOLDER", command.replace("\\\n", " "))
    if "`" in text or "$(" in text:
        return False
    try:
        lex = shlex.shlex(text, posix=True, punctuation_chars=True)
        lex.whitespace_split = True
        tokens = list(lex)
    except ValueError:  # unbalanced quotes: do not guess
        return False
    segments: list[list[str]] = [[]]
    for t in tokens:
        if t in _SEPARATORS:
            segments.append([])
        else:
            segments[-1].append(t)
    segments = [s for s in segments if s]
    return bool(segments) and all(_segment_read_only(s) for s in segments)


def _strip_redirects(seg: list[str]) -> list[str] | None:
    out: list[str] = []
    i = 0
    while i < len(seg):
        t = seg[i]
        if t in (">", ">>", ">&", "&>", ">|"):
            target = seg[i + 1] if i + 1 < len(seg) else ""
            if target not in ("/dev/null", "1", "2"):
                return None  # writes to a file
            if out and out[-1].isdigit():
                out.pop()
            i += 2
            continue
        if t in ("<", "<<", "<<<"):
            i += 2
            continue
        out.append(t)
        i += 1
    return out


def _segment_read_only(seg: list[str]) -> bool:
    seg = _strip_redirects(seg)
    if not seg:  # None (writes to a file) or nothing left to run
        return False
    tool = seg[0].rsplit("/", 1)[-1]
    if tool.endswith(".sh"):
        tool = tool[:-3]
    args = seg[1:]
    if tool in _PLAIN:
        bad = _UNSAFE_ARGS.get(tool)
        return not (bad and any(bad.search(a) for a in args))
    if tool in _VERBS:
        if not args or args[0].startswith("-") or args[0] not in _VERBS[tool]:
            return False
        sub = _SUBVERBS.get((tool, args[0]))
        return sub is None or (len(args) > 1 and args[1] in sub)
    if tool == "curl":
        return not any(_UNSAFE_ARGS["curl"].search(a) for a in args)
    if tool == "psql":
        sqls = [args[i + 1] for i, a in enumerate(args[:-1]) if a in ("-c", "--command")]
        return bool(sqls) and all(_READ_SQL.match(q) and not _WRITE_SQL.search(q) and q.count(";") <= 1
                                  for q in sqls)
    if tool == "redis-cli":
        words, skip = [], False
        for a in args:
            if skip:
                skip = False
            elif a in _REDIS_VALUE_FLAGS:
                skip = True
            else:
                words.append(a.upper())
        if not words or words[0] not in _REDIS_READ:
            return False
        return words[0] != "CONFIG" or (len(words) > 1 and words[1] == "GET")
    if tool in ("kafka-consumer-groups", "kafka-topics"):
        return any(a in ("--describe", "--list") for a in args) and not any(
            a in ("--execute", "--create", "--alter", "--delete", "--reset-offsets") for a in args)
    return False
