# WingMan Formula Force: Zusammenspiel und Steuercodes

[English version](IFORCE_PROTOCOL.md) · Stand: 26.12.2026

Technische Dokumentation für das Logitech WingMan Formula Force (E-UA2, USB-ID `046D:C291`) und `wingman_driver_plus.py`. Nicht mit dem Formula Force GP verwechseln.

Das Lenkrad arbeitet mit I-Force, nicht mit einem unmittelbar für moderne Windows-Spiele nutzbaren USB-HID-PID-Interface. Das Python-Programm verbindet dessen eigene USB-Pakete mit einem virtuellen vJoy-Gerät.

## Überblick

```mermaid
flowchart TD
    G["Spiel / DirectInput"] <-->|"Achsen, Tasten / FFB-Effekte"| V["vJoy-Gerät 1"]
    V <-->|"vJoy-Berichte / Eingabewerte"| P["wingman_driver_plus.py"]
    P <-->|"USB-Daten über PyUSB + libusb"| W["WinUSB"]
    W <-->|"I-Force: Eingabe, Status / Befehle"| L["WingMan Formula Force"]
    Z["Zadig: einmalige Einrichtung"] -.-> W
```

| Baustein | Aufgabe | Wann nötig |
| --- | --- | --- |
| Zadig | WinUSB dem betreffenden USB-Gerät zuordnen | Einmal bei der Einrichtung |
| WinUSB | USB-Schnittstelle für PyUSB/libusb bereitstellen | Wird beim Anschluss des Geräts geladen |
| Python | Eingaben skalieren, FFB-Effekte verwalten und in I-Force übersetzen | Muss während des Spielens laufen |
| vJoy | Virtuelles Lenkrad für das Spiel, FFB-Rückkanal | Gerät 1 mit Achsen X/Y/Z, 6 Tasten und gewünschten Effekten konfigurieren |

Vor Monitor oder Hardwaretest beide Treibervarianten beenden; nicht gleichzeitig auf das USB-Gerät zugreifen. Der erweiterte Treiber benötigt `pyvjoyffb==0.4`, `pyusb` und `libusb-package`.

**Testgrundlage.** Die Paketlayouts folgen dem Python-Treiber und dem Linux-I-Force-Treiber. Die Berichte zu [Tests 1–13](test-results/2026-12-26_E-UA2.md) und [Tests 14–20](test-results/2026-12-24_E-UA2-followup.md) vom 24.12.2026 ergänzen die Beobachtungen vom 22.12.2026. Sie unterscheiden Konsolenausgaben, empfangene USB-Nutzdaten und subjektive Eindrücke. Offline-Tests allein belegen das Verhalten der Hardware nicht.

Codes und Adressen stehen in Hexadezimal, sofern nicht anders angegeben. Mehrbytewerte werden little-endian übertragen: `10 27` entspricht `0x2710` = 10000 (dezimal). Byteindizes zählen ab 0 und schließen das erste Pakettypbyte ein.

## Was das Lenkrad sendet

Lenkung, Pedale und Tasten stecken zusammen in einem einzigen Paket, das mit `03` beginnt. Es gibt also keinen eigenen Code pro Aktion, sondern es ändert sich das jeweilige Byte.

### Eingabepaket 03

| Byte | Inhalt | Werte |
| --- | --- | --- |
| 0 | Pakettyp | `03` |
| 1 und 2 | Lenkung, mit Vorzeichen | etwa -2048 (ganz links) über 0 (Mitte) bis +2047 (ganz rechts) |
| 3 | Gaspedal | `ff` losgelassen, `00` ganz durchgetreten |
| 4 | Bremspedal | `ff` losgelassen, `00` ganz durchgetreten |
| 5 | wird vom Treiber nicht ausgewertet | Bedeutung nicht geklärt |
| 6 | Tasten, ein Bit pro Taste | siehe nächste Tabelle |
| 7 | Im Linux-I-Force-Layout: oberes Nibble = Hat-Richtung; unteres Nibble ggf. zweite Hat-/Tasteninformation | `f0` laut Beobachtung; der Python-Treiber ignoriert dieses Byte |

### Aktion und Code

Die Beispiele sind aus dem Paketformat gebildet. `..` steht für das nicht geklärte Byte 5.

| Aktion | Was sich ändert | Beispielpaket |
| --- | --- | --- |
| Nichts gedrückt, Lenkrad in der Mitte | Ruhezustand | `03 00 00 ff ff .. 00 f0` |
| Ganz nach links | Byte 1 und 2 = `00 f8` | `03 00 f8 ff ff .. 00 f0` |
| Ganz nach rechts | Byte 1 und 2 = `ff 07` | `03 ff 07 ff ff .. 00 f0` |
| Vollgas | Byte 3 = `00` | `03 00 00 00 ff .. 00 f0` |
| Vollbremsung | Byte 4 = `00` | `03 00 00 ff 00 .. 00 f0` |
| Linkes Paddel | Byte 6 = `01` | `03 00 00 ff ff .. 01 f0` |
| Rechtes Paddel | Byte 6 = `02` | `03 00 00 ff ff .. 02 f0` |
| Taste oben links | Byte 6 = `04` | `03 00 00 ff ff .. 04 f0` |
| Taste oben rechts | Byte 6 = `08` | `03 00 00 ff ff .. 08 f0` |
| Taste unten links | Byte 6 = `10` | `03 00 00 ff ff .. 10 f0` |
| Taste unten rechts | Byte 6 = `20` | `03 00 00 ff ff .. 20 f0` |

Mehrere Tasten gleichzeitig werden addiert: Linkes Paddel und Taste oben links ergeben `01` + `04` = `05`.

### Statuspaket 02

Der Treiber empfängt Statusmeldungen, verwendet sie aber nicht für die FFB-Steuerung. Das folgende Layout entspricht der Interpretation im Linux-Treiber (USB-Paket einschließlich ID):

| Byte | Bedeutung |
| --- | --- |
| 0 | `02` (Status) |
| 1 | Statusflags; Linux wertet Bit 1 als `BTN_DEAD` aus. Kein nachgewiesener Zähler. |
| 2 | Bit 7 = Effekt läuft, Bits 0–6 = Nummer des Effekts |
| 3 | Hier nicht näher ausgewertet |
| ab 4 | Ggf. Adressen aktualisierter Effektblöcke, je zwei Byte little-endian |

Beispiele: `02 07 80` = Effektplatz 0 läuft, `02 07 00` = Platz 0 gestoppt, jeweils **nach Linux-Interpretation**. Der [Folgetest vom 24.12.2026](test-results/2026-12-24_E-UA2-followup.md#test-20-incoming-status--eingehender-status) zeigte die Plätze 0–9 zyklisch mit etwa 50 Meldungen pro Sekunde insgesamt und einer Meldung pro Platz etwa alle 200 ms. Für Platz 1 meldeten alle vier Stichproben vorher und alle vier danach inaktiv, alle zehn währenddessen aktiv. Das vierte Byte `e6` blieb nach STOP erhalten; vor START wechselten die Flags von `03` auf `07`. Die genaue Bedeutung ist weiterhin offen. Ein solcher Status ist keine garantierte Bestätigung für jeden gesendeten USB-Befehl.

Der korrigierte Monitor maskiert kein Statusbyte mehr: insbesondere Änderungen im dritten Byte bleiben sichtbar. Identische Pakete werden standardmäßig unterdrückt; `--all` schaltet die Filterung ab.

### Antworten beim Start

Beim Start fragt der Treiber das Lenkrad per USB-Control-Transfer ab (Request Type `c1`, Request = ASCII-Buchstabe, Value/Index = 0, bis zu 16 Antwortbytes). Die folgende Bedeutung bzw. die angegebenen Gerätewerte stammen aus I-Force und den bisherigen Projektbeobachtungen; der Treiber prüft diese Antworten nicht und konfiguriert den Speicher nicht dynamisch anhand dieser Werte:

| Anfrage | Antwort |
| --- | --- |
| `O` | Lenkrad ist bereit |
| `M` | Hersteller 046D (Logitech) |
| `P` | Produkt C291 |
| `B` | 200 Byte Effektspeicher |
| `N` | 10 Effektplätze |

## Was bei vJoy ankommt

Das Skript rechnet jeden Wert in den vJoy-Bereich von 1 bis 32768 um. Die Umrechnung ist linear, eine Progressivlenkung entsteht also nicht im Treiber.

| Am Lenkrad | In vJoy | Umrechnung (dezimal) |
| --- | --- | --- |
| Lenkung | X-Achse | links 1, Mitte 16389, rechts 32768 |
| Gaspedal | Y-Achse | losgelassen 1, durchgetreten 32768 |
| Bremspedal | Z-Achse | losgelassen 1, durchgetreten 32768 |
| Linkes Paddel | Taste 1 | Bit `01` |
| Rechtes Paddel | Taste 2 | Bit `02` |
| Oben links | Taste 3 | Bit `04` |
| Oben rechts | Taste 4 | Bit `08` |
| Unten links | Taste 5 | Bit `10` |
| Unten rechts | Taste 6 | Bit `20` |

Mit `PEDAL_MODE = "combined"` liegen Gas und Bremse gemeinsam auf der Y-Achse, die Z-Achse bleibt dann in der Mitte.

## Steuercodes an das Lenkrad

Jeder USB-OUT-Befehl beginnt mit einem Codebyte, danach folgen die Daten. `40` bis `43` steuern Zentrierung, Wiedergabe, Aktivierung und Gain. Mit `01` bis `05` werden Effektdefinitionen und Parameterblöcke übertragen; `41` startet oder stoppt den Effekt.

### Befehle mit sofortiger Wirkung

| Befehl | Wirkung |
| --- | --- |
| `42 04` | Force Feedback einschalten, der Treiber setzt die Zentrierung anschließend separat |
| `42 01` | Force Feedback ausschalten |
| `43 00` bis `43 7f` | Gesamtstärke von 0 bis 100 % |
| `40 04 01` | Zentrierfeder ansprechen, vor und nach dem Setzen der Stärke |
| `40 03 00` bis `40 03 7f` | Stärke der Zentrierfeder, `00` = aus |
| `41 nn 01 01` | Effekt auf Platz `nn` einmal abspielen |
| `41 nn 00 00` | Effekt auf Platz `nn` stoppen |

### Befehle, die einen Effekt ablegen

| Code | Inhalt | Daten der Reihe nach |
| --- | --- | --- |
| `03` | Stärke der konstanten Kraft | Adresse (2 Byte), Stärke |
| `02` | Hüllkurve | Adresse (2), Anstiegszeit (2), Anfangsstärke, Abklingzeit (2), Endstärke |
| `04` | Schwingung | Adresse (2), Stärke, Versatz, Phase, Periode in ms (2) |
| `05` | Feder oder Dämpfer | Adresse (2), Kraft rechts, Kraft links, Mitte (2), Totzone (2), Grenze rechts, Grenze links |
| `01` | Der Effekt selbst | Platz, Art, Achsen/Trigger-Taste, Dauer in ms (2), Richtung, Trigger-Wiederholabstand (2), Adresse 1 (2), Adresse 2 (2), Startverzögerung (2) |

### Art des Effekts (drittes Byte im Befehl 01)

| Code | Effekt | Am echten Lenkrad bestätigt |
| --- | --- | --- |
| `00` | Konstante Kraft (Druck) | ja |
| `20` | Vibration Rechteck | ja |
| `21` | Vibration Dreieck | spürbar |
| `22` | Vibration Sinus | ja |
| `23` | Vibration Sägezahn aufwärts | spürbar |
| `24` | Vibration Sägezahn abwärts | spürbar |
| `40` | Feder | ja |
| `41` | Dämpfer | ja |

### Richtung

| Code | Wirkung bei konstanter Kraft |
| --- | --- |
| `40` | drückt nach links |
| `c0` | drückt nach rechts |
| `00` und `80` | keine X-Kraft erwartet; nicht vom Treiber für konstante Kraft verwendet |

### Plätze im Speicher des Lenkrads

Der Treiber nutzt sechs der laut bisherigen Geräteabfragen zehn Plätze (200 Byte Effektspeicher). Die Adressen der verwendeten Parameterblöcke sind fest; die drei Vibrationsplätze werden dynamisch aktiven vJoy-Effektblöcken zugeordnet. Adresse 1 und 2 sind die Blöcke, auf die der Befehl `01` verweist. Blockgrößen nach Linux: Magnitude 2, Periode 12, Hüllkurve 14, Bedingung 8 Byte; genutzt werden Adressen 0x00–0x7d.

| Platz | Verwendung | Adresse 1 | Adresse 2 |
| --- | --- | --- | --- |
| 0 | Konstante Kraft | `0000` Stärke | `0002` Hüllkurve |
| 1 | Vibration 1 | `0010` Schwingung | `001c` Hüllkurve |
| 2 | Vibration 2 | `002a` Schwingung | `0036` Hüllkurve |
| 3 | Vibration 3 | `0044` Schwingung | `0050` Hüllkurve |
| 4 | Feder | `005e` Lenkachse | `0066` zweite Achse, leer |
| 5 | Dämpfer | `006e` Lenkachse | `0076` zweite Achse, leer |

### Eigenheiten dieses Lenkrads

- Bei den bisherigen E-UA2-Tests bestimmte die **Hüllkurve** (`02`) die spürbare Stärke der konstanten Kraft; der Stärkeblock (`03`) bleibt im Treiber auf 127. Keine allgemeine Aussage über alle I-Force-Geräte.
- Unter etwa 30 bis 35 (dezimal) war der Druck im bisherigen Test kaum bzw. nicht spürbar; das ist kein kalibrierter Kraftwert.
- Die Hardwaredauer `ff ff` funktionierte laut bisherigen Tests nicht. Der Treiber nimmt 10 Sekunden und startet den Effekt etwa alle 5 Sekunden neu.
- Eine laufende Vibration übernimmt neue Werte erst nach einem erneuten Startbefehl `41`.

## Beispiele: komplette Befehlsfolgen

Vibration, Feder und Druck stammen aus den Testprotokollen vom 22.12.2026 am echten Lenkrad. Start und Ende sind aus dem Treibercode abgeleitet. Die Beispiele zeigen die verwendeten Formate, keine vollständigen USB-Captures. Bei manuellen Hardwaretests mit geringer Kraft beginnen; Hände von den Anschlägen fernhalten. Bei unerwarteter Kraft die Stromversorgung trennen.

### Langsame Vibration (5 Schwingungen pro Sekunde)

| Befehl | Bedeutung |
| --- | --- |
| `04 10 00 2d 00 00 c8 00` | Schwingung an Adresse 0010: Stärke 45, kein Versatz, Phase 0, Periode 200 ms |
| `02 1c 00 00 00 2d 00 00 2d` | Hüllkurve an Adresse 001c: am Anfang und Ende Stärke 45 |
| `01 01 22 20 10 27 40 00 00 10 00 1c 00 00 00` | Platz 1, Sinus, 10 Sekunden, Richtung links, verweist auf 0010 und 001c |
| `41 01 01 01` | Platz 1 starten |
| `41 01 00 00` | Platz 1 stoppen |

Für eine schnellere Vibration ändert sich nur die Periode: `28 00` sind 40 ms, also 25 Schwingungen pro Sekunde.

### Druck nach links

| Befehl | Bedeutung |
| --- | --- |
| `03 00 00 7f` | Stärkeblock an Adresse 0000, immer voll |
| `02 02 00 00 00 3c 00 00 3c` | Hüllkurve an Adresse 0002: Stärke 60, sie bestimmt die Kraft |
| `01 00 00 20 10 27 40 00 00 00 00 02 00 00 00` | Platz 0, konstante Kraft, 10 Sekunden, Richtung `40` = links |
| `41 00 01 01` | Platz 0 starten |

Für Druck nach rechts steht im dritten Befehl `c0` statt `40`. Stoppen mit `41 00 00 00`.

### Mittlere Feder

| Befehl | Bedeutung |
| --- | --- |
| `05 5e 00 3c 3c 00 00 00 00 3c 3c` | Lenkachse: Kraft rechts und links 60, Mitte 0, keine Totzone, Grenze 60 |
| `05 66 00 00 00 00 00 00 00 00 00` | Zweite Achse: nicht benutzt |
| `01 04 40 c0 10 27 00 00 00 5e 00 66 00 00 00` | Platz 4, Feder, 10 Sekunden |
| `41 04 01 01` | Platz 4 starten |

Stoppen mit `41 04 00 00`. Der Dämpfer ist genauso aufgebaut, nur mit Platz 5, Art `41` und den Adressen 006e und 0076; stoppen mit `41 05 00 00`.

### Start des Treibers

Voraussetzung ist erfolgreiche vJoy-FFB-Callback-Registrierung.

1. `42 04` schaltet Force Feedback ein.
2. `43 7f` setzt die Gesamtstärke auf 100 %.
3. `40 04 01`, `40 03 00`, `40 04 01` setzt die Zentrierfeder auf 0.
4. `40 04 01`, `40 03 1e`, `40 04 01` stellt sie im Worker bei aktiven Aktuatoren auf 30 (`CENTRING_STRENGTH`).
5. `05 6e 00 23 23 00 00 00 00 23 23` und die folgenden Befehle starten im Worker die Grunddämpfung mit 35 (`BASE_DAMPER`), sofern Aktuatoren aktiv sind. Zentrierung und Grunddämpfer werden im Worker verwaltet.

### Ende des Treibers

1. `42 01` schaltet Force Feedback aus.
2. `41 00 00 00` bis `41 05 00 00` stoppt alle sechs Plätze.
3. `40 04 01`, `40 03 00`, `40 04 01` setzt die Zentrierfeder auf 0.
4. `42 01` schaltet zur Sicherheit noch einmal aus.

Jeder Shutdown-Befehl wird auch dann versucht, wenn ein anderer fehlschlägt.

## Vom Spiel zum Lenkrad

Das Spiel kennt die Codes des Lenkrads nicht. Es schickt Effekte an vJoy, und das Skript macht daraus die passenden Steuercodes.

### Pakete von vJoy

| Paket | Inhalt | Was das Skript daraus macht |
| --- | --- | --- |
| `01` | Effektart, Dauer, Stärke, Richtung | merkt sich die Einstellungen für diesen Effekt |
| `03` | Werte für Feder und Dämpfer | Befehl `05` |
| `04` | Werte für Vibration | Befehle `04` und `02` |
| `05` | Konstante Kraft, -10000 bis +10000 | Befehl `02`, bei neuem Druck oder Richtungswechsel auch `03` und `01` |
| `0a` | 1 = Start, 2 = Solo-Start, 3 = Stopp | Ändert den Effektzustand; Worker startet/stoppt ggf. mit `41` |
| `0b` | Effekt freigeben | Effektblock entfernen; Worker berechnet die verbleibenden Kräfte neu |
| `0c` | Gerätesteuerung, siehe unten | alle Kräfte schalten |
| `0d` | Gesamtstärke 0 bis 255 | wird in jede Kraft eingerechnet, `43` bleibt auf 100 % |

Die vJoy-Nummern haben nichts mit den gleich aussehenden Codes des Lenkrads zu tun.

### Gerätesteuerung (vJoy-Paket 0c)

| Wert | Bedeutung |
| --- | --- |
| 1 | Motoren ein |
| 2 | Motoren aus |
| 3 | Alle Spieleffekte stoppen; Grunddämpfung und Zentrierung können aktiv bleiben |
| 4 | Reset: Effekte löschen, Pause aufheben, Motoren ein |
| 5 | Pause |
| 6 | Weiter |

Bei „Motoren aus“, Pause oder Gesamtstärke 0 ruhen auch Zentrierfeder und Grunddämpfung (die Hardwareversorgung wird dabei nicht zwingend abgeschaltet). Zwischen 1 und 255 wird die vJoy-Gesamtstärke in Spieleffekte eingerechnet, nicht proportional in Zentrierung oder den Grunddämpfer.

### Effektarten im Vergleich

| Effekt | Nummer bei vJoy | Code am Lenkrad |
| --- | --- | --- |
| Konstante Kraft | 1 | `00` |
| Rechteck | 3 | `20` |
| Sinus | 4 | `22` |
| Dreieck | 5 | `21` |
| Sägezahn aufwärts | 6 | `23` |
| Sägezahn abwärts | 7 | `24` |
| Feder | 8 | `40` |
| Dämpfer | 9 | `41` |

Rampe, Trägheit, Reibung und vom Spiel vorgegebene Hüllkurven gibt der Treiber nicht weiter.

### Umrechnung der Stärke

Die Werte gelten für die Standardeinstellungen, volle Effekt- und Gesamtverstärkung, einen einzelnen Spieleffekt und volle X-Richtung. Bei der Feder wird ein symmetrischer Koeffizient mit ausreichender Sättigung angenommen. Die Zahlen sind Protokollwerte, keine gemessenen Drehmomente.

| Kraft im Spiel | Konstante Kraft | Vibration | Feder |
| --- | --- | --- | --- |
| 25 % | 47 (`2f`) | 33 (`21`) | 12 (`0c`) |
| 50 % | 74 (`4a`) | 47 (`2f`) | 25 (`19`) |
| 100 % | 127 (`7f`) | 74 (`4a`) | 50 (`32`) |

Der erweiterte Treiber ignoriert konstante Kräfte unter 2 % und skaliert oberhalb der Totzone mit `FFB_MIN_LEVEL=20`. Bei `BASE_DAMPER=35` müssen Koeffizient und Sättigung je Seite mindestens 35 erreichen. Erfüllt nur eine Seite diese Bedingung, wird sie nur bei Mittelpunkt und Totzone null mit der Grunddämpfung kombiniert. Andernfalls gilt allein die Grunddämpfung. Erfüllen beide Seiten die Bedingung, übernimmt der Treiber Mittelpunkt und Totzone des Spiels. Siehe [Aktualisierungsintervalle und LFS-Ergebnisse](EXPERIMENTAL_CONDITION_UPDATES.md).

## Effektverwaltung und Zeitverhalten

- Eingaben: USB-Lese-Timeout 100 ms; gültige Eingabepakete (Typ 03, mindestens 7 Byte) werden unmittelbar an vJoy gemeldet. Keine feste gemessene Eingaberate.
- Das vJoy-Callback speichert Effektparameter und Spielzustand unter einem Lock; der FFB-Worker ist der einzige USB-OUT-Schreiber im laufenden Betrieb. Der Hauptthread empfängt USB-Eingaben.
- Konstante Kräfte: Summe der vorzeichenbehafteten, auf X projizierten und mit Effekt-Gain skalierten Kräfte; Geräte-Gain anwenden und Ergebnis auf −1…+1 begrenzen. Eine gemeinsame Hardware-Kraft, nicht ein Platz pro Spieleffekt.
- Periodische Effekte: maximal die drei stärksten (nach berechnetem Level); feste Hardwareplätze 1–3, dynamische Zuordnung anhand des vJoy-Index. Kleine Änderungen werden gedrosselt: größere nach mindestens 100 ms, kleinere nach 250 ms; die normale Prüfung erfolgt höchstens rund alle 50 ms. Bei Parameterupdates versucht der Treiber die Phase näherungsweise fortzuführen; eine explizit geänderte Phase hat Vorrang.
- Feder und Dämpfer: je ein Hardwareplatz. Der Treiber wählt je Typ die stärkste aktive Bedingung nach Summe der absoluten X-Koeffizienten; berücksichtigt Richtung der Koeffizienten, Mitte, Totzone und Sättigungen. Die Grunddämpfung kann die gewählte Dämpfung ersetzen.
- Dauer: Standardmäßig begrenzt die vom Spiel gesetzte Laufzeit × LoopCount den logischen Effekt; 0, 0x7fff und 0xffff werden als unendlich behandelt, ebenso LoopCount ≥ 255. Pause friert die logische Laufzeit ein. Nach Ablauf kann auch eine spätere Änderung der Dauer den Effekt nicht ohne START reaktivieren. Expliziter START/Solo-START setzt die Zeit neu; periodische Effekte bekommen eine neue Start-ID (auch nach FREE/RESET), werden bei Bedarf gestoppt und mit der angeforderten Phase neu übertragen.
- Ein Hardwareeffekt hat unabhängig davon eine programmierte Dauer von 10 s; etwa alle 5 s wird ein weiterhin benötigter Effekt erneuert. Das ist kein Zeitlimit für das Spiel.
- Der Worker wartet auf Zustandsänderungen oder ein Timeout von 50 ms und wartet zusätzlich 20 ms zwischen Schleifen. Damit liegt die Obergrenze für konstante Kräfte bei etwa 50 Aktualisierungen/s; zusätzliche Effekte werden höchstens rund 20-mal/s geprüft. USB-Latenzen, Drosselung und Scheduling können die Rate weiter senken. Keine Echtzeit-Garantie.
- Bei USB-Ausgabefehlern unternimmt der Worker bis zu fünf aufeinanderfolgende Versuche, die Kräfte zu synchronisieren; unbekannte Hardwarezustände werden neu übertragen oder gestoppt. Bei wiederholten Fehlern schaltet der FFB-Worker ab und versucht alle Shutdown-Befehle; Lenkung/Pedale bleiben bei funktionierender USB-Eingabe aktiv. Bei fünf aufeinanderfolgenden USB-Lesefehlern beendet sich der Haupttreiber. Unerwartete Programmierfehler werden nicht als USB-Fehler wiederholt.
- Standard ist ein expliziter START. Für einen Neustart des Skripts während eines Spiels existiert die optionale, standardmäßig deaktivierte Einstellung `ALLOW_MIDGAME_RESUME` für konstante Kräfte.

## Diagnose und Tests

Im Verzeichnis `Logitech_formula_force_driver`:

```powershell
py wingman_monitor.py
py wingman_monitor.py --all
py wingman_driver_plus.py test
py -m unittest -v test_wingman_driver_plus test_wingman_monitor
```

Monitor und Hardwaretest nicht gleichzeitig mit dem laufenden Treiber starten. Der Monitor sendet keine I-Force-FFB-Befehle, richtet aber die USB-Konfiguration ein. Er zeigt alle geänderten Bytes und eine als Linux-Interpretation gekennzeichnete Statusdekodierung. `--all` zeigt auch identische Pakete. Im laufenden Treiber zeigt `DEBUG_FFB = True` die OUT-Befehle und geänderte eingehende Statuspakete (für Diagnose, nicht als Bestätigung oder Regelgröße). Debug-Ausgaben können das Timing beeinflussen.

Die 64 Offline-Tests (frühere 37 unter Windows bestanden; erweiterte Suite lokal mit simulierten Geräten bestanden) prüfen die Effektzustände, Gain, Pause, Ablauf, Wiederanlauf, Fehlerbehandlung und Statusmeldungsfilter ohne physische USB-Geräte. Der Hardwaretest kann das Lenkrad bewegen. Kein automatischer Regelkreis auf Basis der Statusmeldungen; die beobachteten START-/STOP-Meldungen bestätigen die diagnostische Dekodierung, aber weder einen Regelkreis noch garantierte Befehlsquittierungen.

## Noch offen

- Dreieck und beide Sägezahnformen erzeugten in Tests 14–16 eine spürbare Reaktion; keine messtechnische Bestätigung der Wellenform.
- Byte 5 im Eingabepaket, die genaue Bedeutung aller Statusflags und Statusadressen sowie die allgemeine Zuverlässigkeit der Playback-Meldungen über den belegten Test mit Platz 1 hinaus bleiben zu prüfen.
- Federupdates mit reinen Parametern, STOP/PLAY und vollständigem Upload wurden in Tests 17–19 verglichen. Reine Parameteränderung erhöhte den Widerstand, jedoch mit einem kurzzeitigen Lenkloch. Eine unterbrechungsfreie Aktualisierung ist nicht belegt. Siehe [Folgetestbericht](test-results/2026-12-24_E-UA2-followup.md).
- Die Codes gelten für das Modell mit USB-ID 046D:C291. Andere Lenkräder sind nicht geprüft.
- Keine Unterstützung für Rampe, Trägheit, Reibung, vom Spiel gesetzte Hüllkurven und Startverzögerungen; keine vollständige DirectInput-FFB-Emulation.
- Tatsächliche Updatefrequenz, Kräfte/Drehmoment und Timing am Gerät sind nicht vermessen.

## Testprotokoll

- [E-UA2-Testbericht vom 24.12.2026 (DE/EN)](test-results/2026-12-24_E-UA2.md): Windows-Regressionstests, Hardwarebeobachtungen, Referenzspiel Live for Speed und vJoy-Log.

## Quellen

- [Aktueller erweiterter Treiber](../Logitech_formula_force_driver/wingman_driver_plus.py) und [Tests](../Logitech_formula_force_driver/test_wingman_driver_plus.py), [Monitor](../Logitech_formula_force_driver/wingman_monitor.py).
- [Originalprojekt von PhilColbert](https://github.com/PhilColbert/Logitech_formula_force_driver).
- E-UA2-Hardwareberichte vom 24.12.2026, [Tests 1–13](test-results/2026-12-24_E-UA2.md) und [Tests 14–20](test-results/2026-12-24_E-UA2-followup.md).
- [Linux iforce-ff.c](https://github.com/torvalds/linux/blob/master/drivers/input/joystick/iforce/iforce-ff.c), [iforce-packets.c](https://github.com/torvalds/linux/blob/master/drivers/input/joystick/iforce/iforce-packets.c) und [iforce.h](https://github.com/torvalds/linux/blob/master/drivers/input/joystick/iforce/iforce.h), Vojtech Pavlik / Johann Deneux und weitere Mitwirkende: Paketformate und Effekte. Linux-Quellcode GPL-2.0-or-later.
- [vJoy (BrunnerInnovation)](https://github.com/BrunnerInnovation/vJoy) und [pyvjoyffb](https://pypi.org/project/pyvjoyffb/) 0.4: vJoy-FFB-Berichte und Schnittstelle.
