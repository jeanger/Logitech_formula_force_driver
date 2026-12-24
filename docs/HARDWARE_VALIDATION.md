# Hardware validation – follow-up / Weitere Hardwaretests

Hardware diagnostic menu; normal runtime FFB code unchanged. / Hardware-Diagnosemenü; normale FFB-Steuerung unverändert.

Baseline: [2026-12-24 validation report](test-results/2026-12-24_E-UA2.md). Results of all seven follow-up tests / Ergebnisse aller sieben Folgetests: [2026-12-24 follow-up (EN/DE)](test-results/2026-12-24_E-UA2-followup.md).

Close the running driver and game before using the hardware test menu. Keep fingers and cables clear of the wheel spokes; Ctrl+C aborts, and disconnect wheel power if forces remain. / Treiber und Spiel vorher beenden. Finger und Kabel von Speichen fernhalten, Strg+C bricht ab; falls Kraft bestehen bleibt, Stromversorgung trennen.

```powershell
py wingman_driver_plus.py test 14-16
py wingman_driver_plus.py test 17-19
py wingman_driver_plus.py test 20
```

| Test | English | Deutsch |
| --- | --- | --- |
| 14 | Triangle, 10 Hz, level 45 | Dreieck, 10 Hz, Stärke 45 |
| 15 | Sawtooth up, 10 Hz, level 45 | Sägezahn aufwärts, 10 Hz, Stärke 45 |
| 16 | Sawtooth down, 10 Hz, level 45 | Sägezahn abwärts, 10 Hz, Stärke 45 |
| 17 | Spring 20 → 80, parameter update only, no play command | Feder 20 → 80, nur Parameter, kein PLAY |
| 18 | Spring 20 → 80, parameter update + stop/play | Feder 20 → 80, Parameter, Stop/Play |
| 19 | Spring 20 → 80, full re-upload | Feder 20 → 80, vollständiges Neuübertragen |
| 20 | Raw status capture for slot 1: 0.6 s before, 2 s during sine 5 Hz at level 35, 0.8 s after | Statusmitschnitt für Platz 1: 0,6 s vorher, 2 s während Sinus 5 Hz bei Stärke 35, 0,8 s danach |

Tests 17–19 deliberately match the parameters and timing of test 13, changing only the update mechanism. Describe whether the spring gets stronger and whether a transient soft spot occurs. The current results do not establish a gap-free update; repeat the comparison before changing the production default. / Tests 17–19 verwenden dieselben Parameter und Zeiten wie Test 13. Beobachten, ob die Feder stärker wird und ob ein Lenkloch auftritt. Die bisherigen Ergebnisse belegen keine unterbrechungsfreie Aktualisierung; vor Änderung der Standardeinstellung Vergleich wiederholen.

Test 20 writes `wingman_status_test.txt` with timestamps, raw packets, phase markers and a Linux-derived status interpretation, not a confirmed hardware acknowledgement. Status is diagnostic only. / Test 20 schreibt Zeitstempel, Rohpakete, Phasenmarkierungen und die Linux-Interpretation; dies ist keine bestätigte Befehlsquittierung. Status ist rein diagnostisch.

The guided test overwrites `wingman_effekte_ergebnis.txt` each invocation; save results after each group. Offline regression suite: 43 tests passed locally (mock hardware); the earlier 37 passed on Windows. The physical tests 14–20 are now documented. / Die Ergebnisdatei wird pro Aufruf überschrieben. Nach jeder Gruppe sichern. Offline: 43 Tests lokal bestanden, die früheren 37 unter Windows. Die Hardwaretests 14–20 sind jetzt dokumentiert.
