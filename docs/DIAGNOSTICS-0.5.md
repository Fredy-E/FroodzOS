# FroodzOS 0.5 diagnostics

## 45-minute load gate (`fz-05-load`)

`fz-05-load` is the 0.5 beta power/thermal gate behind the "30-60 minute all-core load below the
written limit" row in [BETA-CRITERIA.md](releases/BETA-CRITERIA.md) and the power/thermal row in
[SUPPORT-MATRIX-0.5.md](releases/SUPPORT-MATRIX-0.5.md). It reuses `fz-powercheck`'s read-only
AC/thermal precheck and its all-core load, plus the shared `fz_diag` report writer; it changes no
thermal, cooling, cpufreq or power setting.

How the owner runs it:

1. Start the text-console boot entry (`recovery - text console, nothing saved` in the release
   menu, or the test menu's text-console load entry). Inside a desktop the gate refuses to start:
   the desktop's 80 C safety stop would end the session and the load with it.
2. Put the laptop on a hard surface, open the lid, connect the charger and stay with the laptop.
3. Run `sudo fz-05-load`. It refuses to start without an online charger, and that refusal is a
   FAIL, not a skip. The report goes to the stick's boot `Logs` folder (and the persistence copy
   when that partition is mounted) as `fz-05-load-<UTC>.json`/`.txt` with the label `B5-load`; it
   never overwrites a 0.4 `B1-load` report.

Defaults are 45 minutes and an abort at 95 C. `--minutes` accepts 1 to 60; `--abort-c` is capped
at 95 C for this gate. The load stops its workers and fails at or above the abort temperature, so
reaching 95 C fails the gate. The last line is a one-line summary: pass/fail, minutes, maximum
temperature and its zone, and the thermal guard's cpufreq cap phrase. A partial report is saved
before the load starts and replaced by the final one; an interrupt still writes the report.

`--report-dir DIR` overrides the report destination. This gate does not change `fz-04-all`, whose
load keeps the 100 C abort on purpose as the thermal-guard test.
