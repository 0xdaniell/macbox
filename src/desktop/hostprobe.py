"""Parsers for the /proc files that stats samples."""


def parse_task_stat(text):
    """/proc/<pid>/task/<tid>/stat -> (comm, utime, stime, guest_time) in clock ticks. comm may hold spaces and ')'."""
    i, j = text.index("("), text.rindex(")")
    comm = text[i + 1:j]
    f = text[j + 2:].split()          # f[0] is field 3 (state)
    return comm, int(f[11]), int(f[12]), int(f[40]) if len(f) > 40 else 0


def parse_kv(text):
    d = {}
    for line in (text or "").splitlines():
        p = line.split()
        if len(p) == 2 and p[1].lstrip("-").isdigit():
            d[p[0]] = int(p[1])
    return d


def parse_meminfo(text):
    d = {}
    for line in (text or "").splitlines():
        p = line.replace(":", " ").split()
        if len(p) >= 2 and p[1].isdigit():
            d[p[0]] = int(p[1])
    return d


def parse_psi(text):
    """/proc/pressure/memory or memory.pressure -> {"some": {avg10,total}, "full": {...}}"""
    d = {}
    for line in (text or "").splitlines():
        p = line.split()
        if p and p[0] in ("some", "full"):
            d[p[0]] = {k: float(v) for k, v in (x.split("=") for x in p[1:])}
    return d
