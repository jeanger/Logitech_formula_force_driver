# Experimental condition updates / Experimentelle Feder- und Dämpferupdates

**Experimental settings / Experimentelle Einstellungen.** Created 2026-12-25 from [9cd437a](https://github.com/jeanger/Logitech_formula_force_driver/commit/9cd437a80658128fdfb21c74dbacb89c42d7a674). Based on the second reviewed revision. The LFS trial below led to a new constant-force default in `wingman_driver_plus.py`. / Der LFS-Test führte im erweiterten Treiber zu einem neuen Standardwert für konstante Kräfte.

## Changes / Änderungen

- `CONDITION_CHANGE_SECONDS = 0.5`: ordinary changes of running spring/damper effects are rate-limited; small changes can wait for the roughly five-second refresh. Set to 0 to turn off this additional throttle (other changes remain). / Normale Parameteränderungen laufender Feder-/Dämpfereffekte werden begrenzt; kleine Änderungen können bis zur Auffrischung nach etwa fünf Sekunden warten. 0 deaktiviert diese zusätzliche Begrenzung.
- Effect lifecycle changes and sign/zero transitions of the resulting coefficients bypass the throttle on the next worker update. Repeated START of a running condition is treated as a parameter change. / Effektbeginn und -ende sowie Vorzeichen-/Nullwechsel der resultierenden Koeffizienten umgehen die zusätzliche Bremse beim nächsten Worker-Durchlauf. Wiederholter START zählt bei laufender Bedingung als Parameteränderung.
- Base damper: per-side coefficient and saturation checks; if only one side meets the minimum and the game specifies a centre or deadband, use base damping only. If both sides meet the minimum, retain the game's centre/deadband. / Grunddämpfung: getrennte Prüfung von Koeffizient und Sättigung je Seite; bei nur einer ausreichend starken Seite mit Mittelpunkt oder Totzone bleibt nur die Grunddämpfung. Bei zwei ausreichend starken Seiten gelten Mittelpunkt und Totzone des Spiels.
- Invalid test ranges are rejected before USB access. / Ungültige Testbereiche werden vor USB-Zugriff abgewiesen.

## Offline validation / Offline-Prüfung

64/64 tests passed locally with mocked hardware (Python 3.12). The previous Windows result of 37/37 and real-wheel tests 1–20 apply to the historical baseline. The new policy requires physical testing. / Lokal 64/64 Tests bestanden. Die früheren Windows- und Hardwaretests gelten für den damaligen Stand. Die dynamische Feder- und Dämpferregelung bleibt im Spielbetrieb zu prüfen.

From the directory containing the Python scripts / Im Skriptordner:

```powershell
py -m unittest -v test_wingman_driver_plus test_wingman_monitor
py wingman_driver_plus.py test 16-14
```

The invalid selection should report an error without connecting to the wheel. / Der ungültige Bereich muss ohne Lenkradzugriff eine Fehlermeldung ausgeben.

Close any running driver and game before the hardware menu. Keep hands and cables clear of the spokes, start at low forces, and disconnect wheel power if forces remain unexpectedly. / Laufenden Treiber und Spiel vorher schließen. Finger und Kabel von Speichen fernhalten, mit niedrigen Kräften beginnen, bei unerwartet anhaltender Kraft Stromversorgung trennen.

```powershell
py wingman_driver_plus.py test 5-7 13
```

The menu exercises hardware commands directly; it does not validate the new runtime throttling. / Das Menü prüft direkte Hardwarebefehle; die neue Begrenzung wirkt erst im Spielbetrieb.

## Game test / Spieletest

Use Live for Speed as the reference game. In a separate local copy, set `LOG_FFB_EVENTS = 1000` to capture up to 1000 reports per event type, launch the driver, drive for a few minutes, and retain `wingman_ffb_log.txt` before restarting. Compare against the baseline `9cd437a` with the same game and driver settings. Logging and host/USB timing may affect the result. / LFS als Referenzspiel nutzen. In einer separaten lokalen Kopie `LOG_FFB_EVENTS = 1000` setzen (bis zu 1000 Meldungen je Ereignistyp), Treiber starten, einige Minuten fahren und die Logdatei vor dem Neustart sichern. Mit `9cd437a` unter gleichen Einstellungen vergleichen. Logging und Host-/USB-Timing können das Ergebnis beeinflussen.

## Open issues / Offene Punkte

- A small one-sided damper reduction (39 to 35 while the other side stays at 39) was observed in simulation to wait until the five-second refresh.
- A small spring-centre shift (-4 to +4 wheel units) also waited for the refresh. This may temporarily produce force towards an outdated centre.
- Very short effects can be missed between worker updates; a 100 ms expiry at the exact floating-point boundary can be one polling cycle late.
- Repeated START for periodic effects can still trigger restarts. Base damping is absent inside a retained game deadband. Actual force continuity and reaction time remain unmeasured.

Deutsch: Kleine einseitige Dämpferänderungen (39 auf 35 bei gleichbleibender Gegenseite) und kleine Federmittelpunktänderungen (-4 auf +4) wurden in der Simulation erst bei der Auffrischung nach rund fünf Sekunden übernommen. Kurze Effekte können zwischen Worker-Durchläufen verloren gehen. Gleitkomma-Rundung kann den Ablauf um einen Durchlauf verzögern. Wiederholte STARTs periodischer Effekte können weiterhin Neustarts verursachen. Innerhalb einer übernommenen Spiel-Totzone wirkt keine Grunddämpfung. Kraftverlauf und Reaktionszeiten sind nicht vermessen.

The 0.5-second default is an experimental proposal, not a validated tuning value. Dynamic spring and damper updates still need in-game evaluation. / Der Wert 0,5 s ist ein experimenteller Vorschlag. Dynamische Feder- und Dämpferupdates müssen noch im Spiel geprüft werden.

## Live for Speed · E-UA2 · 2026-12-26

**DE** Beim ersten Lauf mit `FFB_MIN_LEVEL = 35` pendelte das Lenkrad auf gerader Strecke leicht. Nach dem Wechsel auf **20** meldete der Fahrer „hält jetzt die spur“. Daher verwenden wir 20 als experimentellen Standard in `wingman_driver_plus.py`. Für den Vergleich war nur diese Änderung vorgesehen. Zentrierung 30, Grunddämpfung 35, Kraft-Totzone 0,02 und Änderungsintervall 0,5 s blieben laut Testplan gleich. Die Loggrenze wurde lokal auf 1.000 je Ereignistyp erhöht. Fahrzeug, Strecke und Spieleinstellungen wurden nicht protokolliert. Für den zweiten Lauf liegt nur die Rückmeldung des Fahrers vor. Kurven und Curbs sind noch offen.

**EN** The driver reported mild straight-line oscillation at `FFB_MIN_LEVEL = 35` and stable tracking after reducing it to **20**. This is now the experimental default in `wingman_driver_plus.py`. The comparison was intended to keep centring at 30, base damping at 35, deadband at 0.02 and condition updates at 0.5 s. Logging was locally raised to 1,000 per event type. Car, track and game settings were not recorded. The second run has subjective feedback only. Cornering and kerb feel remain unassessed.

| First run / Erster Lauf | Result / Ergebnis |
|---|---|
| vJoy reports / Meldungen | 1,000 constant, 1,000 effect (type 1), 1,000 START, 2 ctrl, 1 gain, 1 other_11, 1 free |
| Magnitude | −1475 … +1200 on a ±10000 scale |
| Absolute magnitude below 5% / Betrag unter 5 % | 650 / 1000 |
| Below effective deadband / Unter wirksamer Schwelle | 388 / 1000 |
| Calculated off/on transitions in either direction / Rechnerische Schwellenwechsel | 37 |
| Calculated nonzero levels / Berechnete Stufen über null | 37–49 at floor 35, 22–36 at floor 20 |

**DE** Das erste Log enthält ab 01:15:56 Meldungen. Um 01:16:44 war das Limit für konstante Kräfte erreicht, die letzten Meldungen kamen um 01:18:00. Die Stufen wurden für dieselben Eingangswerte mit beiden Einstellungen berechnet. Bei `DirX = 8191` liegt der Richtungsfaktor knapp unter 1, daher liegen auch Beträge von 200 knapp unter der Schwelle. Die 37 Wechsel sind keine gezählten Motorbefehle. Es fehlen Lenkwinkel und USB-Ausgaben. Der kleinere Kraftsprung ist eine plausible Erklärung für den besseren Geradeauslauf. Das Log enthält keine vom Spiel angeforderten Feder-, Dämpfer- oder periodischen Effekte. Die dynamische Begrenzung lässt sich damit nicht beurteilen.

**EN** The first log starts at 01:15:56 and reaches the constant-force cap at 01:16:44. The final events occur at 01:18:00. Both level ranges were calculated from the same first-run input. At `DirX = 8191` the direction factor is just below one, putting absolute magnitudes of 200 just below threshold. The 37 transitions are derived from input samples. Steering angle and actual USB output were not logged. The smaller force step could explain the improvement. No game spring, damper or periodic reports were logged, so this run cannot establish how the condition throttle performs.

**Hardware checks / Gerätetests** — The invalid range `16-14` was rejected. Tests 5–7 produced weak and stronger spring resistance and medium damping. Test 13 reproduced the brief dip when the spring increased. / Der ungültige Bereich wurde abgewiesen. Tests 5–7 ergaben schwache und stärkere Feder sowie mittlere Dämpfung. Bei Test 13 war die kurze Kraftlücke erneut spürbar.
