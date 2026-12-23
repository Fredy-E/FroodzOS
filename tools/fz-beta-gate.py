#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Read-only beta gate for FroodzOS laptop test reports against BETA-CRITERIA rows 1-6.

Usage: python tools/fz-beta-gate.py DIR [DIR...] --build BUILD_ID [--out-of-scope 5ghz=REASON]
       [--json FILE]

Missing evidence is never a pass, and any failed check in the build's reports blocks the gate, also
one that no row names.  Without --build the build ids found are listed and the exit code is 2.  The tool only reads
report JSON files and writes nothing except the optional --json file outside the evidence DIRs.
"""
import argparse
import json
import math
import os
import re
import sys

PASS, FAIL, MISSING = "PASS", "FAIL", "MISSING"
KNOWN_TOOLS = ("fz-04-boot1", "fz-04-boot2", "fz-04-all", "fz-04-recovery", "fz-05-load")
IDENTITY_RE = re.compile(r"\bversion\s+(\S+)\s+build\s+(\S+)")
BOOT_FOLDER_RE = re.compile(r"boot-([0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12})")
DELAY_RE = re.compile(r"\bdelay\s*=\s*(\d+)\b")
BAND24_RE = re.compile(r"\bband\s+2\.4\s*GHz\b", re.I)
BAND5_RE = re.compile(r"\bband\s+5\s*GHz\b", re.I)
EXTRA_ARM64_RE = re.compile(r"^windows-(install|run|survived)-(.+-arm64)$")


class Report:
    __slots__ = ("path", "rel", "body", "tool", "utc", "boot", "results")

    def __init__(self, path, rel, body):
        self.path = path
        self.rel = rel
        self.body = body
        self.tool = body.get("tool") if isinstance(body.get("tool"), str) else ""
        self.utc = body.get("utc") if isinstance(body.get("utc"), str) else ""
        self.boot = body.get("boot") if isinstance(body.get("boot"), str) else ""
        self.results = body.get("results") if isinstance(body.get("results"), list) else []


def utf8_stdio():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError, OSError):
            pass


def display_rel(root, path):
    try:
        rel = os.path.relpath(path, root)
    except ValueError:
        rel = os.path.basename(path)
    return rel.replace("\\", "/")


def identity_info(body):
    results = body.get("results") if isinstance(body, dict) else None
    for item in results or []:
        if isinstance(item, dict) and item.get("id") == "identity":
            match = IDENTITY_RE.search(str(item.get("detail") or ""))
            if match:
                return match.group(1), match.group(2)
    return "", ""


def discover_reports(roots, notes):
    reports = []
    builds = set()
    ignored = []
    foreign = 0
    for root in roots:
        root_abs = os.path.abspath(root)
        for current, dirs, files in os.walk(root_abs):
            dirs.sort()
            for name in sorted(files):
                if not name.lower().endswith(".json"):
                    continue
                path = os.path.join(current, name)
                rel = display_rel(root_abs, path)
                try:
                    with open(path, encoding="utf-8") as fh:
                        body = json.load(fh)
                except OSError as exc:
                    reason = exc.strerror or "I/O error"
                    notes.append("note: skipped %s: unreadable JSON (%s)" % (rel, reason))
                    continue
                except (ValueError, UnicodeDecodeError) as exc:
                    notes.append("note: skipped %s: not valid JSON (%s)" % (rel, str(exc)))
                    continue
                if not isinstance(body, dict) or not all(
                        isinstance(body.get(k), str) for k in ("tool", "utc", "boot")) \
                        or not isinstance(body.get("results"), list):
                    foreign += 1
                    continue
                tool = body.get("tool")
                if tool not in KNOWN_TOOLS:
                    notes.append("note: ignored report %s: unsupported tool %s" % (rel, tool))
                    continue
                version, build = identity_info(body)
                if build:
                    builds.add(build)
                board = body.get("board")
                evidence = body.get("evidence")
                if board != "83N3" or evidence != "live":
                    ignored.append((rel, board, evidence))
                    continue
                reports.append(Report(path, rel, body))
    if foreign:
        notes.append("note: skipped %d JSON file(s) that are not test reports" % foreign)
    if ignored:
        listed = ", ".join("%s (board=%s, evidence=%s)" % item for item in ignored)
        notes.append("note: ignored %d report(s) that are not live 83N3 evidence: %s"
                     % (len(ignored), listed))
    unique = []
    seen = {}
    for report in reports:
        key = (report.tool, report.utc, report.boot)
        if key in seen:
            notes.append("note: dropped duplicate report %s (same tool, utc and boot as %s)"
                         % (report.rel, seen[key]))
            continue
        seen[key] = report.rel
        unique.append(report)
    return unique, builds


def normalize_boot(value):
    return str(value or "").replace("-", "").strip().lower()


def boot_folder_ids(value):
    if not isinstance(value, str):
        return set()
    return {match.group(1).replace("-", "").lower() for match in BOOT_FOLDER_RE.finditer(value)}


def nested_report(report, key):
    value = report.body.get(key)
    return value.get("report") if isinstance(value, dict) else ""


def tie_reports(reports, build):
    tied, untied = [], []
    b1_boots, b2_boots = set(), set()
    for report in reports:
        if report.tool not in ("fz-04-boot1", "fz-04-boot2"):
            continue
        _version, found = identity_info(report.body)
        if not found:
            untied.append((report, "no identity build"))
        elif found != build:
            untied.append((report, "build %s is not %s" % (found, build)))
        else:
            tied.append(report)
            (b1_boots if report.tool == "fz-04-boot1" else b2_boots).add(normalize_boot(report.boot))
    tied_all = []
    for report in reports:
        if report.tool != "fz-04-all":
            continue
        b1_refs = boot_folder_ids(nested_report(report, "boot1"))
        b2_refs = boot_folder_ids(nested_report(report, "boot2"))
        # A run whose second half never started names no boot2 folder; it still belongs to the build.
        if b1_refs & b1_boots and (b2_refs & b2_boots or not b2_refs):
            tied.append(report)
            tied_all.append(report)
        else:
            untied.append((report, "boot1/boot2 folders do not name tied B1/B2 reports of build %s" % build))
    recovery_boots = set()
    for report in tied_all:
        recovery_boots.update(boot_folder_ids(nested_report(report, "recovery")))
    for report in reports:
        if report.tool == "fz-04-recovery":
            if normalize_boot(report.boot) in recovery_boots:
                tied.append(report)
            else:
                untied.append((report, "not named by a tied fz-04-all recovery report path"))
    tied_boots = {normalize_boot(report.boot) for report in tied
                  if report.tool in ("fz-04-boot1", "fz-04-boot2")}
    for report in reports:
        if report.tool != "fz-05-load":
            continue
        if normalize_boot(report.boot) in tied_boots:
            tied.append(report)
        else:
            untied.append((report, "boot %s is not a tied B1/B2 boot of build %s" % (report.boot, build)))
    return tied, untied


def status_of(result):
    return str(result.get("status") or "").strip().lower()


def detail_of(result):
    return str(result.get("detail") or "").strip()


def short(text, limit=100):
    text = " ".join(str(text or "").split())
    return text if len(text) <= limit else text[:limit - 3] + "..."


def matching(reports, ids, tools=None):
    found = []
    for report in reports:
        if tools is not None and report.tool not in tools:
            continue
        for result in report.results:
            if isinstance(result, dict) and result.get("id") in ids:
                found.append((report, result))
    return found


def report_names(reports, tools=None, limit=3):
    names = []
    for report in reports:
        if tools is not None and report.tool not in tools:
            continue
        if report.rel not in names:
            names.append(report.rel)
    if not names:
        return "no tied reports"
    if len(names) > limit:
        return ", ".join(names[:limit]) + ", ..."
    return ", ".join(names)


def check_required(cid, reports, tools=None, label=None):
    label = label or cid
    occurrences = matching(reports, {cid}, tools)
    fails = [(report, result) for report, result in occurrences if status_of(result) == "fail"]
    if fails:
        report, result = fails[0]
        return FAIL, "%s: fail (%s)%s" % (label, report.rel,
                                          ": " + short(detail_of(result)) if detail_of(result) else "")
    passes = [(report, result) for report, result in occurrences if status_of(result) == "pass"]
    if passes:
        return PASS, "%s: pass (%s)" % (label, passes[0][0].rel)
    considered = [report for report in reports if tools is None or report.tool in tools]
    if occurrences:
        report, result = occurrences[0]
        status = status_of(result) or "unknown"
        return MISSING, "%s: %s, not pass (%s)" % (label, status, report.rel)
    return MISSING, "%s: missing (not recorded in %s)" % (label, report_names(considered))


def combine_row(checks):
    states = [state for state, _reason in checks]
    reasons = [reason for _state, reason in checks]
    if FAIL in states:
        return FAIL, reasons
    if all(state == PASS for state in states):
        return PASS, reasons
    return MISSING, reasons


def failed_checks(reports):
    """Every failed check in the build's reports, also those no row names, and FAIL verdicts without one."""
    found = []
    for report in reports:
        failed = [res for res in report.results if isinstance(res, dict) and status_of(res) == "fail"]
        for res in failed:
            found.append("%s: fail (%s)%s" % (res.get("id") or "unnamed check", report.rel,
                                              ": " + short(detail_of(res)) if detail_of(res) else ""))
        if not failed and str(report.body.get("verdict") or "").strip().upper() == "FAIL":
            found.append("verdict FAIL (%s)" % report.rel)
    return found


def judge_row1(reports):
    checks = []
    occurrences = matching(reports, {"kernel-backstop"})
    fail_items = [(r, res) for r, res in occurrences if status_of(res) == "fail"]
    if fail_items:
        checks.append((FAIL, "kernel-backstop: fail (%s)" % fail_items[0][0].rel))
    else:
        passes = [(r, res) for r, res in occurrences if status_of(res) == "pass"]
        good, wrong, undated = [], [], []
        for report, result in passes:
            match = DELAY_RE.search(detail_of(result))
            if not match:
                undated.append((report, result))
            elif int(match.group(1)) == 10000:
                good.append((report, result))
            else:
                wrong.append((report, result, match.group(1)))
        if wrong:
            report, _result, value = wrong[0]
            checks.append((FAIL, "kernel-backstop: delay %s is not 10000 in %s" % (value, report.rel)))
        elif good:
            checks.append((PASS, "kernel-backstop: pass (%s), delay=10000 ms" % good[0][0].rel))
        elif undated:
            checks.append((MISSING, "kernel-backstop: pass without delay=10000 in %s" % undated[0][0].rel))
        elif occurrences:
            report, result = occurrences[0]
            checks.append((MISSING, "kernel-backstop: %s, not pass (%s)" % (status_of(result) or "unknown", report.rel)))
        else:
            checks.append((MISSING, "kernel-backstop: missing (not recorded in %s)" % report_names(reports)))
    checks.append(check_required("internal-ro", reports))
    checks.append(check_required("disk", reports, tools=("fz-04-boot1", "fz-04-boot2")))
    checks.append(check_required("recovery-console", reports, tools=("fz-04-recovery",)))
    checks.append(check_required("recovery-usb", reports, tools=("fz-04-recovery",)))
    checks.append(check_required("disk", reports, tools=("fz-04-recovery",), label="recovery disk"))
    return combine_row(checks)


def judge_row2(reports):
    checks = [check_required(cid, reports) for cid in
              ("touchpad", "touchpad-tap", "touchpad-natural-scroll", "volume-keys", "backlight")]
    return combine_row(checks)


def judge_row3(reports, out_of_scope):
    checks = [check_required(cid, reports) for cid in ("wifi", "download", "wifi-stayed")]
    checks.append(check_required("wifi", reports, tools=("fz-04-boot2",), label="wifi reconnect after the restart"))
    used_out = None
    occurrences = matching(reports, {"wifi-band"})
    fail_items = [(r, res) for r, res in occurrences if status_of(res) == "fail"]
    if fail_items:
        checks.append((FAIL, "wifi-band: fail (%s)" % fail_items[0][0].rel))
    else:
        records = [(r, res) for r, res in occurrences if status_of(res) in ("info", "pass")]
        has24 = [(r, res) for r, res in records if BAND24_RE.search(detail_of(res))]
        has5 = [(r, res) for r, res in records if BAND5_RE.search(detail_of(res))]
        if has24:
            checks.append((PASS, "wifi-band: band 2.4 GHz (%s)" % has24[0][0].rel))
        elif records:
            checks.append((MISSING, "wifi-band: no band 2.4 GHz record (%s: %s)"
                           % (records[0][0].rel, short(detail_of(records[0][1]), 70))))
        elif occurrences:
            report, result = occurrences[0]
            checks.append((MISSING, "wifi-band: %s, not a band record (%s)"
                           % (status_of(result) or "unknown", report.rel)))
        else:
            checks.append((MISSING, "wifi-band: band 2.4 GHz missing (not recorded in %s)"
                           % report_names(reports)))
        if has5:
            checks.append((PASS, "wifi-band: band 5 GHz (%s)" % has5[0][0].rel))
        elif out_of_scope:
            used_out = out_of_scope
            checks.append((PASS, "5 GHz out of scope: %s" % out_of_scope))
        else:
            names = report_names([r for r, _res in records]) if records else report_names(reports)
            checks.append((MISSING, "wifi-band: no band 5 GHz record and no non-empty "
                                    "--out-of-scope 5ghz=REASON (%s)" % names))
    state, reasons = combine_row(checks)
    return state, reasons, used_out


def number_problem(load, key, missing_fields):
    if key not in load or isinstance(load.get(key), bool) or not isinstance(load.get(key), (int, float)) \
            or not math.isfinite(load.get(key)):
        missing_fields.append(key)
        return None
    return float(load[key])


def judge_load(reports):
    load_reports = [r for r in reports if r.tool == "fz-05-load"]
    if not load_reports:
        return MISSING, "load: missing (no tied fz-05-load report; tied reports %s)" % report_names(reports)
    fails, missing, valids = [], [], []
    for report in load_reports:
        result = next((res for res in report.results
                       if isinstance(res, dict) and res.get("id") == "load"), None)
        if result is None:
            missing.append("load: result missing in %s" % report.rel)
            continue
        status = status_of(result)
        if status == "fail":
            fails.append("load: fail (%s)%s" % (report.rel,
                                               ": " + short(detail_of(result)) if detail_of(result) else ""))
            continue
        if status != "pass":
            missing.append("load: %s, not pass (%s)" % (status or "unknown", report.rel))
            continue
        load = report.body.get("load")
        if not isinstance(load, dict):
            missing.append("load: result pass but no load dict (%s)" % report.rel)
            continue
        problems, missing_fields = [], []
        minutes = number_problem(load, "minutes", missing_fields)
        abort_c = number_problem(load, "abort_c", missing_fields)
        max_c = number_problem(load, "max_c", missing_fields)
        stopped = load.get("stopped")
        if not isinstance(stopped, str):
            missing_fields.append("stopped")
        if minutes is not None and not 30.0 <= minutes <= 60.0:
            problems.append("minutes %g outside 30 to 60" % minutes)
        if abort_c is not None and not 0.0 < abort_c <= 95.0:
            problems.append("abort %g C above 95 (or not positive)" % abort_c)
        if max_c is not None and not max_c < 95.0:
            problems.append("max %g C is not below 95.0" % max_c)
        if isinstance(stopped, str) and stopped.strip().lower() != "completed":
            problems.append("stopped %r is not completed" % stopped)
        if problems:
            fails.append("load: rejected (%s): %s" % (report.rel, "; ".join(problems)))
        elif missing_fields:
            missing.append("load: load dict missing %s (%s)" % (", ".join(missing_fields), report.rel))
        else:
            valids.append("load: pass, %g min, abort %g C, max %g C, completed (%s)"
                          % (minutes, abort_c, max_c, report.rel))
    if fails:
        return FAIL, fails[0]
    if valids:
        return PASS, valids[0]
    return MISSING, missing[0] if missing else "load: missing (%s)" % report_names(load_reports)


def judge_row4(reports):
    checks = [check_required(cid, reports) for cid in ("battery", "ac")]
    checks.append(judge_load(reports))
    checks.append(check_required("prev-shutdown", reports, tools=("fz-04-boot2",)))
    return combine_row(checks)


def extra_app_statuses(reports, sid, cid):
    occurrences = matching(reports, {"windows-%s-%s" % (cid, sid)})
    fails = [(r, res) for r, res in occurrences if status_of(res) == "fail"]
    if fails:
        return FAIL, fails[0][0].rel, "fail"
    passes = [(r, res) for r, res in occurrences if status_of(res) == "pass"]
    if passes:
        return PASS, passes[0][0].rel, "pass"
    if occurrences:
        return MISSING, occurrences[0][0].rel, status_of(occurrences[0][1]) or "unknown"
    return MISSING, None, "missing"


def judge_row5(reports):
    core_ids = ("windows-install-arm64", "windows-run-arm64", "windows-survived-arm64",
                "windows-install-x64", "windows-run-x64", "windows-survived-x64")
    checks = [check_required(cid, reports) for cid in core_ids]
    sids = sorted({match.group(2) for report in reports for res in report.results
                   if isinstance(res, dict)
                   for match in [EXTRA_ARM64_RE.match(str(res.get("id") or ""))] if match})
    extra_fail = None
    complete = []
    descriptions = []
    for sid in sids:
        states = {}
        for cid in ("install", "run", "survived"):
            state, rel, word = extra_app_statuses(reports, sid, cid)
            states[cid] = (state, rel, word)
            if state == FAIL and extra_fail is None:
                extra_fail = "extra ARM64 app %s %s: fail (%s)" % (sid, cid, rel)
        if all(states[cid][0] == PASS for cid in ("install", "run", "survived")):
            complete.append((sid, states))
        detail = ", ".join("%s %s%s" % (cid, states[cid][2],
                                        " (%s)" % states[cid][1] if states[cid][1] else "")
                           for cid in ("install", "run", "survived"))
        descriptions.append("%s: %s" % (sid, detail))
    if extra_fail:
        checks.append((FAIL, extra_fail))
    elif complete:
        sid, states = complete[0]
        reason = "extra ARM64 app %s: %s, %s, %s" % (
            sid, "install pass (%s)" % states["install"][1],
            "run pass (%s)" % states["run"][1], "survived pass (%s)" % states["survived"][1])
        checks.append((PASS, reason))
    elif sids:
        checks.append((MISSING, "extra ARM64 app: no complete install/run/survived pass (%s)"
                       % "; ".join(descriptions)))
    else:
        checks.append((MISSING, "extra ARM64 app: missing (no windows-install-<sid>-arm64 checks in %s)"
                       % report_names(reports)))
    return combine_row(checks)


def judge_row6(reports):
    all_reports = [r for r in reports if r.tool == "fz-04-all"]
    if not all_reports:
        return MISSING, ["android-before/android-after: missing (no tied fz-04-all report; tied reports %s)"
                         % report_names(reports)]
    checks = [check_required(cid, reports, tools=("fz-04-all",))
              for cid in ("android-before", "android-after")]
    return combine_row(checks)


def parse_out_of_scope(values, notes):
    reason = ""
    for item in values or []:
        key, sep, value = str(item).partition("=")
        key, value = key.strip().lower(), value.strip()
        if sep and key == "5ghz":
            if value:
                reason = value
            else:
                notes.append("note: ignored --out-of-scope 5ghz with an empty reason")
        elif sep and key:
            notes.append("note: ignored unknown out-of-scope item %s" % short(item, 60))
        else:
            notes.append("note: ignored malformed --out-of-scope %s" % short(item, 60))
    return reason


def inside_evidence(target, roots):
    try:
        target_abs = os.path.normcase(os.path.realpath(os.path.abspath(target)))
    except OSError:
        target_abs = os.path.normcase(os.path.abspath(target))
    for root in roots:
        try:
            root_abs = os.path.normcase(os.path.realpath(os.path.abspath(root)))
            if os.path.commonpath([target_abs, root_abs]) == root_abs:
                return True
        except (OSError, ValueError):
            continue
    return False


def main(argv=None):
    utf8_stdio()
    parser = argparse.ArgumentParser(
        description="Read-only beta gate for FroodzOS laptop test reports (BETA-CRITERIA rows 1-6).")
    parser.add_argument("dirs", nargs="+", metavar="DIR", help="evidence directory to read recursively")
    parser.add_argument("--build", help="build id to judge")
    parser.add_argument("--out-of-scope", action="append", default=[],
                        help="declared out-of-scope item, for example 5ghz=observed reason")
    parser.add_argument("--json", dest="json_path", help="write the result as JSON outside the evidence DIRs")
    args = parser.parse_args(argv)
    for root in args.dirs:
        if not os.path.isdir(root):
            print("error: not a directory: %s" % root, file=sys.stderr)
            return 2
    notes = []
    if args.json_path and inside_evidence(args.json_path, args.dirs):
        print("error: refusing to write JSON inside an evidence directory: %s" % args.json_path, file=sys.stderr)
        return 2
    out_reason = parse_out_of_scope(args.out_of_scope, notes)
    if not args.build:
        reports, builds = discover_reports(args.dirs, notes)
        for note in notes:
            print(note)
        print("build ids found:")
        for build in sorted(builds):
            print("  " + build)
        if not builds:
            print("  none")
        return 2
    reports, _builds = discover_reports(args.dirs, notes)
    tied, untied = tie_reports(reports, args.build)
    for report, why in untied:
        notes.append("note: not tied to build %s: %s (%s)" % (args.build, report.rel, why))
    row1_state, row1_reasons = judge_row1(tied)
    row2_state, row2_reasons = judge_row2(tied)
    row3_state, row3_reasons, used_out = judge_row3(tied, out_reason)
    row4_state, row4_reasons = judge_row4(tied)
    row5_state, row5_reasons = judge_row5(tied)
    row6_state, row6_reasons = judge_row6(tied)
    failed = failed_checks(tied)
    rows = [
        {"row": 1, "name": "Inherited safety", "status": row1_state, "reasons": row1_reasons},
        {"row": 2, "name": "Critical input", "status": row2_state, "reasons": row2_reasons},
        {"row": 3, "name": "Critical network", "status": row3_state, "reasons": row3_reasons},
        {"row": 4, "name": "Power and thermal", "status": row4_state, "reasons": row4_reasons},
        {"row": 5, "name": "Windows", "status": row5_state, "reasons": row5_reasons},
        {"row": 6, "name": "Android", "status": row6_state, "reasons": row6_reasons},
    ]
    versions = set()
    for report in tied:
        if report.tool in ("fz-04-boot1", "fz-04-boot2"):
            version, _found = identity_info(report.body)
            if version:
                versions.add(version)
    version_display = ", ".join(sorted(versions)) if versions else "unknown"
    is_05 = bool(versions) and all(version.startswith("0.5.") for version in versions)
    all_pass = not failed and all(row["status"] == PASS for row in rows)
    any_fail = bool(failed) or any(row["status"] == FAIL for row in rows)
    if is_05:
        if all_pass:
            overall, exit_code = "GATE: PASS", 0
        elif any_fail:
            overall, exit_code = "GATE: FAIL", 1
        else:
            overall, exit_code = "GATE: MISSING", 2
    elif all_pass:
        overall = "REHEARSAL: rows 1-6 PASS but version %s does not start with 0.5." % version_display
        exit_code = 2
    elif any_fail:
        overall = "REHEARSAL: version %s is not 0.5 and a check or row FAILED." % version_display
        exit_code = 1
    else:
        overall = "REHEARSAL: version %s is not 0.5 and row(s) MISSING." % version_display
        exit_code = 2
    for note in notes:
        print(note)
    print("Beta gate for build %s (version %s)" % (args.build, version_display))
    for row in rows:
        print("%d. %s: %s" % (row["row"], row["name"], row["status"]))
        if row["row"] == 3 and used_out:
            print("OUT 5ghz: %s" % used_out)
        for reason in row["reasons"]:
            print("   - " + reason)
    print("Failed checks in this build's reports: %s" % (len(failed) or "none"))
    for item in failed:
        print("   - " + item)
    print("Not judged by this tool: rows 7-9 (workflow, publication, release gates) "
          "and the owner's acceptance.")
    result = {
        "build": args.build,
        "version": version_display,
        "rows": rows,
        "failed_checks": failed,
        "not_judged": "rows 7-9 (workflow, publication, release gates) and the owner's acceptance",
        "out_of_scope": {"5ghz": out_reason or None, "used": used_out or None},
        "overall": overall,
        "exit_code": exit_code,
        "notes": notes,
        "tied_reports": [report.rel for report in tied],
        "untied_reports": [{"file": report.rel, "reason": why} for report, why in untied],
    }
    if args.json_path:
        try:
            with open(args.json_path, "w", encoding="utf-8") as fh:
                json.dump(result, fh, indent=1, sort_keys=True)
                fh.write("\n")
        except OSError as exc:
            print("error: cannot write JSON %s: %s" % (args.json_path, exc.strerror or exc), file=sys.stderr)
            return 2
    print(overall)
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
