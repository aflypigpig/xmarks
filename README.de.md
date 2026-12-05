# xMarks

[简体中文](README.md) | [English](README.en.md) | [日本語](README.ja.md) | [Français](README.fr.md) | **Deutsch** | [العربية](README.ar.md) | [हिन्दी](README.hi.md)

## Überblick

xMarks basiert auf [birdseed](https://github.com/kirozeng/birdseed) und synchronisiert deine Lesezeichen von X (Twitter) schrittweise als lokale Markdown-Notizen in Obsidian. Bilder werden als lokale Anhänge gespeichert. Ein API-Schlüssel für KI-Dienste ist nicht nötig.

## Die wichtigsten Verbesserungen gegenüber birdseed

- **Formatierungen und Bildpositionen bleiben erhalten.** Die Darstellung orientiert sich an Obsidian Web Clipper. xMarks liest `article.content_state` aus den Draft.js-Daten von X-Artikeln direkt aus und verwendet UTF-16-Positionen, damit Formatierungen auch vor und nach Emojis stimmen. Es übernimmt Überschriften (`#`, `##`, `###` usw.), **Fettdruck**, Kursivschrift, durchgestrichenen Text, Inline-Code, nummerierte Listen und Aufzählungen, Zitate und Links. Auch `MARKDOWN`-Prompts und -Codeblöcke sowie `TWEET`-Einbettungen bleiben erhalten, die in `plain_text` fehlen würden. Das Titelbild steht oben, Bilder und Bildunterschriften (`caption`) bleiben an ihrem Platz. In einem Thread bleibt jedes Bild beim zugehörigen Beitrag; Bilder zitierter Beiträge bleiben im Zitatblock.
- **Wählbarer Speicherort für Anhänge.** Bilder und Videovorschaubilder werden in Lesereihenfolge gespeichert: nach den Regeln von Obsidian, im selben Ordner wie die Markdown-Notiz oder in einem eigenen Ordner. xMarks versucht zuerst, das Originalbild abzurufen (`name=orig`, entspricht `:orig`). Schlägt das fehl, wird der ursprüngliche Link verwendet. Standardmäßig folgen Dateinamen dem Muster `{noteFileName}-{YYYYMMDD-HHmm}[ Nummer].{ext}`, mit optionaler laufender Nummer. Notizen binden Anhänge mit `![[filename]]` ein. Videos bleiben als Links mit Vorschaubildern erhalten. MP4-Dateien werden nicht heruntergeladen, damit große Videos nicht in Git-Sicherungen landen.
- **Filter nach Veröffentlichungsdatum, keine Duplikate bei manuell gespeicherten Beiträgen.** Standardmäßig berücksichtigt xMarks Beiträge der letzten 180 Tage nach der Ortszeit deines Systems, ohne Mengenlimit. Bei der laufenden Synchronisierung kann xMarks anhalten, sobald mehrere bereits synchronisierte Lesezeichen aufeinanderfolgen (`--stop-after-seen`). Zur Duplikatprüfung nutzt es den Synchronisierungsverlauf und die Felder `tweet_id`, `source` und `tweet_url` in den vorhandenen Notizen. So werden auch mit Obsidian Web Clipper gespeicherte Beiträge nicht doppelt angelegt.
- **Erneute Versuche bei vorübergehenden Fehlern, Fortsetzen ab dem letzten Stand.** Bei vorübergehenden Netzwerk- oder SSL-Fehlern sowie HTTP 429 und 5xx versucht es `XClient` mit wachsendem Abstand erneut. Nach der Auswahl der Lesezeichen vervollständigt xMarks jede Notiz, schreibt sie vollständig und aktualisiert direkt danach `state.json`. Kann `TweetDetail` für einen Beitrag nicht abgerufen werden, bleibt dessen ursprünglicher Text erhalten und xMarks fährt fort. Ist die Anmeldung nicht mehr gültig, hält es an. Ist der Text eines X-Artikels bereits vollständig, ruft xMarks keine Texte von darin verlinkten externen Seiten ab.
- **macOS-Unterstützung und tägliche automatische Synchronisierung.** Aus Dateinamen entfernt xMarks Zeichen aus zusätzlichen Unicode-Ebenen und nicht zugewiesene Unicode-Codepunkte, die auf APFS `Errno 92` auslösen können. Die Eigenschaft `title` und der Notiztext bleiben unverändert. Neue Markdown-Dateien erhalten die Berechtigungen `0644`. xMarks unterstützt die Anmeldung in einem separaten Chrome-Fenster, die Protokollrotation bei 2 MiB, eine `launchd`-Vorlage und Benachrichtigungen bei Fehlern.
- **Einheitliche Notizeigenschaften ohne KI.** Der YAML-Kopfbereich (Frontmatter) enthält Titel, ursprünglichen Link, Autor, Beitrags-ID, Veröffentlichungs- und Synchronisierungszeit sowie Interaktionszahlen. Jede Notiz erhält die Tags `x`, `Twitter` und `bookmark`. xMarks erstellt keine Zusammenfassungen, Übersetzungen oder Tags mithilfe von KI.

## Schnellstart

Du brauchst Python 3.9 oder neuer und Google Chrome oder Chromium. Die folgenden Befehle funktionieren unter macOS und Linux:

```sh
git clone https://github.com/aflypigpig/xmarks.git
cd xmarks
python3 -m venv .venv
.venv/bin/python -m pip install '.[login]'
test -f data/config.json || cp config.example.json data/config.json
```

Trage in `data/config.json` unter `vault_dir` den Stammordner deines Obsidian-Vaults ein. Ohne Angabe wird `~/Documents/Obsidian Vault` verwendet. Der Standardwert für `output_dir` ist `Clippings`. Relative Pfade beziehen sich auf den Vault-Stammordner; absolute Pfade sind ebenfalls möglich. Bleibt `proxy` leer, nutzt xMarks Umgebungsvariablen wie `HTTP_PROXY` und `HTTPS_PROXY`. Sind sie nicht gesetzt, stellt xMarks eine direkte Verbindung her.

Bleibt `attachment_dir` leer (Standard), verwendet xMarks zuerst die Einstellungen des Plugins Custom Attachment Location in `.obsidian/plugins/obsidian-custom-attachment-location/data.json`. Gibt das Plugin keinen Ordner vor oder folgt es den Obsidian-Einstellungen, gilt `attachmentFolderPath` in `.obsidian/app.json`. Ohne Anhangsregel, auch außerhalb eines Obsidian-Vaults, landen Anhänge im selben Ordner wie ihre Markdown-Notizen.

Mit `attachment_dir` oder für einen einzelnen Lauf mit `--attachment-dir` kannst du einen Ordner wählen: `.` speichert neben der Notiz, `./assets` im Unterordner `assets` des Notizordners und `Attachments/{YYYY-MM}` im Vault, gruppiert nach Synchronisierungsmonat. Auch absolute Pfade und Platzhalter wie `{YYYY}`, `{MM}`, `{DD}`, `{YYYY-MM}`, `{note}`, `{{date:YYYY-MM}}` und `{{noteFileName}}` sind möglich.

```sh
./scripts/login.sh
```

Melde dich im separat geöffneten Chrome-Fenster bei X an. Sobald die Lesezeichen angezeigt werden, kehre zum Terminal zurück und drücke die Eingabetaste. Die Anmeldedaten werden lokal in `data/storage_state.json` gespeichert. Gib diese Datei nicht weiter. Wird Chrome nicht gefunden, kannst du in `CHROME_BIN` den absoluten Pfad zum Browserprogramm angeben.

## Manuelle Synchronisierung

```sh
.venv/bin/xmarks
.venv/bin/xmarks --full-scan --since-days 30
```

Wenn du die Ausgabe in einem Protokoll speichern möchtest, verwende stattdessen dieses Skript:

```sh
./scripts/run-sync.sh
```

Das Skript schreibt das Ergebnis nach `logs/sync.log`. Ist das Protokoll vor dem Start bereits größer als 2 MiB, verschiebt es die alte Datei nach `logs/sync.log.1`. Wenn du `xmarks` direkt startest, erscheint das Ergebnis im Terminal. `fetched` zählt die bis zum Stopp geprüften Lesezeichen, `skipped_seen` nur Duplikate innerhalb des gewählten Zeitraums und `wrote` die neu geschriebenen Notizen.

| Option | Beschreibung |
| --- | --- |
| `--since-days N` | Filtert nach Veröffentlichungsdatum in der Ortszeit deines Systems. Standard sind die letzten 180 Tage einschließlich des Startdatums. `0` deaktiviert den Datumsfilter. |
| `--limit N` | Prüft höchstens N Lesezeichen. Der Standardwert `0` bedeutet kein Mengenlimit. |
| `--max-pages N` | Prüft höchstens N Seiten. Standard sind 100 Seiten. |
| `--stop-after-seen N` | Stoppt nach N bereits synchronisierten Lesezeichen in Folge. Standard ist 5. `0` deaktiviert die Regel. |
| `--stop-after-old N` | Stoppt nach N aufeinanderfolgenden Lesezeichen, deren Beiträge vor dem gewählten Zeitraum erschienen sind. Standard ist `0` (deaktiviert). X sortiert nach dem Zeitpunkt des Speicherns, nicht der Veröffentlichung. Deshalb können dabei aktuelle Beiträge übergangen werden. |
| `--full-scan` | Deaktiviert beide Regeln für vorzeitiges Anhalten. Der Datumsfilter, die Duplikatprüfung sowie die Lesezeichen- und Seitenlimits gelten weiterhin. Hilfreich beim ersten vollständigen Abgleich oder bei fehlenden Lesezeichen. |
| `--fetch-articles` / `--no-fetch-articles` | Schaltet das Auslesen von Texten externer Seiten ein oder aus. Standardmäßig aktiv; X-Artikel sind davon nicht betroffen. |
| `--download-media` / `--no-download-media` | Schaltet den Download von Bildern und Videovorschaubildern ein oder aus. Standardmäßig aktiv. |
| `--vault-dir PATH` / `--output-dir PATH` | Wählt für diesen Lauf einen anderen Obsidian-Vault oder Notizordner. |
| `--attachment-dir PATH` | Wählt den Anhangsordner für diesen Lauf. `.` speichert neben der Notiz; eine leere Zeichenfolge folgt den Obsidian-Regeln oder speichert ohne Regel neben der Notiz. |
| `--generate-moc` | Erstellt im Notizordner die nach Monaten gegliederte Datei `X Bookmarks Index.md`. Standardmäßig deaktiviert. |
| `--no-notify` | Deaktiviert Fehlerbenachrichtigungen unter macOS. |
| `--verbose` / `-v` | Zeigt Diagnoseinformationen an. |
| `--cookie COOKIE` | Übergibt den Anmelde-Cookie manuell. Die Anmeldung im separaten Browserfenster ist vorzuziehen, damit Anmeldedaten nicht im Befehlsverlauf landen. |
| `--no-delay` | Deaktiviert Wartezeiten zwischen Anfragen und vor erneuten Versuchen. Nur für Tests. |
| `--help` / `-h` | Zeigt die vollständige Hilfe an. |

## Geplante Synchronisierung unter macOS (launchd)

Melde dich an und prüfe, ob die manuelle Synchronisierung funktioniert. Kopiere anschließend die [Zeitplanvorlage](launchd/com.xmarks.sync.plist.example) in den Ordner `LaunchAgents` deines Benutzerkontos:

```sh
mkdir -p logs "$HOME/Library/LaunchAgents"
cp launchd/com.xmarks.sync.plist.example "$HOME/Library/LaunchAgents/com.xmarks.sync.plist"
```

Ersetze in der kopierten Datei `/path/to/xMarks` im Skriptpfad und in beiden Protokollpfaden durch den absoluten Projektpfad, den `pwd` ausgibt. Die Vorlage verwendet täglich `09:00` zur Ortszeit des Macs als Beispiel. Ändere `Hour` und `Minute` in `StartCalendarInterval`, um eine beliebige andere tägliche Uhrzeit festzulegen. Speichere die Datei, prüfe sie und aktiviere die Aufgabe:

```sh
plutil -lint "$HOME/Library/LaunchAgents/com.xmarks.sync.plist" &&
  launchctl bootstrap "gui/$(id -u)" "$HOME/Library/LaunchAgents/com.xmarks.sync.plist"
```

Geplante Aufgaben übernehmen die Proxy-Einstellungen des Terminals in der Regel nicht. Wenn du einen Proxy benötigst, trage ihn unter `proxy` in `data/config.json` ein. Das Synchronisierungsprotokoll findest du in `logs/sync.log`. Falls das Skript nicht startet, prüfe `logs/launchd.err.log`.

Beim Entfernen der geplanten Aufgabe bleiben Notizen und Anhänge erhalten:

```sh
launchctl bootout "gui/$(id -u)" "$HOME/Library/LaunchAgents/com.xmarks.sync.plist"
rm "$HOME/Library/LaunchAgents/com.xmarks.sync.plist"
```

## Häufige Fragen und Hinweise

- **Verändert xMarks meine Lesezeichen auf X?** Nein. Es liest nur die Lesezeichen des angemeldeten Kontos und die zugehörigen Inhalte. Es veröffentlicht keine Beiträge, entfernt keine Lesezeichen und ändert nichts an deinem X-Konto. Standardmäßig versucht es, den Text einiger extern verlinkter Seiten auszulesen. Mit `--no-fetch-articles` lässt sich das abschalten.
- **Was bedeutet der Rückgabecode `2`?** Der Anmelde-Cookie fehlt, ist abgelaufen oder wurde abgelehnt. Führe `./scripts/login.sh` erneut aus. Der Code `1` steht für einen anderen Synchronisierungsfehler; prüfe das Protokoll.
- **Warum fehlen manche Lesezeichen?** Prüfe, ob das Veröffentlichungsdatum im gewählten Zeitraum liegt und ob der Beitrag bereits synchronisiert oder manuell gespeichert wurde. Falls die Synchronisierung vermutlich zu früh angehalten hat, verwende `--full-scan`. Vorhandene Notizen werden nicht überschrieben. Bei der Duplikatprüfung werden nur `.md`-Dateien direkt im Zielordner berücksichtigt.
- **Lädt xMarks Videos herunter?** Nein. Die Notizen enthalten Videolinks; verfügbare Vorschaubilder werden gespeichert. `--no-download-media` schaltet lokale Mediendownloads ab.
- **Warum sind manche Artikel oder Threads unvollständig?** Die Web-API von X kann sich ändern. xMarks verbindet nur Beiträge, die von der API geliefert und von derselben Person durch Antworten auf eigene Beiträge verknüpft wurden. Nicht gelieferte Beiträge lassen sich nicht ergänzen.
- **Welche Dateien sollte ich nicht veröffentlichen?** `data/storage_state.json`, `data/chrome-profile/`, `data/state.json`, `data/config.json` und `logs/` enthalten lokale Daten. Entferne Cookies, Proxy-Zugangsdaten und persönliche Pfade, bevor du Fehlerberichte teilst.

---

## Lizenz

[MIT](./LICENSE)

- Ursprüngliches Projekt (`birdseed`): Copyright (c) 2026 Kiro Zeng
- Änderungen und Erweiterungen (`xMarks`): Copyright (c) 2026 aflypigpig

## Danksagung

xMarks basiert auf [birdseed](https://github.com/kirozeng/birdseed) von **Kiro Zeng** (MIT-Lizenz). Bei der Nutzung der GraphQL-API orientiert sich birdseed an [x2o](https://github.com/kiki123124/x2o).
