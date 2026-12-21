# 🛰️ VereinsRadar-Proxmox

**Vereinsregister-Recherche für ganz Deutschland als One-Click-LXC für Proxmox VE.**

VereinsRadar durchsucht das gemeinsame Registerportal der Länder ([handelsregister.de](https://www.handelsregister.de/)) in der Registerart **VR** – bundesweit nach Vereinsnamen, Schlagwörtern, **Ort** oder **Registergericht** (auch ohne Suchbegriff). Treffer zeigen Registergericht, Registernummer, Sitz, Status, Dokumentarten und Historie und werden lokal in SQLite gespeichert. Auf Knopfdruck lädt VereinsRadar zusätzlich die **Registerdetails** aus dem Strukturierten Registerinhalt (SI-XML): Vertretungsregelung, vertretungsberechtigte Personen, Satzungstermine und Eintragungstexte. Beobachtete Vereine werden automatisch auf Änderungen geprüft; Diagramme (ECharts) werten Bundesländer, Gerichte, Status und Suchverhalten aus. Dazu kommt ein **Gerichtsfinder**: PLZ eingeben → zuständiges Amtsgericht mit Kontakt und Leistungstexten (für Baden-Württemberg über den Zuständigkeitsfinder service-bw.de, PLZ→AGS über die OpenPLZ-API).

| | |
|---|---|
| **Container** | Debian 13 (Fallback 12), unprivileged, 2 vCPU · 2048 MB RAM · 8 GB Disk (Default) |
| **Dienst** | FastAPI + uvicorn als systemd-Service `vereinsradar`, Web-UI/API auf Port **8793** |
| **Frontend** | React 18 + Vite + ECharts, wird beim Install im Container gebaut und von FastAPI ausgeliefert |
| **Daten** | SQLite unter `/var/lib/vereinsradar/vereinsradar.db` (bleibt bei `--update` erhalten) |
| **Datenquelle** | Registerportal handelsregister.de (Registerart VR, JSF/PrimeFaces-Parser); Gerichtsfinder: service-bw.de ZuFi-API + OpenPLZ-API (nur Baden-Württemberg) |
| **Kontingent** | Eingebaute Drosselung + Cache: 20 Live-Suchen/h (≈ 60 HTTP-Anfragen, Portal-Limit: max. 60 Abrufe/h); Registerdetails kosten 2 Einheiten (Suche + Dokument-Download, 7 Tage Cache); max. 100 Treffer pro Suche (Portal-Limit) |
| **Modi** | Install / `--update` / `--status` / `--uninstall` / `--debug` / `--non-interactive` |

**Kein Vollbestand:** VereinsRadar lädt nicht „alle Vereine“ herunter (das verbietet die Nutzungsordnung des Portals und wäre mit dem 100-Treffer-Limit auch nicht praktikabel). Die lokale Datenbank wächst mit den Suchen und Beobachtungen.

---

## Inhaltsverzeichnis

- [Schnellstart](#schnellstart)
- [Funktionen](#funktionen)
- [Datenquelle & Nutzungsordnung](#datenquelle--nutzungsordnung)
- [Gerichtsfinder](#gerichtsfinder)
- [Ressourcen](#ressourcen)
- [Optionen](#optionen)
- [Wie der Installer arbeitet](#wie-der-installer-arbeitet)
- [Erste Schritte nach der Installation](#erste-schritte-nach-der-installation)
- [Update, Status, Deinstallieren](#update-status-deinstallieren)
- [Sicherheit & Backup](#sicherheit--backup)
- [Bekannte Stolpersteine & Grenzen](#bekannte-stolpersteine--grenzen)
- [Tests & Verifikation](#tests--verifikation)
- [Entwicklung & lokaler Start](#entwicklung--lokaler-start)
- [Lizenz](#lizenz)

---

## Schnellstart

Auf dem Proxmox-VE-Host als root (Proxmox 8/9, x86_64 oder arm64):

```bash
bash -c "$(wget -qLO - https://raw.githubusercontent.com/HatchetMan111/VereinsRadarServer/main/install/vereinsradar.sh)"
```

Das Script prüft die Umgebung, wählt automatisch Storage (Thin-Pool bevorzugt) und ein zur Host-Architektur passendes Debian-Template, legt den LXC-Container an, installiert Python-Umgebung + Frontend-Build, richtet den systemd-Service ein und verifiziert Health-Check und Erreichbarkeit vom Host.

Ohne Rückfragen (Automation):

```bash
bash -c "$(wget -qLO - https://raw.githubusercontent.com/HatchetMan111/VereinsRadarServer/main/install/vereinsradar.sh)" -- --non-interactive
```

Mit eigener ID, statischer IP und anderem Port (Optionen hinter dem schließenden Anführungszeichen):

```bash
bash -c "$(wget -qLO - https://raw.githubusercontent.com/HatchetMan111/VereinsRadarServer/main/install/vereinsradar.sh)" \
  -- --id 210 --ip 192.168.1.50/24 --gateway 192.168.1.1 --port 8793
```

Am Ende zeigt der Installer **URL**, Root-Passwort und die nächsten Schritte. Beim ersten Browser-Aufruf wird das Admin-Passwort für die Weboberfläche festgelegt.

---

## Funktionen

- **Vereinssuche im Registerportal (bundesweit, Registerart VR)**: Schlagwortsuche (alle Wörter / mindestens eins / exakter Vereinsname), ähnlich lautende Schlagwörter (Kölner Phonetik), auch gelöschte Einträge, Filter nach Bundesland, Registergericht, Registernummer, **Ort** – und Suche **ohne Suchbegriff** nur über Ort und/oder Gericht.
- **Treffer & Vereinsprofil**: Registergericht, VR-Nummer, Sitz, Bundesland, Status, Dokumentarten (AD, CD, HD …), Historie (frühere Namen/Sitze), Notizen, Tags, Snapshots.
- **Registerdetails (SI-XML)**: Im Vereinsprofil lädt „Registerdetails laden“ den aktuellen Registerinhalt als XJustiz-XML direkt vom Portal und zeigt: Vertretungsregelung, vertretungsberechtigte Personen (Name, Geburtsdatum, Wohnort), erste Satzung / letzte Satzungsänderung, letzte Eintragung, Anzahl und alle Eintragungstexte (Satzung, Vertretung, sonstige Rechtsverhältnisse) sowie einen Hinweis auf Auflösung/Liquidation. Der Abruf kostet 2 Quota-Einheiten und wird 7 Tage gecacht (Aktualisieren erzwingt einen neuen Abruf).
- **100-Treffer-Hinweis**: Das Registerportal liefert maximal 100 Treffer pro Suche (keine Pagination). VereinsRadar kennzeichnet gekappte Ergebnisse deutlich und schlägt vor, die Suche über Ort, Bundesland, Gericht oder Suchbegriff einzugrenzen.
- **Beobachtungsliste**: Vereine dauerhaft beobachten; automatischer Abgleich im Hintergrund (Standard: alle 24 h, quota-schonend, max. 2 pro Durchlauf); Änderungserkennung für Name, Sitz, Bundesland, Gericht, Nummer, Status, Dokumente und Historie mit Änderungsprotokoll.
- **Gerichtsfinder**: PLZ → Gemeinde/AGS (OpenPLZ) → zuständiges Amtsgericht mit Anschrift, Telefon, E-Mail, Fax, EGVP und den Leistungstexten „Vereinsregister – Einsicht nehmen“ (service-bw.de, nur Baden-Württemberg). Dazu weitere Vereins-Leistungen aus dem ZuFi. Für andere Bundesländer: Hinweis + Link ins Registerportal.
- **Dashboard & Auswertung**: ECharts-Diagramme zu Aktivität über Zeit, Bundesländern, Registergerichten, Status, Sitzen und Top-Suchbegriffen – inkl. Zeitraum-Filter (7/30/90 Tage) und CSV/JSON-Export.
- **Cache & Kontingent**: Wiederholte Suchen kommen aus dem Cache (Standard 24 h) und verbrauchen kein Portal-Kontingent. Live-Suchen werden über einen persistenten Token-Bucket begrenzt; erschöpfte Kontingente werden klar angezeigt.
- **Sicherheit**: Single-Admin-Login (PBKDF2-Hash, HttpOnly-Session-Cookie), geschützte API.
- **Modernes UI**: Dark/Light-Design, Sidebar am Desktop, Bottom-Navigation auf dem Smartphone, mobiletauglich bis 320 px, Demo-Daten zum Ausprobieren (30 fiktive Vereine aus allen Bundesländern).

---

## Datenquelle & Nutzungsordnung

VereinsRadar nutzt **keine offizielle API** – das Registerportal ist eine JSF/PrimeFaces-Webanwendung. Eine Live-Suche besteht aus drei HTTP-Schritten (Startseite → erweiterte Suche → Suchergebnis), die der Parser in [`app/backend/vereinsradar/portal.py`](app/backend/vereinsradar/portal.py) ausführt.

Wichtig:

- Die **Nutzungsordnung des Registerportals** erlaubt **maximal 60 Abrufe pro Stunde** und untersagt **systematische Abrufe/Massenabfragen** sowie den Bezug von Registerdaten außerhalb des Einzelabrufs. VereinsRadar setzt deshalb:
  - **Standard-Kontingent 20 Live-Suchen/Stunde** (jede Live-Suche ≈ 3 HTTP-Anfragen → ca. 60 Abrufe/h). In den Einstellungen sind 1–60 Live-Suchen/h konfigurierbar; eine Live-Suche erzeugt immer 3 Anfragen, also nicht dauerhaft auf 60 stellen. Ein Registerdetail-Abruf (Suche + SI-Download ≈ 4 HTTP-Anfragen) wird mit **2 Einheiten** gewertet.
  - **24 h Cache** für identische Suchparameter (einstellbar 1–168 h), **7 Tage Cache** für Registerdetails. Cache-Treffer verbrauchen kein Kontingent.
  - **Watchlist-Prüfung** gestaffelt im Hintergrund (Standard alle 24 h, max. 2 Vereine pro Durchlauf, stoppt bei erschöpftem Kontingent).
  - **Kein Vollcrawl / keine Massenabfrage**: Es gibt bewusst keine Funktion „alle Vereine herunterladen“.
- **Portal-Limits, die VereinsRadar abbildet**:
  - **Max. 100 Treffer pro Suche** – das Portal paginiert nicht weiter („Die maximale Trefferanzahl von 100 wurde überschritten…“). Gekappte Antworten werden mit `truncated=true` gespeichert und in der UI gewarnt.
  - **Ort-Filter** wirkt unscharf (Treffer aus anderen Bundesländern können vorkommen) – deshalb empfiehlt die UI, zusätzlich das Bundesland zu wählen.
  - **PLZ-Filter** liefert in Kombination mit VR ohne Suchbegriff einen internen Serverfehler (HTTP 500) und wird deshalb nicht angeboten – bitte den Ort verwenden.
  - **Registernummer-Suche** ist nur zusammen mit weiteren Kriterien zuverlässig; die Watchlist-Prüfung sucht daher standardmäßig über den Vereinsnamen (+ Bundesland, inkl. gelöschter Einträge) und ordnet Treffer über Gericht + VR-Nummer zu.
- **Haftungshinweis**: Daten können veraltet oder unvollständig sein; maßgeblich ist der amtliche Registereintrag. VereinsRadar ist keine Rechts- oder Steuerberatung. Vorstandsdaten sind personenbezogen – Daten nur für den eigenen Recherchezweck verwenden und nicht öffentlich weiterverbreiten.
- **Was das Register öffentlich macht**: Nach § 64 BGB sind Name, Sitz, Tag der Errichtung der Satzung, Mitglieder des Vorstands und ihre Vertretungsmacht zwingend einzutragen; § 79 BGB gewährt jedermann Einsicht in das Register und die eingereichten Dokumente. Das Portal liefert dazu den **Strukturierten Registerinhalt (SI-XML, XJustiz 3.6.2)** mit Vertretungsregelung, vertretungsberechtigten Personen (Name, Geburtsdatum, Wohnort), Satzungsdaten, letzter Eintragung und allen Eintragungstexten; AD/CD/HD sind PDF-Adrucke desselben Inhalts. **Nicht** im Register: Mitgliederzahlen, Beiträge, Finanzen, Satzungsvolltext, Kontaktdaten oder Webseite. Die Eintragungstexte nennt das Portal in der Transparenz-Pflicht selbst (nur Anzeige im Profil, keine Weitergabe).
- **Dokumente**: AD, CD, HD, DK, UT, VÖ werden nur als Liste erfasst; heruntergeladen wird ausschließlich das SI-XML auf ausdrücklichen Klick (kein PDF-Abruf, kein Massenabruf).

---

## Gerichtsfinder

Der Gerichtsfinder nutzt zwei offene Quellen:

1. **OpenPLZ-API** (`https://openplzapi.org/de/Localities?postalCode=…`): löst die PLZ in Ort, Gemeinde (Amtlicher Gemeindeschlüssel, AGS), Landkreis und Bundesland auf.
2. **Zuständigkeitsfinder Baden-Württemberg** (`https://www.service-bw.de/rest/api/leistungen/78?plz=…&ags=…`): Leistung 78 „Vereinsregister – Einsicht nehmen“ liefert die zuständige Stelle samt Anschrift, Telefon, E-Mail, Fax, EGVP und Leistungstexten. Zusätzlich werden weitere Vereins-Leistungen über `/rest/api/suche?query=Vereinsregister` geladen.

Die ZuFi-API deckt **nur Baden-Württemberg** ab (dort sind die Vereinsregister bei den Amtsgerichten Freiburg, Mannheim, Stuttgart und Ulm konzentriert). Für alle anderen Bundesländer zeigt VereinsRadar einen Hinweis, die Orts-Suche und den Link ins Registerportal. Ergebnisse werden 24 h in SQLite gecacht (`zufi_cache`).

---

## Ressourcen

| Lastprofil | vCPU | RAM | Disk | Bemerkung |
|---|---|---|---|---|
| **Default** | **2** | **2048 MB** | **8 GB** | Debian + Python-venv + Vite-Build (~1 GB) + SQLite-Daten |
| leicht (wenige Suchen) | 1 | 1536 MB | 6 GB | Build braucht kurzzeitig RAM |
| viele Daten/Exporte | 2 | 2048 MB | 16 GB | DB wächst nur langsam (Textdaten) |

- Swap-Default: 1024 MB (Puffer für `npm run build`).
- Die SQLite-Datenbank liegt in `/var/lib/vereinsradar/` und überlebt `--update`. Vor `--uninstall` oder Neuaufsetzen ggf. exportieren (CSV/JSON in der UI) oder den Container per Proxmox-Backup sichern.

---

## Optionen

Optionen werden direkt hinter dem schließenden Anführungszeichen des Einzeilers angehängt (`... " --id 210`).

| Option | Default | Bedeutung |
|---|---|---|
| `--id ID` | nächste freie ab 200 | Container-ID (prüft `pct` **und** `qm`) |
| `--hostname NAME` | `vereinsradar` | Container-Hostname |
| `--storage NAME` | automatisch | Storage fürs rootfs (Thin-Pool zuerst) |
| `--rootfs GB` | `8` | Disk-Größe in GB (mind. 4) |
| `--cores N` | `2` | vCPUs |
| `--memory MB` | `2048` | RAM in MB |
| `--swap MB` | `1024` | Swap in MB |
| `--bridge BR` | `vmbr0` | Netzwerk-Bridge |
| `--ip CIDR` | `dhcp` | statische IP, z. B. `192.168.1.50/24` |
| `--gateway GW` | – | Gateway (Pflicht bei statischer IP) |
| `--password PW` | automatisch generiert | Root-Passwort des CTs |
| `--sshkey PFAD\|URL` | – | Public-Key für SSH-Login als root |
| `--port PORT` | `8793` | Web-UI/API-Port (≥ 1024) |
| `--tz ZONE` | `Europe/Berlin` | Zeitzone im Container |
| `--privileged` | aus | Privileged Container (nicht empfohlen) |
| `--unprivileged` | an | Unprivileged Container (Default) |
| `--force` | aus | vorhandenen Container mit gleichem Hostname löschen und neu anlegen |
| `--yes` / `-y` | aus | Rückfragen überspringen |
| `--non-interactive` | aus | wie `--yes` (Automation ohne TTY) |
| `--update` | – | Code + Frontend im bestehenden Container aktualisieren (Daten, Port, Einstellungen bleiben) |
| `--uninstall` | – | Container stoppen und löschen (alle Daten weg!) |
| `--status` | – | Service, Version, URL und Health-Check anzeigen |
| `--debug` | – | vollständiges `bash -x`-Trace |

Zusätzlich werden Umgebungsvariablen als Defaults akzeptiert: `CTID`, `CT_HOSTNAME`, `CT_STORAGE`/`STORAGE`, `CT_ROOTFS`/`DISK`, `CT_CORES`/`CPU`, `CT_MEMORY`/`RAM`, `CT_SWAP`/`SWAP`, `CT_BRIDGE`/`BRIDGE`, `CT_IP`/`STATIC_IP`, `CT_GATEWAY`/`GATEWAY`, `CT_PASSWORD`, `CT_SSHKEY`/`SSHKEY`, `APP_PORT`/`PORT`, `TZ_NAME`, `SOURCE_TARBALL_URL` (für Tests/Forks).

---

## Wie der Installer arbeitet

1. **Vorprüfung**: root + `pct`, Argument-Validierung, bestehende Container mit gleichem Hostnamen (bietet Update an bzw. `--force`), Storage-Wahl (Thin-Pools `lvmthin`/`zfspool`/`btrfs` zuerst, sonst `dir`/`lvm` mit Warnung), arch-bewusstes Debian-13/12-Template (`amd64`/`arm64`, kein Fallback auf fremde Architektur).
2. **Container**: `pct create` unprivileged, `nesting=1,keyctl=1`, `onboot=1`, `--start 1`; wartet auf IPv4; prüft DNS dreifach und richtet bei Bedarf Fallback-Nameserver + DHCP-Hook ein.
3. **Im Container** (idempotent):
   - Pakete: `python3`, `python3-venv`, `python3-pip`, `curl`, `ca-certificates`, `gnupg`, `nodejs`, `npm`, `tzdata` (apt mit Sandbox-Fallback); Node.js 22 von NodeSource, falls Debian-Node < 18.
   - Quellcode-Tarball von GitHub (`codeload.github.com/HatchetMan111/VereinsRadarServer`), Kopie nach `/opt/vereinsradar/backend` und `/opt/vereinsradar/frontend`.
   - Python-venv `/opt/vereinsradar/.venv` + `pip install -r requirements.txt`.
   - Frontend: `npm ci` (Fallback `npm install`) + `npm run build` → `/opt/vereinsradar/frontend/dist`; `node_modules` wird danach entfernt.
   - Systemuser `vereinsradar`, Datenverzeichnis `/var/lib/vereinsradar`, Laufzeit-Env `/opt/vereinsradar/.env.runtime` (`VR_PORT`, `VR_DATA_DIR`, `VR_DB_PATH`, `VR_FRONTEND_DIST`, …).
   - systemd-Unit `vereinsradar.service` (siehe [`deploy/vereinsradar.service`](deploy/vereinsradar.service)) mit Sandboxing (`ProtectSystem=strict`, `ReadWritePaths=/var/lib/vereinsradar`, `NoNewPrivileges`, `PrivateTmp` …).
   - `daemon-reload`, `enable`, `restart`, Healthcheck `http://127.0.0.1:<PORT>/health`.
4. **Verifikation**: `systemctl is-active`, Frontend-Datei vorhanden, Health-Check im Container (HTTP 200) und vom Proxmox-Host über `http://<CT-IP>:<PORT>/health`.
5. **Summary**: URL, Version, Datenpfad, Root-Passwort (einmalig), nächste Schritte, Update-/Deinstall-Befehle.

Bei `--update` wird der Port aus `/opt/vereinsradar/.env.runtime` gelesen (sofern nicht per `--port` überschrieben), der Quellcode + Frontend neu gebaut und der Dienst neu gestartet. Die SQLite-Datenbank unter `/var/lib/vereinsradar/` bleibt unberührt.

---

## Erste Schritte nach der Installation

1. **URL öffnen**: `http://<CT-IP>:8793` → Admin-Passwort festlegen (min. 8 Zeichen).
2. **Vereinssuche**: Vereinsname oder Schlagwort eingeben, z. B. „Schützenverein“ – oder nur Ort (z. B. „Tauberbischofsheim“) und Bundesland wählen. Erweiterte Filter (Gericht, Registernummer, Modus, gelöschte) über „Erweiterte Filter“.
3. **Details & Beobachten**: In der Trefferliste „Details“ öffnen (Notizen/Tags, Historie, Dokumente, Änderungen) und „Beobachten“ aktivieren. Unter „Registerdetails“ lädt ein Klick Vertretungsregelung, Vorstand, Satzungstermine und Eintragungstexte aus dem SI-XML (2 Quota-Einheiten, 7 Tage gecacht).
4. **Gerichtsfinder**: PLZ eingeben (z. B. `97941`) → zuständiges Amtsgericht mit Kontakt; Button „Vereine in … suchen“ springt direkt zur Ortssuche.
5. **Watchlist**: Beobachtete Vereine werden automatisch geprüft; „Jetzt prüfen“ erzwingt eine Live-Abfrage (verbraucht 1 Kontingent-Einheit). Änderungen erscheinen im Änderungsprotokoll.
6. **Auswertung**: Diagramme zu 7/30/90 Tagen, Export als CSV/JSON.
7. **Demo-Daten** (optional): In den Einstellungen oder auf dem leeren Dashboard 30 fiktive Vereine + 30 Tage Aktivität laden – ohne Portal-Abruf, klar als „Demo“ markiert und jederzeit entfernbar.

---

## Update, Status, Deinstallieren

```bash
# Update (Code + Frontend; Daten & Einstellungen bleiben)
bash -c "$(wget -qLO - https://raw.githubusercontent.com/HatchetMan111/VereinsRadarServer/main/install/vereinsradar.sh)" -- --update

# Status
bash -c "$(wget -qLO - https://raw.githubusercontent.com/HatchetMan111/VereinsRadarServer/main/install/vereinsradar.sh)" -- --status

# Deinstallieren (Container + Daten werden gelöscht)
bash -c "$(wget -qLO - https://raw.githubusercontent.com/HatchetMan111/VereinsRadarServer/main/install/vereinsradar.sh)" -- --uninstall
```

Manuell im Container:

```bash
pct exec <CTID> -- systemctl status vereinsradar
pct exec <CTID> -- journalctl -u vereinsradar -f
pct enter <CTID>
```

---

## Sicherheit & Backup

- **Unprivileged LXC** ist Default; `--privileged` nur bei konkreter Notwendigkeit.
- Dienst läuft als eigener Systemuser `vereinsradar` mit gehärteter systemd-Unit.
- Web-UI ist für das **LAN/VPN** gedacht (HTTP, Port 8793). Für Zugriff von außen Reverse-Proxy mit TLS davor schalten und `VR_COOKIE_SECURE=1` in `/opt/vereinsradar/.env.runtime` setzen (danach `systemctl restart vereinsradar`).
- Admin-Passwort wird mit PBKDF2-SHA256 (390k Iterationen, Salt) gespeichert; Sessions sind serverseitig widerrufbar (7 Tage).
- Backup: Container per Proxmox-Backup sichern oder in der UI Daten als CSV/JSON exportieren. Die DB liegt unter `/var/lib/vereinsradar/vereinsradar.db` (plus WAL-Dateien).

---

## Bekannte Stolpersteine & Grenzen

- **Portal-Änderungen**: Das Registerportal ist HTML/JSF ohne API. Ändert sich die Seite, erkennt der Parser das und meldet „Portal-Format geändert“ statt stiller Falschdaten. Die Fixture-Tests unter `app/backend/tests/` müssen dann mit neuem HTML aktualisiert werden.
- **Kein Massen-Scraping / kein Vollbestand**: Bitte das Kontingent nicht dauerhaft auf 60 stellen (jede Live-Suche = 3 HTTP-Anfragen). Die Nutzungsordnung des Portals begrenzt Abrufe auf 60/Stunde und untersagt systematische Abfragen. „Alle Vereine“ gibt es bewusst nicht als Download – die DB wächst mit Suchen und Beobachtungen (in BW gibt es allein ~87.000 Vereine).
- **100-Treffer-Limit**: Das Portal liefert pro Suche höchstens 100 Ergebnisse und keine weitere Seite. Für Orte mit >100 Vereinen (z. B. Tauberbischofsheim) muss die Suche über einen Suchbegriff eingegrenzt werden.
- **Ort-Filter unscharf**: Ohne Bundesland können Treffer aus anderen Ländern auftauchen – deshalb Bundesland mitwählen. PLZ-Filter funktioniert in VR nicht (HTTP 500) und ist ausgeblendet.
- **Watchlist-Prüfung**: Für die Änderungserkennung wird der Verein per Namenssuche (+ Bundesland, inkl. gelöschter) live abgefragt und über Gericht + VR-Nummer zugeordnet. Ändert sich der Name, kann der Verein als „nicht gefunden“ gemeldet werden; die Zuordnung bleibt über die gespeicherte Identität erhalten.
- **Gerichtsfinder nur Baden-Württemberg**: Der ZuFi des Landes BW deckt nur BW ab. Andere Bundesländer haben eigene Zuständigkeitsfinder – dort verweist VereinsRadar auf das Registerportal.
- **Dokumente/PDF**: AD/CD/HD werden nicht als PDF heruntergeladen – nur das SI-XML (Registerdetails) auf Knopfdruck. Klappt der SI-Abruf bei einem Eintrag nicht (z. B. weil das Portal den Verein in der Trefferliste nicht exakt findet), bleibt das Profil nutzbar; die Meldung erscheint im Drawer. Für den vollständigen PDF-Abdruck den Link „Im Registerportal öffnen“ nutzen.
- **LXC**: Debian-Template erforderlich (systemd), `nesting=1,keyctl=1` werden gesetzt; kein Docker, keine GPU nötig. Node.js wird nur für den Build im Installer benötigt, nicht zur Laufzeit.
- **Single-Admin**: Ein Admin-Passwort, keine Mehrbenutzerverwaltung.

---

## Tests & Verifikation

| Prüfung | Ergebnis |
|---|---|
| `python3 -m pytest` (Backend) | **41 passed** – Parser (echte VR-HTML-Fixture inkl. 100er-Kappung & „früher Amtsgericht …“), Formular-Mapping, SI-XML-Parser (echte Aero-Club-XJustiz-Fixture), Registerdetails (Cache, Quota-Gewichtung, Fehlerpfade), ZuFi/OpenPLZ, Rate-Limit/Cache, Watchlist-Diff, Stats, Export, Auth, API (TestClient) |
| `bash harness/run.sh` (Mock-Harness) | **221 passed** – CLI/Validierung, Happy Path, Storage/Template-Wahl (arch-bewusst), Idempotenz, `--force`, `--update` (Port-Erhalt), `--status`, `--uninstall`, DNS-Fallback, Fehlerkette, explizite Optionen, belegte IDs |
| `bash -n` / `shellcheck -S warning install/vereinsradar.sh` | grün |
| Live-Portal-Smoke-Test | `VR + Ort Tauberbischofsheim + BW` → 100 Treffer (gekappt), `Schlagwort „Aero Club“` → 100 Treffer, Parsing ok |
| **Live-Lauf über den README-One-Liner** | **CT 203 auf ProxSmartHome, `http://10.120.1.26:8793`** – frischer Lauf mit dem exakten GitHub-One-Liner (`raw.githubusercontent.com` + `codeload`-Tarball, ohne Optionen; Default-ID 203, Hostname `vereinsradar`), `--status` und `--update` über denselben One-Liner, Reboot-Test (`onboot=1`, HEALTHY nach 2 Versuchen, Daten erhalten), Live-Suche (100 Treffer, gekappt), Gerichtsfinder PLZ 97941 → Amtsgericht Mannheim (Telefon 0621/292-0), Demo-Daten, Playwright 390 px ohne Console-Fehler. **Update auf v1.1.0** per One-Liner `-- --update` (Daten erhalten, `/health` meldet 1.1.0, neue Details-Route antwortet 401 statt 404) |
| Registerdetails live | SI-Abruf für „Aero Club Tauberbischofsheim e. V.“ (AG Mannheim, VR 560070) gegen das echte Portal: 2 Vorstände mit Geburtsdatum/Wohnort, Vertretungsregelung, Satzung 20.11.2021 / Änderung 05.04.2025, 4 Eintragungen, 7 Eintragungstexte; zweiter Abruf aus Cache (kein Portalzugriff), „Aktualisieren“ erzwingt Live-Abruf; Quota 3/20 nach Suche+Detail, 5/20 nach Refresh |
| Playwright Registerdetails | **21/21 Checks grün** – Desktop 1280 px, Mobil 390/320 px: Abschnitt sichtbar, Laden über Button, Vorstand/Eintragungstexte/Satzungstermine/Quelle SI-XML, Cache-Anzeige, Refresh+Quota, kein horizontales Overflow, keine Console-Fehler |
| Playwright Mobile | **60/60 Checks grün** – 6 Breiten (320/360/375/390/414/430 px) × 9 Routen inkl. Login-Screen & Detail-Drawer; kein horizontales Scrollen, Inputs ≥ 16 px, keine Console-/Page-Errors; Desktop-Sichtprüfung 1280 px |

Tests selbst ausführen (Backend):

```bash
cd app/backend
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python3 -m pytest -q
```

> Hinweis: `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1` umgeht inkompatible global installierte Pytest-Plugins (z. B. altes `pytest-sugar`) auf dem Entwicklungsrechner.

---

## Entwicklung & lokaler Start

```bash
# Backend (Port 8793)
cd app/backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
VR_DATA_DIR=/tmp/vereinsradar-dev VR_FRONTEND_DIST=../frontend/dist \
  .venv/bin/uvicorn vereinsradar.main:app --host 127.0.0.1 --port 8793

# Frontend (Dev-Server mit Proxy auf 8793)
cd app/frontend
npm install
npm run dev        # http://127.0.0.1:5174
npm run build      # Produktions-Build nach dist/
```

Projektstruktur:

```
app/backend/vereinsradar/   FastAPI-App: portal.py (Client/Parser + Dokumentabruf), details.py (SI-XML-Parser), zufi.py (Gerichtsfinder), service.py, db.py, auth.py, demo.py, main.py, data/courts.json
app/backend/tests/          pytest + HTML/JSON-Fixtures
app/frontend/src/           React + ECharts (pages/, components/, charts.js, styles.css)
deploy/vereinsradar.service systemd-Unit
install/vereinsradar.sh     Proxmox-Installer (One-Liner)
harness/run.sh              Mock-Harness (221 Assertions)
```

Datenquelle & Inspiration für die Formular-Parameter: [bundesAPI/handelsregister](https://github.com/bundesAPI/handelsregister) (keine Lizenz dort erkennbar → Client eigenständig implementiert).

---

## Lizenz

[MIT](LICENSE) – siehe LICENSE. Datenquelle: gemeinsames Registerportal der Länder ([handelsregister.de](https://www.handelsregister.de/)); Gerichtsfinder: Serviceportal Baden-Württemberg (service-bw.de, ZuFi-API) und OpenPLZ API (openplzapi.org). Es gelten zusätzlich die Nutzungsordnung und Datenschutzhinweise der jeweiligen Anbieter.
