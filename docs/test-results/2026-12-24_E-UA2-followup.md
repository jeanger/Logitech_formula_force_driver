# E-UA2 hardware validation: follow-up / Weitere Hardwaretests — 2026-12-24

[Baseline report (tests 1–13, Windows regressions, SDL/vJoy) / Erster Testbericht](2026-12-24_E-UA2.md) · [Test instructions / Anleitung](../HARDWARE_VALIDATION.md)

## Setup / Testaufbau

- Original Logitech WingMan Formula Force E-UA2, USB ID `046D:C291`, Windows 11, Python 3.12.10; original controller and motor.
- Reference game / Referenzspiel: [Live for Speed](https://www.lfs.net/). Tests 14–20 are direct USB tests without a game or vJoy, not game compatibility tests. / Tests 14–20 sind direkte USB-Tests ohne Spiel oder vJoy, keine Spielekompatibilitätstests.
- Tested revision / Getesteter Stand: [51ab921](https://github.com/jeanger/Logitech_formula_force_driver/commit/51ab921446ff488462f8cac1a8b72e321db0c753), downloaded as `wingman_driver_validation.py`.
- Commands: `py wingman_driver_validation.py test 14-16`, `test 17-19`, `test 20`.
- Offline regressions: 43/43 passed locally with Python 3.12.16 and mocked hardware; the earlier 37/37 suite passed on the actual Windows installation. The expanded Windows suite has not yet been reported. / Offline-Tests: 43/43 lokal mit Python 3.12.16 und simulierten Geräten; die frühere Suite mit 37/37 auf dem Windows-Testsystem. Die erweiterte Suite wurde dort noch nicht nachgewiesen.

## Results / Ergebnisse

The tester's original German descriptions are preserved below. These are tactile observations, not instrumented torque measurements. / Originalaussagen des Testers; subjektive Wahrnehmung, keine Drehmomentmessung.

| Test | Configuration / Einstellungen | Original observation / Beobachtung | English interpretation |
|---|---|---|---|
| 14 | Triangle / Dreieck, 10 Hz, level 45, 2 s | ganz leichte vibration links/rechts | Very light alternating vibration |
| 15 | Sawtooth up / Sägezahn aufwärts, 10 Hz, level 45, 2 s | tokkern | Tapping sensation |
| 16 | Sawtooth down / Sägezahn abwärts, 10 Hz, level 45, 2 s | mehr tokkern | More pronounced tapping |
| 17 | Spring / Feder 20 → 80, parameter update only | wird stärker, aber ist kurz ganz weg bevor es stärker wird, script-bedingt? | Stronger after brief loss of resistance; no explicit stop/replay at update |
| 18 | Spring / Feder 20 → 80, stop/play | da war auch ein ganz kurzes loch 1/5 sekunde oder so | Brief gap, estimated about 0.2 s, not timed |
| 19 | Spring / Feder 20 → 80, full upload | ja, wurde stärker | Stronger; absence of a force gap was not explicitly reported |
| 20 | Status capture / Statusmitschnitt, sine 5 Hz, level 35 | ein sanften kurzen miniruck | A gentle short small jerk |

### Interpretation (EN)

All three additional periodic effect codes produced a tactile response. Their exact waveform, sign, amplitude and frequency were not independently measured. Both spring parameter-only and full-upload updates increased resistance. Test 17 has no programmed stop, replay or pause at the update; nevertheless a transient force loss was reported. USB/firmware handling is a plausible explanation, not demonstrated. Test 18 explicitly stops and restarts the slot. Test 19 is promising but does not establish a gap-free update. Test 13 (baseline, parameters plus PLAY) also had a brief soft spot. A repeatable comparison at the same wheel angle and comparable movement is needed before changing runtime behavior. Test 20 shows reported playback, not continuous mechanical force: the tester felt only a short jerk.

### Einordnung (DE)

Alle drei zusätzlichen periodischen Effektcodes erzeugten eine spürbare Reaktion. Exakte Wellenform, Vorzeichen, Amplitude und Frequenz wurden nicht unabhängig vermessen. Sowohl die reine Parameteränderung als auch die vollständige Neuübertragung erhöhten den Federwiderstand. Bei Test 17 ist an der Änderungsstelle kein programmierter STOP, PLAY oder eine Pause vorgesehen; trotzdem wurde kurzzeitig Kraftverlust wahrgenommen. Die USB-/Firmware-Verarbeitung ist eine plausible, aber nicht bewiesene Ursache. Test 18 stoppt und startet den Effekt explizit. Bei Test 19 wurde kein Kraftloch erwähnt, dessen Ausbleiben ist damit noch nicht bestätigt. Auch bei Test 13 (Parameter + PLAY) gab es eine weiche Stelle. Vor Änderungen im Spielbetrieb ist ein wiederholbarer Vergleich bei gleichem Lenkwinkel und vergleichbarer Bewegung nötig. Test 20 bestätigt den gemeldeten Wiedergabestatus, nicht die kontinuierliche Motorkraft: Der Tester spürte nur einen kurzen Ruck.

## Outgoing USB payloads / Gesendete USB-Nutzdaten

From the driver's actual debug output (not a bus-level capture). / Aus der tatsächlichen Debug-Ausgabe des Treibers, kein Mitschnitt auf USB-Busebene.

All batches used initialization / Initialisierung:
```text
42 04
43 7f
40 04 01
40 03 00
40 04 01
```

Tests 14–16 shared the following commands; the effect definition differed as shown below. / Gemeinsame Befehle, jeweils mit einer der drei Effektdefinitionen:
```text
04 10 00 2d 00 00 64 00
02 1c 00 00 00 2d 00 00 2d
# 14
01 01 21 20 10 27 40 00 00 10 00 1c 00 00 00
# 15
01 01 23 20 10 27 40 00 00 10 00 1c 00 00 00
# 16
01 01 24 20 10 27 40 00 00 10 00 1c 00 00 00
# PLAY and STOP for each individual test
41 01 01 01
41 01 00 00
```

Tests 17–19 shared the initial spring (slot 4); after four seconds the coefficient and saturation were increased from 20 to 80. / Gemeinsamer Federstart, nach vier Sekunden Änderung von Koeffizient und Sättigung von 20 auf 80:
```text
05 5e 00 14 14 00 00 00 00 14 14
05 66 00 00 00 00 00 00 00 00 00
01 04 40 c0 10 27 00 00 00 5e 00 66 00 00 00
41 04 01 01
```

```text
# 17: parameters only
05 5e 00 50 50 00 00 00 00 50 50

# 18: parameters + STOP/PLAY
05 5e 00 50 50 00 00 00 00 50 50
41 04 00 00
41 04 01 01

# 19: full upload + PLAY
05 5e 00 50 50 00 00 00 00 50 50
05 66 00 00 00 00 00 00 00 00 00
01 04 40 c0 10 27 00 00 00 5e 00 66 00 00 00
41 04 01 01

# Each test ended four seconds later with
41 04 00 00
```

Test 20:
```text
04 10 00 23 00 00 c8 00
02 1c 00 00 00 23 00 00 23
01 01 22 20 10 27 40 00 00 10 00 1c 00 00 00
41 01 01 01
41 01 00 00
```

All batches printed the same shutdown sequence documented in the [baseline](2026-12-24_E-UA2.md); no USB errors were reported. / Alle Durchläufe zeigten dieselbe Abschaltfolge wie im ersten Bericht; keine USB-Fehler gemeldet.

## Test 20: incoming status / Eingehender Status

| Phase | Nominal sampling time / Sollzeit | Status packets | Slot 1 playing | Slot 1 stopped |
|---|---:|---:|---:|---:|
| before | 0.6 s | 34 | 0 | 4 |
| during | 2 s | 100 | 10 | 0 |
| after | 0.8 s | 41 | 0 | 4 |
| Total / Summe | 3.4 s | 175 | 10 | 8 |

Extract from supplied `wingman_status_test.txt`: all 18 target-slot reports and selected other packets/phase markers; other slots omitted for readability. / Ausschnitt aus der gelieferten Datei: sämtliche 18 Meldungen für Platz 1 und ausgewählte weitere Pakete/Phasenmarkierungen; andere Plätze gekürzt.
```text
# 0.000s: before
0.000 before 02 03 00 19
0.016 before 02 03 01 00
0.032 before 02 07 02 00
0.172 before 02 07 01 00
0.375 before 02 07 01 00
0.579 before 02 07 01 00
# 0.610s: START slot 1
# 0.625s: during
0.641 during 02 07 04 00 1c 00 10 00
0.766 during 02 07 81 e6
0.969 during 02 07 81 e6
1.172 during 02 07 81 e6
1.375 during 02 07 81 e6
1.579 during 02 07 81 e6
1.782 during 02 07 81 e6
1.969 during 02 07 81 e6
2.172 during 02 07 81 e6
2.375 during 02 07 81 e6
2.579 during 02 07 81 e6
# 2.625s: STOP slot 1
# 2.625s: after
2.782 after 02 07 01 e6
2.985 after 02 07 01 e6
3.188 after 02 07 01 e6
3.391 after 02 07 01 e6
```

**EN:** Slots 0–9 were reported cyclically. The observed target slot's bit 7 agrees with the Linux playback decode for all 18 samples; the lower seven bits identify its slot. During the active sampling window there were about 50 status reports/s overall, and slot 1 arrived on average every 201 ms (1.813 s across nine intervals). The first active report was 156 ms after the START marker and the first stopped report 157 ms after STOP. These are report observation delays, NOT motor response times or command acknowledgement latencies: the reports cycle and the timestamps are host-side. The last byte `e6` persisted after STOP. Flags changed from `03` to `07` before the test effect started. Neither that flag change nor the meaning of the last byte or extended packet at 0.641 s is established. Status is diagnostic only.

**DE:** Die Plätze 0–9 wurden zyklisch gemeldet. Bit 7 des dritten Bytes stimmt bei allen 18 Stichproben für Platz 1 mit der Linux-Wiedergabedekodierung überein; die unteren sieben Bits bezeichnen den Platz. Während der aktiven Phase kamen etwa 50 Statusmeldungen pro Sekunde, Platz 1 im Mittel alle 201 ms (1,813 s über neun Intervalle). Die erste Aktivmeldung kam 156 ms nach der START-Markierung, die erste Stopmeldung 157 ms nach STOP. Das sind Beobachtungsverzögerungen der Meldungen, KEINE Motorreaktionszeiten oder Befehlsquittierungslatenzen: Die Meldungen sind zyklisch, Zeitstempel entstehen auf dem Host. Das letzte Byte `e6` blieb nach STOP erhalten. Die Flags wechselten vor Effektstart von `03` auf `07`. Bedeutung dieses Wechsels, des letzten Bytes und des verlängerten Pakets bei 0,641 s ist nicht nachgewiesen. Status dient nur der Diagnose.

No changes to normal runtime force handling were made for these tests. / Die FFB-Steuerung im normalen Spielbetrieb blieb für diese Tests unverändert.
