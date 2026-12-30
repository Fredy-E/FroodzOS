#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Report stored FroodzOS 0.8 endurance goals. Usage:
python -B tools/endurance-report.py FOLDER [FOLDER...] [--json]
Read-only, standard library only. Exit 0 for a report, 2 for bad input.
"""
import argparse, json, re, sys
from pathlib import Path
FAULT_RE = re.compile(r"\bOops\b|\bBUG:|internal error|\bhung[ _]task\b|blocked for more than \d+ seconds|\bpanic\b", re.I)
SKIP_RE = re.compile(r"Kernel command line:|BOOT_IMAGE=|\bdrm panic\b|\binit:\s|\bpanic=\d", re.I)
KERNEL_RE = re.compile(r"(?:^|\s)kernel\s+([^\s;]+)", re.I)
BUILD_RE = re.compile(r"\bbuild\s+([^\s;]+)", re.I)
STATUS_KERNEL_RE = re.compile(r"\bLinux\s+(?:\([^)]*\)\s+)?(?:version\s+)?(\S+)")
SUMMARY_RE = re.compile(r"(\d+(?:\.\d+)?)\s*min,\s*max\s*(\d+(?:\.\d+)?)\s*C", re.I)
def _text(path):
    try: return path.read_bytes().decode("utf-8", "replace")
    except OSError: return None
def _num(v):
    return None if isinstance(v, bool) or not isinstance(v, (int, float)) else v
def _counts(body):
    counts, results = body.get("counts"), body.get("results")
    p = f = s = None
    if isinstance(counts, dict):
        p, f, s = [None if _num(counts.get(k)) is None else int(_num(counts.get(k))) for k in ("pass", "fail", "skip")]
    if isinstance(results, list) and results:
        states = [r.get("status") for r in results if isinstance(r, dict)]
        p = states.count("pass") if p is None else p
        f = states.count("fail") if f is None else f
        s = states.count("skip") if s is None else s
    return p, f, s
def _faults(lines):
    return [ln.rstrip("\r\n") for ln in lines if not SKIP_RE.search(ln) and FAULT_RE.search(ln)]
def _journal(boot_dir):
    pref = boot_dir / "03-userspace-journal.log"
    files = [pref] if pref.is_file() else sorted(p for p in boot_dir.glob("*journal*.log") if p.is_file())
    texts = [t for t in (_text(p) for p in files) if t is not None]
    return bool(texts), [line for t in texts for line in t.splitlines()]

def _add_report(boot, path):
    name = path.name
    if name in boot["report_names"]: return
    boot["report_names"].append(name)
    text = _text(path)
    if text is None: boot["broken"].append(name + " (unreadable)"); return
    try: body = json.loads(text)
    except ValueError: boot["broken"].append(name + " (broken JSON)"); return
    if not isinstance(body, dict) or not any(k in body for k in ("tool", "counts", "results")):
        boot["broken"].append(name + " (not a report)"); return
    boot["reports"].append((name, body))
    results = body.get("results")
    for item in results if isinstance(results, list) else []:
        if not isinstance(item, dict) or item.get("id") != "identity" and item.get("title") != "Image identity": continue
        detail = item.get("detail")
        if not isinstance(detail, str): continue
        for key, rx in (("kernel", KERNEL_RE), ("build", BUILD_RE)):
            if boot[key] is None and (m := rx.search(detail)): boot[key] = m.group(1)
def _status_kernel(boot_dir):
    for line in (_text(boot_dir / "00-status.txt") or "").splitlines():
        if "Linux " in line and (m := STATUS_KERNEL_RE.search(line)): return m.group(1)
    return None
def _utc_sort(text):
    if not isinstance(text, str) or not text.strip(): return (1, "")
    m = re.match(r"^(\d{4})-?(\d{2})-?(\d{2})T(\d{2}):?(\d{2}):?(\d{2})Z?", text.strip())
    return (0, "".join(m.groups())) if m else (0, text.strip())
def _load_records(boot):
    records, fallback = [], []
    for _, body in boot["reports"]:
        load = body.get("load")
        if isinstance(load, dict) and "minutes" in load and "max_c" in load:
            stopped = load.get("stopped")
            records.append((boot["boot_id"], _num(load.get("minutes")), _num(load.get("max_c")), stopped if isinstance(stopped, str) else None))
        elif isinstance(load, dict) and isinstance(load.get("summary"), str) and load["summary"].upper().startswith("B5-LOAD PASS"):
            if m := SUMMARY_RE.search(load["summary"]): fallback.append((boot["boot_id"], float(m.group(1)), float(m.group(2)), "completed"))
    return records or fallback
def _load_boots(folders):
    boots = {}
    for folder in folders:
        base = folder / "Logs" if (folder / "Logs").is_dir() else folder
        try: dirs = sorted(p for p in base.iterdir() if p.is_dir() and p.name.startswith("boot-"))
        except OSError: dirs = []
        if not dirs and folder.name.startswith("boot-") and folder.is_dir(): dirs = [folder]
        for boot_dir in dirs:
            ident = boot_dir.name[5:] if boot_dir.name.startswith("boot-") else boot_dir.name
            key = ident.lower().replace("-", "")
            if not key: continue
            boot = boots.get(key)
            if boot is None: boots[key] = boot = {"boot_id": ident, "kernel": None, "build": None, "report_names": [], "reports": [], "broken": [], "journal_found": False, "fault_lines": [], "utc": None, "load_records": []}
            for path in sorted(boot_dir.glob("fz-*.json")):
                if path.is_file(): _add_report(boot, path)
            found, lines = _journal(boot_dir)
            if found and not boot["journal_found"]:
                boot["journal_found"] = True; boot["fault_lines"] = _faults(lines)
                if boot["kernel"] is None and lines:
                    m = re.search(r"\bLinux version\s+(\S+)", "\n".join(lines))
                    if m: boot["kernel"] = m.group(1)
            if boot["kernel"] is None: boot["kernel"] = _status_kernel(boot_dir)
    return boots
def _history(folders):
    """Lines of Logs/update-history.jsonl (written by fz-update) by time; None without any such file."""
    lines, broken, found = {}, set(), False
    for folder in folders:
        text = _text((folder / "Logs" if (folder / "Logs").is_dir() else folder) / "update-history.jsonl")
        if text is None: continue
        found = True
        for line in filter(str.strip, text.splitlines()):
            try: item = json.loads(line)
            except ValueError: item = None
            texts = ("utc", "boot_id", "action", "result", "running_slot", "target_slot", "running_kernel")
            if isinstance(item, dict) and item.get("format") == 1 and all(isinstance(item.get(k), str) and item[k] for k in texts): lines[line] = item
            else: broken.add(line)
    return (sorted(lines.values(), key=lambda i: _utc_sort(i["utc"])) if found else None), len(broken)

def _update_goals(history):
    names = ("two kernel updates", "one undone update")
    if history is None: return [_goal(n, "unknown", reason="no update history in the files") for n in names]
    updates, undone, staged, applied = [], [], None, False
    for item in history:
        if item["result"] != "ok": continue
        if item["action"] in ("apply", "rollback"):
            applied = applied or item["action"] == "apply"
            staged = item
        elif item["action"] == "mark-good" and staged and item["boot_id"] != staged["boot_id"]:
            came_up = item["running_slot"] == staged["target_slot"]
            if staged["action"] == "apply" and came_up and item["running_kernel"] != staged["running_kernel"]: updates.append(item["boot_id"])
            # undone on request and the other copy came up, or the new copy did not come up and the old one did
            if applied and (came_up if staged["action"] == "rollback" else not came_up): undone.append(item["boot_id"])
            staged = None
    return [_goal(n, "met" if len(got) >= need else "not met", len(got), got) for n, got, need in zip(names, (updates, undone), (2, 1))]
def _finalize(boot):
    times = [t for t in (body.get("utc") for _, body in boot["reports"]) if isinstance(t, str) and t.strip()]
    boot["utc"] = min(times, key=_utc_sort) if times else None
    p = f = s = 0; missing = False
    for _, body in boot["reports"]:
        rp, rf, rs = _counts(body)
        p += rp or 0; s += rs or 0
        if rf is None: missing = True
        else: f += rf
    boot["counts"] = {"pass": p, "fail": f, "skip": s}
    boot["load_records"] = _load_records(boot)
    reasons = []
    if f > 0: reasons.append("%d failure(s) in report" % f)
    if boot["fault_lines"]: reasons.append("%d kernel fault line(s)" % len(boot["fault_lines"]))
    if reasons:
        boot["status"] = "not clean"; boot["reason"] = "; ".join(reasons)
    else:
        unknown = []
        if not boot["journal_found"]: unknown.append("no journal")
        if boot["broken"]: unknown.append("report not readable: " + ", ".join(boot["broken"]))
        if not boot["reports"]: unknown.append("no report")
        if missing: unknown.append("report has no failure count")
        boot["status"], boot["reason"] = ("unknown", "; ".join(unknown)) if unknown else ("clean", "")
    boot["clean"] = boot["status"] == "clean"
def _goal(name, status, count=0, proof=None, reason=""):
    return {"goal": name, "status": status, "count": count, "proof": list(proof or []), "reason": reason}
def _build_model(folders):
    boots = _load_boots(folders)
    for boot in boots.values(): _finalize(boot)
    ordered = sorted(boots.values(), key=lambda b: (_utc_sort(b["utc"]), b["boot_id"]))
    best, current, build = [], [], None
    for boot in ordered:
        if boot["build"] != build: current, build = [], boot["build"]     # a row belongs to one image
        if boot["status"] == "clean" and boot["utc"] and build:
            current.append(boot["boot_id"])
            if len(current) > len(best): best = list(current)
        else: current = []
    if not ordered: clean_goal = _goal("10 clean starts in a row", "unknown", reason="no boot evidence yet")
    elif not any(b["utc"] for b in ordered): clean_goal = _goal("10 clean starts in a row", "unknown", reason="no recorded time")
    else: clean_goal = _goal("10 clean starts in a row", "met" if len(best) >= 10 else "not met",
                             len(best), best, "longest clean run of %d boot(s) with one image" % len(best))
    records = [r for b in ordered for r in b["load_records"]]
    load_name = "one 45-minute load run below 85 C"
    if not records:
        load_goal = _goal(load_name, "unknown", reason="no load report found")
    else:
        evaluable = [r for r in records if r[1] is not None and r[2] is not None]
        proof = []
        for boot_id, minutes, max_c, stopped in evaluable:
            stopped = (stopped or "").strip().lower()
            if minutes < 45.0 or max_c >= 85.0 or (stopped and not stopped.startswith("completed")): continue
            if boot_id not in proof: proof.append(boot_id)
        highest = max((r[2] for r in records if r[2] is not None), default=None)
        highest_text = "unknown" if highest is None else "%.1f C" % highest
        reason = "%d recorded run(s); highest recorded %s" % (len(records), highest_text)
        if proof: load_goal = _goal(load_name, "met", len(proof), proof, reason)
        elif not evaluable: load_goal = _goal(load_name, "unknown", reason="load report has no recorded minutes/max_c")
        else: load_goal = _goal(load_name, "not met", 0, [], reason)
    history, broken = _history(folders)
    goals = [_goal("20 sleep cycles", "unknown", reason="no evidence format yet"), load_goal, clean_goal] + _update_goals(history)
    out_boots = [{"boot_id": b["boot_id"], "kernel": b["kernel"], "build": b["build"],
                  "reports": b["report_names"], "counts": b["counts"], "fault_lines": b["fault_lines"],
                  "clean": b["clean"], "status": b["status"], "reason": b["reason"]} for b in ordered]
    return {"boots": out_boots, "goals": goals, "broken_history_lines": broken}
def _format_report(model):
    out = []
    for b in model["boots"]:
        out.extend(["Boot " + b["boot_id"], "  kernel: " + (b["kernel"] or "unknown"),
                    "  build: " + (b["build"] or "not recorded"),
                    "  reports: " + (", ".join(b["reports"]) or "none"),
                    "  counts: pass=%d fail=%d skip=%d" % (
                        b["counts"]["pass"], b["counts"]["fail"], b["counts"]["skip"])])
        if b["fault_lines"]:
            out.append("  fault lines: %d" % len(b["fault_lines"]))
            out.extend("    " + line for line in b["fault_lines"])
        else: out.append("  fault lines: none")
        out.append("  clean: yes" if b["status"] == "clean" else "  clean: no (%s: %s)" % (b["status"], b["reason"]))
        out.append("")
    out.append("Goals:")
    for g in model["goals"]:
        proof = ", ".join(g["proof"]) or "none"
        if g["status"] == "unknown":
            out.append("  %s: unknown: %s (count=%d, proof=%s)" % (g["goal"], g["reason"], g["count"], proof))
        else:
            out.append("  %s: %s (count=%d, proof=%s%s)" % (g["goal"], g["status"], g["count"], proof,
                                                             "; " + g["reason"] if g["reason"] else ""))
    if model["broken_history_lines"]: out.append("Skipped broken lines in the update history: %d" % model["broken_history_lines"])
    return "\n".join(out) + "\n"
def main(argv=None):
    parser = argparse.ArgumentParser(description="Report 0.8 endurance goals from stored evidence.")
    parser.add_argument("folders", nargs="+", help="evidence folder(s) with Logs/boot-*")
    parser.add_argument("--json", action="store_true", help="write JSON")
    args = parser.parse_args(argv)
    folders = [Path(raw) for raw in args.folders]
    for raw, path in zip(args.folders, folders):
        if not path.is_dir(): print("endurance-report: not a folder: " + raw, file=sys.stderr); return 2
    model = _build_model(folders)
    output = json.dumps(model, indent=2) if args.json else _format_report(model)
    try: sys.stdout.reconfigure(errors="replace")
    except (AttributeError, ValueError): pass
    print(output, end="" if output.endswith("\n") else "\n")
    return 0
if __name__ == "__main__":
    sys.exit(main())
