"""Client und Parser für das gemeinsame Registerportal (handelsregister.de), Registerart VR.

Das Portal ist eine JSF/PrimeFaces-Anwendung ohne offizielle JSON-API. Eine Suche
besteht aus drei HTTP-Schritten:
  1. GET  /                         -> Startseite (Session + ViewState)
  2. POST /rp_web/welcome.xhtml     -> Navigation "Erweiterte Suche" (ViewState)
  3. POST <Formular-Action>         -> Suche absenden, HTML-Ergebnisliste parsen

Wichtig für das Vereinsregister:
  - Das Portal liefert maximal 100 Treffer pro Suche und keine Pagination
    ("Die maximale Trefferanzahl von 100 wurde überschritten").
  - Eine Suche nur nach Registergericht oder Ort (ohne Schlagwort) ist erlaubt
    und funktioniert; der PLZ-Filter liefert in Kombination mit VR/ohne
    Schlagwort einen internen Serverfehler und wird daher nicht verwendet.
  - Die Nutzungsordnung erlaubt maximal 60 Abrufe pro Stunde und untersagt
    systematische Massenabfragen. Drosselung/Cache passieren im Service.
"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Any

import requests
from bs4 import BeautifulSoup
from urllib.parse import urljoin

from . import config

DATA_DIR = Path(__file__).resolve().parent / "data"

STATES: list[str] = [
    "Baden-Württemberg",
    "Bayern",
    "Berlin",
    "Brandenburg",
    "Bremen",
    "Hamburg",
    "Hessen",
    "Mecklenburg-Vorpommern",
    "Niedersachsen",
    "Nordrhein-Westfalen",
    "Rheinland-Pfalz",
    "Saarland",
    "Sachsen",
    "Sachsen-Anhalt",
    "Schleswig-Holstein",
    "Thüringen",
]
STATE_FIELD = {state: f"form:{state}_input" for state in STATES}
# VereinsRadar ist auf das Vereinsregister spezialisiert.
REGISTER_TYPES = ["VR"]
MODES = {"all": "1", "min": "2", "exact": "3"}
PAGE_SIZES = [10, 25, 50, 100]
PORTAL_SEARCH_URL = config.PORTAL_BASE + "/rp_web/erweitertesuche/welcome.xhtml"

COURTS: list[dict[str, str]] = json.loads((DATA_DIR / "courts.json").read_text(encoding="utf-8"))
COURT_CODES = {c["value"] for c in COURTS if c["value"]}
COURT_CODE_BY_NAME: dict[str, str] = {}
for _court in COURTS:
    if _court.get("value"):
        COURT_CODE_BY_NAME[f"amtsgericht {_court['label']}".casefold()] = _court["value"]
        COURT_CODE_BY_NAME[_court["label"].casefold()] = _court["value"]


def court_code_for(court_name: str) -> str:
    """Liefert den Portal-Select-Wert zu einem Gerichtsnamen ('Amtsgericht Mannheim')."""
    return COURT_CODE_BY_NAME.get(_clean(court_name).casefold(), "")


class PortalError(Exception):
    """Basisklasse für Portal-Probleme."""


class PortalUnavailableError(PortalError):
    """Netzwerkfehler, HTTP-Fehler, Captcha/Blockade oder abgelaufene Session."""


class PortalFormatError(PortalError):
    """Das HTML des Portals hat sich unerwartet geändert."""


class _TransientPortalError(Exception):
    """Intern: wiederholbarer Netzwerk-/5xx-Fehler."""


def _clean(value: str | None) -> str:
    return re.sub(r"\s+", " ", (value or "").strip())


def collect_form_defaults(form: Any) -> dict[str, str]:
    """Sammelt Browser-Defaultwerte eines HTML-Formulars (Hidden, Selects, Checkboxen)."""
    data: dict[str, str] = {}
    for el in form.find_all(["input", "select", "textarea"]):
        name = el.get("name")
        if not name:
            continue
        if el.name == "select":
            options = el.find_all("option")
            selected = [o for o in options if o.has_attr("selected")]
            if selected:
                data[name] = selected[0].get("value", "")
            elif options:
                data[name] = options[0].get("value", "")
            else:
                data[name] = ""
        elif el.name == "textarea":
            data[name] = el.get_text() or ""
        else:
            kind = (el.get("type") or "text").lower()
            if kind in ("checkbox", "radio"):
                if el.has_attr("checked"):
                    data[name] = el.get("value", "on")
            elif kind in ("submit", "button", "image", "file", "reset"):
                continue
            else:
                data[name] = el.get("value", "")
    return data


def parse_search_form(html: str) -> dict[str, str]:
    soup = BeautifulSoup(html, "html.parser")
    form = soup.find("form", {"name": "form"}) or soup.find("form", {"id": "form"})
    if form is None or form.find("textarea", {"name": "form:schlagwoerter"}) is None:
        if "Ihre Session ist abgelaufen" in html or "Sitzungshinweis" in html:
            raise PortalUnavailableError("Die Portal-Sitzung ist abgelaufen. Bitte erneut versuchen.")
        raise PortalFormatError("Suchformular des Registerportals nicht gefunden.")
    return collect_form_defaults(form)


def build_search_form_data(html: str, params: dict[str, Any]) -> dict[str, str]:
    """Baut die POST-Daten für das Suchformular aus den Formular-Defaults + Suchparametern."""
    data = parse_search_form(html)

    data["form:schlagwoerter"] = params.get("q", "")
    data["form:schlagwortOptionen"] = MODES.get(params.get("mode", "all"), "1")

    if params.get("similar"):
        data["form:aenlichLautendeSchlagwoerterBoolChkbox_input"] = "on"
    else:
        data.pop("form:aenlichLautendeSchlagwoerterBoolChkbox_input", None)

    if params.get("include_deleted"):
        data["form:auchGeloeschte_input"] = "on"
    else:
        data.pop("form:auchGeloeschte_input", None)

    data.pop("form:nurZweigniederlassungenBoolChkbox_input", None)

    for state, field in STATE_FIELD.items():
        if params.get("state") == state:
            data[field] = "on"
        else:
            data.pop(field, None)

    register_type = (params.get("register_type") or "VR").strip().upper()
    if register_type not in REGISTER_TYPES:
        register_type = "VR"
    data["form:registerArt_input"] = register_type
    data["form:registerNummer"] = params.get("register_number") or ""
    data["form:registergericht_input"] = params.get("court") or ""
    data["form:ort"] = params.get("city") or ""
    data["form:ergebnisseProSeite_input"] = str(params.get("page_size") or 100)
    data["form:btnSuche"] = ""
    return data


# Die Registernummer kann von Zusätzen gefolgt werden, z. B.
# "Amtsgericht Wuppertal VR 20419 früher Amtsgericht Remscheid".
_REG_PATTERN = re.compile(r"(?P<reg>(?:HRA|HRB|GnR|VR|PR|GsR)\s*\d+(?:\s*[A-Za-z])?)\b")
_HISTORY_PATTERN = re.compile(r"^\s*(\d+)\.\)\s*(.*)$")


def normalize_register_number(value: str) -> str:
    return _clean(value).upper()


def split_register_text(text: str) -> tuple[str, str, str]:
    """Zerlegt 'Amtsgericht Mannheim VR 560010' in (court, register_number, register_type).

    Zusätze nach der Registernummer (z. B. 'früher Amtsgericht Remscheid') werden
    ignoriert; das Gericht ist der Text vor der Registernummer.
    """
    clean = _clean(text)
    match = _REG_PATTERN.search(clean)
    if not match:
        raise PortalFormatError(f"Registergericht/Registernummer nicht erkennbar: {clean[:120]!r}")
    court = _clean(clean[: match.start()])
    if not court:
        raise PortalFormatError(f"Registergericht nicht erkennbar: {clean[:120]!r}")
    reg_no = normalize_register_number(match.group("reg"))
    reg_type = reg_no.split(" ", 1)[0]
    return court, reg_no, reg_type


def _parse_history_rows(container: Any) -> list[dict[str, str]]:
    history: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for tr in container.find_all("tr"):
        cells = tr.find_all(["td", "th"], recursive=False)
        if len(cells) != 2:
            continue
        texts = [_clean(c.get_text(" ", strip=True)) for c in cells]
        if any(t in ("Branches", "Niederlassungen") for t in texts):
            break
        if "Branches" in texts[0] or "Niederlassungen" in texts[0]:
            break
        m_name = _HISTORY_PATTERN.match(texts[0])
        m_seat = _HISTORY_PATTERN.match(texts[1])
        if not m_name:
            continue
        name = _clean(m_name.group(2))
        seat = _clean(m_seat.group(2)) if m_seat else ""
        key = (name.casefold(), seat.casefold())
        if key in seen or not name:
            continue
        seen.add(key)
        history.append({"name": name, "seat": seat})
    return history


def parse_results(html: str) -> dict[str, Any]:
    """Parst eine Suchergebnisseite des Registerportals."""
    soup = BeautifulSoup(html, "html.parser")
    text = soup.get_text(" ", strip=True)
    title = _clean(soup.title.get_text(" ", strip=True)) if soup.title else ""
    title_low = title.lower()
    text_low = text.lower()

    # Interner Serverfehler (z. B. bei ungültigen Filterkombinationen) klar melden.
    if "interner serverfehler" in text_low or "error 500" in text_low:
        raise PortalUnavailableError(
            "Das Registerportal meldet einen internen Serverfehler (HTTP 500). Bitte die Suche "
            "vereinfachen (z. B. Ort statt PLZ) oder später erneut versuchen."
        )
    # Fehlerdialoge sind in gültigen Seiten als versteckte Templates enthalten ->
    # deshalb primär den Seitentitel prüfen, nicht nur den Text.
    if "sitzungshinweis" in title_low or "fehler" in title_low:
        raise PortalUnavailableError(
            "Das Registerportal meldet eine abgelaufene Sitzung oder einen Verarbeitungsfehler. Bitte erneut versuchen."
        )
    if "Ihre Session ist abgelaufen" in text and "ergebnissForm" not in html and "suchergebnis" not in title_low:
        raise PortalUnavailableError(
            "Das Registerportal meldet eine abgelaufene Sitzung. Bitte erneut versuchen."
        )
    if "Es ist ein Fehler aufgetreten" in text and "suchergebnis" not in title_low and "ergebnissForm" not in html:
        raise PortalUnavailableError("Das Registerportal meldet einen internen Fehler. Bitte später erneut versuchen.")

    results: list[dict[str, Any]] = []
    for outer in soup.select("tr[data-ri]"):
        table = outer.find("table", {"role": "grid"})
        if table is None:
            continue
        tbody = table.find("tbody") or table
        rows = tbody.find_all("tr", recursive=False)
        if len(rows) < 2:
            continue

        header_cells = rows[0].find_all(["td", "th"], recursive=False)
        if not header_cells:
            continue
        bold = rows[0].select_one(".fontWeightBold")
        if bold is not None:
            reg_text = _clean(bold.get_text(" ", strip=True))
            bold.extract()
            state = _clean(header_cells[0].get_text(" ", strip=True))
        else:
            state = ""
            reg_text = _clean(header_cells[0].get_text(" ", strip=True))
        court, reg_no, reg_type = split_register_text(reg_text)

        data_cells = rows[1].find_all(["td", "th"], recursive=False)
        if len(data_cells) < 3:
            continue
        name = _clean(data_cells[0].get_text(" ", strip=True))
        seat = _clean(data_cells[1].get_text(" ", strip=True))
        status = _clean(data_cells[2].get_text(" ", strip=True))
        if not name:
            continue

        docs: list[str] = []
        for anchor in rows[1].select("a.dokumentList"):
            label = _clean(anchor.get_text(" ", strip=True))
            if label and label not in docs:
                docs.append(label)

        history: list[dict[str, str]] = []
        for history_row in rows[2:]:
            history = _parse_history_rows(history_row)
            if history:
                break

        results.append(
            {
                "name": name,
                "seat": seat,
                "state": state,
                "court": court,
                "register_number": reg_no,
                "register_type": reg_type,
                "status": status,
                "documents": docs,
                "history": history,
            }
        )

    truncated = "maximale trefferanzahl von 100" in text_low or "maximale trefferanzahl" in text_low

    total_count: int | None = None
    for pattern in (
        r"Direkte\s+Treffer\s+\d+\s*-\s*\d+\s+von\s+(\d+)\s+Treffer",
        r"von\s+(\d+)\s+Treffer",
    ):
        match = re.search(pattern, text)
        if match:
            total_count = int(match.group(1))
            break

    if not results:
        if (
            "keine treffer" in text_low
            or "keine ergebnisse" in text_low
            or "wurden keine" in text_low
            or "0 treffer" in text_low
            or "Suchergebnis" in text
        ):
            return {
                "results": [],
                "total_count": 0,
                "total_is_exact": True,
                "truncated": False,
            }

    if total_count is None:
        if not results:
            raise PortalFormatError("Suchergebnisseite nicht erkannt (kein Ergebnistext gefunden).")
        total_count = len(results)

    if truncated:
        # Das Portal zeigt nur die ersten 100 Treffer und kennzeichnet das.
        return {
            "results": results,
            "total_count": max(total_count, len(results)),
            "total_is_exact": False,
            "truncated": True,
        }

    return {
        "results": results,
        "total_count": total_count,
        "total_is_exact": True,
        "truncated": False,
    }


class PortalClient:
    """Führt eine Live-Suche gegen handelsregister.de aus."""

    def __init__(self, base_url: str | None = None, timeout: float | None = None) -> None:
        self.base_url = (base_url or config.PORTAL_BASE).rstrip("/")
        self.timeout = timeout or config.PORTAL_TIMEOUT

    def _new_session(self) -> requests.Session:
        session = requests.Session()
        session.headers.update(
            {
                "User-Agent": config.PORTAL_USER_AGENT,
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                "Accept-Language": "de-DE,de;q=0.9,en;q=0.5",
                # Der Loadbalancer des Portals schließt Keep-Alive-Verbindungen
                # nach Redirects unzuverlässig -> neue Verbindung pro Request.
                "Connection": "close",
            }
        )
        return session

    def _request(self, session: requests.Session, method: str, url: str, **kwargs: Any) -> Any:
        """Request mit manueller Redirect-Verfolgung (robust gegen Keep-Alive-Abbrüche)."""
        kwargs["allow_redirects"] = False
        current_method = method
        current_url = url
        for _ in range(6):
            response = session.request(current_method, current_url, **kwargs)
            if response.status_code not in (301, 302, 303, 307, 308):
                return response
            location = response.headers.get("Location")
            if not location:
                return response
            next_url = urljoin(getattr(response, "url", current_url) or current_url, location)
            if response.status_code == 303 or (
                response.status_code in (301, 302) and current_method.upper() not in ("GET", "HEAD")
            ):
                current_method = "GET"
                kwargs.pop("data", None)
            headers = dict(kwargs.get("headers") or {})
            headers["Referer"] = getattr(response, "url", current_url) or current_url
            if current_method == "GET":
                headers.pop("Origin", None)
            kwargs["headers"] = headers
            current_url = next_url
        raise _TransientPortalError("Zu viele Weiterleitungen des Registerportals")

    def search(self, params: dict[str, Any]) -> dict[str, Any]:
        """Führt die Suche aus; wiederholt den kompletten Ablauf bei Verbindungsabbrüchen.

        Das Portal hängt hinter einem Loadbalancer, der gelegentlich Verbindungen
        ohne Antwort schließt. Maximal 3 Versuche mit kurzer Pause, danach klare Fehlermeldung.
        """
        last_error: Exception | None = None
        for attempt in range(3):
            try:
                return self._search_once(params)
            except _TransientPortalError as exc:
                last_error = exc
                if attempt < 2:
                    time.sleep(0.8 * (attempt + 1))
        raise PortalUnavailableError(f"Netzwerkfehler zum Registerportal: {last_error}") from last_error

    def _open_results(self, session: requests.Session, params: dict[str, Any]) -> Any:
        """Durchläuft Startseite → erweiterte Suche → Suchergebnis und liefert die Antwort."""
        try:
            response = self._request(session, "GET", self.base_url + "/", timeout=self.timeout)
        except requests.RequestException as exc:
            raise _TransientPortalError(str(exc)) from exc
        if response.status_code >= 500:
            raise _TransientPortalError(f"HTTP {response.status_code}")
        if response.status_code != 200:
            raise PortalUnavailableError(f"Registerportal nicht erreichbar (HTTP {response.status_code}).")
        soup = BeautifulSoup(response.text, "html.parser")
        nav_form = soup.find("form", {"name": "naviForm"})
        if nav_form is None:
            raise PortalFormatError("Navigationsformular des Registerportals nicht gefunden.")

        nav_data = collect_form_defaults(nav_form)
        nav_data["naviForm:erweiterteSucheLink"] = "naviForm:erweiterteSucheLink"
        nav_data["target"] = "erweiterteSucheLink"
        welcome_url = self.base_url + "/rp_web/welcome.xhtml"
        try:
            response2 = self._request(
                session,
                "POST",
                welcome_url,
                data=nav_data,
                headers={"Referer": response.url, "Origin": self.base_url},
                timeout=self.timeout,
            )
        except requests.RequestException as exc:
            raise _TransientPortalError(str(exc)) from exc
        if response2.status_code >= 500:
            raise _TransientPortalError(f"HTTP {response2.status_code}")
        if response2.status_code != 200:
            raise PortalUnavailableError(
                f"Erweiterte Suche nicht erreichbar (HTTP {response2.status_code})."
            )
        if "Sitzungshinweis" in response2.text and "form:schlagwoerter" not in response2.text:
            raise PortalUnavailableError("Das Registerportal hat die Sitzung verworfen. Bitte erneut versuchen.")

        form_soup = BeautifulSoup(response2.text, "html.parser")
        form = form_soup.find("form", {"name": "form"})
        if form is None:
            raise PortalFormatError("Suchformular des Registerportals nicht gefunden.")
        action = urljoin(response2.url, form.get("action") or response2.url)
        data = build_search_form_data(response2.text, params)
        try:
            response3 = self._request(
                session,
                "POST",
                action,
                data=data,
                headers={"Referer": response2.url, "Origin": self.base_url},
                timeout=max(self.timeout, 45),
            )
        except requests.RequestException as exc:
            raise _TransientPortalError(str(exc)) from exc
        if response3.status_code == 500:
            raise PortalUnavailableError(
                "Das Registerportal meldet einen internen Serverfehler (HTTP 500). Bitte die Suche "
                "vereinfachen (z. B. Ort statt PLZ) oder später erneut versuchen."
            )
        if response3.status_code >= 500:
            raise _TransientPortalError(f"HTTP {response3.status_code}")
        if response3.status_code != 200:
            raise PortalUnavailableError(
                f"Suche fehlgeschlagen (HTTP {response3.status_code}). Möglicherweise wurde die Sitzung verworfen."
            )
        return response3

    def _search_once(self, params: dict[str, Any]) -> dict[str, Any]:
        session = self._new_session()
        try:
            response3 = self._open_results(session, params)
            return parse_results(response3.text)
        finally:
            session.close()

    def fetch_document(
        self, params: dict[str, Any], court: str, register_number: str, doc_type: str = "SI"
    ) -> dict[str, Any]:
        """Lädt ein Registerdokument (z. B. SI = Strukturierter Registerinhalt) als Bytes.

        Führt zuerst eine Suche aus, wählt in der Trefferliste die Zeile mit passendem
        Gericht + Registernummer und löst dort den Dokument-Link per Formular-POST aus.
        """
        last_error: Exception | None = None
        for attempt in range(3):
            try:
                return self._fetch_document_once(params, court, register_number, doc_type)
            except _TransientPortalError as exc:
                last_error = exc
                if attempt < 2:
                    time.sleep(0.8 * (attempt + 1))
        raise PortalUnavailableError(f"Netzwerkfehler zum Registerportal: {last_error}") from last_error

    def _fetch_document_once(
        self, params: dict[str, Any], court: str, register_number: str, doc_type: str
    ) -> dict[str, Any]:
        session = self._new_session()
        try:
            response3 = self._open_results(session, params)
            soup = BeautifulSoup(response3.text, "html.parser")
            form = soup.find("form", {"name": "ergebnissForm"})
            if form is None:
                low = soup.get_text(" ", strip=True).lower()
                if "keine treffer" in low or "keine ergebnisse" in low or "wurden keine" in low:
                    raise PortalFormatError(
                        "Der Verein wurde im Registerportal nicht gefunden (keine Treffer für die Detailabfrage)."
                    )
                raise PortalFormatError("Trefferformular des Registerportals nicht gefunden.")

            target_court = _clean(court).casefold()
            target_reg = normalize_register_number(register_number)
            matched_row = None
            for outer in soup.select("tr[data-ri]"):
                table = outer.find("table", {"role": "grid"})
                if table is None:
                    continue
                tbody = table.find("tbody") or table
                rows = tbody.find_all("tr", recursive=False)
                if not rows:
                    continue
                bold = rows[0].select_one(".fontWeightBold")
                if bold is not None:
                    reg_text = _clean(bold.get_text(" ", strip=True))
                else:
                    cells = rows[0].find_all(["td", "th"], recursive=False)
                    reg_text = _clean(cells[0].get_text(" ", strip=True)) if cells else ""
                try:
                    row_court, row_reg, _ = split_register_text(reg_text)
                except PortalFormatError:
                    continue
                if _clean(row_court).casefold() == target_court and normalize_register_number(row_reg) == target_reg:
                    matched_row = outer
                    break
            if matched_row is None:
                raise PortalFormatError("Der Verein wurde in der Trefferliste der Detailabfrage nicht gefunden.")

            doc_link = None
            for anchor in matched_row.select("a.dokumentList"):
                if _clean(anchor.get_text(" ", strip=True)).upper() == doc_type.upper():
                    doc_link = anchor
                    break
            if doc_link is None:
                raise PortalFormatError(f"Dokument {doc_type} ist für diesen Eintrag nicht verfügbar.")

            data = collect_form_defaults(form)
            data.update(parse_document_submit_params(doc_link.get("onclick") or ""))
            action = urljoin(response3.url, form.get("action") or response3.url)
            try:
                response4 = self._request(
                    session,
                    "POST",
                    action,
                    data=data,
                    headers={"Referer": response3.url, "Origin": self.base_url},
                    timeout=max(self.timeout, 60),
                )
            except requests.RequestException as exc:
                raise _TransientPortalError(str(exc)) from exc
            if response4.status_code == 500:
                raise PortalUnavailableError(
                    "Das Registerportal meldet einen internen Serverfehler (HTTP 500) beim Dokumentabruf."
                )
            if response4.status_code >= 500:
                raise _TransientPortalError(f"HTTP {response4.status_code}")
            if response4.status_code != 200:
                raise PortalUnavailableError(
                    f"Dokumentabruf fehlgeschlagen (HTTP {response4.status_code}). Möglicherweise wurde die Sitzung verworfen."
                )
            content_type = response4.headers.get("Content-Type", "")
            if "html" in content_type.lower():
                raise PortalFormatError(
                    "Das Registerportal lieferte statt des Dokuments eine HTML-Seite (Sitzung abgelaufen?)."
                )
            disposition = response4.headers.get("Content-Disposition", "")
            match = re.search(r'filename="?([^";]+)"?', disposition)
            filename = match.group(1) if match else ""
            return {
                "doc_type": doc_type.upper(),
                "filename": filename,
                "content_type": content_type,
                "content": response4.content,
            }
        finally:
            session.close()


def parse_document_submit_params(onclick: str) -> dict[str, str]:
    """Liest PrimeFaces.addSubmitParam('ergebnissForm', {...})-Parameter aus einem Dokument-Link."""
    match = re.search(r"addSubmitParam\('ergebnissForm',\{(.*?)\}\)", onclick or "", re.S)
    if not match:
        return {}
    return {k: v for k, v in re.findall(r"'([^']+)':'([^']*)'", match.group(1))}
