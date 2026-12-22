#!/usr/bin/env python3
"""Ricerca giornaliera di weekend low cost da Torino, Malpensa e Cuneo.

Interroga il motore tariffe pubblico di Ryanair per ogni weekend (venerdì-domenica)
e per ogni ponte, applica orari, mete escluse e budget per aeroporto, confronta con
la ricerca del giorno prima e manda un'email di riepilogo.

Solo libreria standard di Python: nessun pacchetto da installare.

Variabili d'ambiente per l'email (se mancano, il riepilogo viene solo stampato):
  GMAIL_USER          indirizzo Gmail che spedisce
  GMAIL_APP_PASSWORD  password per le app di Google (16 caratteri)
  MAIL_TO             destinatario (anche più indirizzi separati da virgola)
Facoltativa, per le altre compagnie tramite Google Voli:
  SERPAPI_KEY         chiave di serpapi.com (piano gratuito: 250 ricerche al mese)
"""
import datetime as dt
import html
import json
import os
import smtplib
import sys
import time
import urllib.parse
import urllib.request
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from pathlib import Path

HERE = Path(__file__).resolve().parent
API = "https://services-api.ryanair.com/farfnd/v4/roundTripFares"
SERPAPI = "https://serpapi.com/search.json"
NOMI_AEROPORTI = {"TRN": "Torino", "MXP": "Malpensa", "CUF": "Cuneo"}
GIORNI = ["lun", "mar", "mer", "gio", "ven", "sab", "dom"]
MESI = ["gen", "feb", "mar", "apr", "mag", "giu", "lug", "ago", "set", "ott", "nov", "dic"]


def d(s):
    return dt.date.fromisoformat(s)


def etichetta(x):
    return f"{GIORNI[x.weekday()]} {x.day} {MESI[x.month - 1]}"


# ---------- costi e budget ----------

def costo_auto(cfg, aeroporto, giorni):
    a = cfg["auto"]
    p = a[aeroporto]
    carburante = p["km_ar"] * a["consumo_l_100km"] / 100 * a["benzina_euro_litro"]
    parcheggio = p["parcheggio_3_giorni"] + p["giorno_in_piu"] * max(0, giorni - 3)
    return round(carburante + p["pedaggi_ar"] + parcheggio)


def budget_volo(cfg, aeroporto, giorni):
    """Budget volo A/R a persona: quello di Torino meno il costo auto in più, diviso per le persone."""
    extra = max(0, costo_auto(cfg, aeroporto, giorni) - costo_auto(cfg, "TRN", giorni))
    return int(cfg["budget_volo_ar_a_persona_da_torino"] - extra / max(1, cfg["persone"]))


# ---------- calendario ----------

def viaggi(cfg, oggi):
    """Elenco dei viaggi da cercare: weekend normali e ponti."""
    inizio = max(d(cfg["periodo"]["dal"]), oggi + dt.timedelta(days=1))
    fine = d(cfg["periodo"]["ultimo_venerdi"])
    esclusi = {e["venerdi"] for e in cfg["weekend_esclusi"]}
    ponti = {p["venerdi"]: p for p in cfg["ponti"]}
    ven = inizio + dt.timedelta(days=(4 - inizio.weekday()) % 7)
    out = []
    while ven <= fine:
        dom = ven + dt.timedelta(days=2)
        k = ven.isoformat()
        if k not in esclusi and ven.month not in cfg["mesi_esclusi"] and dom.month not in cfg["mesi_esclusi"]:
            out.append({"id": k, "tipo": "weekend", "nome": "", "partenza": ven, "ritorno": dom})
            if k in ponti:
                p = ponti[k]
                out.append({"id": k, "tipo": "ponte", "nome": p["nome"],
                             "partenza": d(p["partenza"]), "ritorno": d(p["ritorno"])})
        ven += dt.timedelta(days=7)
    return out


def ora_andata(cfg, v):
    # Venerdì lavorativo: si parte dopo pranzo. Ponte che inizia con un festivo: qualsiasi ora.
    o = cfg["orari"]
    return o["andata_venerdi_dalle"] if v["partenza"].weekday() == 4 else o["andata_festivo_dalle"]


# ---------- Ryanair ----------

def cerca_ryanair(aeroporto, v, cfg):
    params = {
        "departureAirportIataCode": aeroporto,
        "outboundDepartureDateFrom": v["partenza"].isoformat(),
        "outboundDepartureDateTo": v["partenza"].isoformat(),
        "inboundDepartureDateFrom": v["ritorno"].isoformat(),
        "inboundDepartureDateTo": v["ritorno"].isoformat(),
        "outboundDepartureTimeFrom": ora_andata(cfg, v),
        "outboundDepartureTimeTo": "23:59",
        "inboundDepartureTimeFrom": cfg["orari"]["ritorno_dalle"],
        "inboundDepartureTimeTo": "23:59",
        "currency": "EUR",
        "market": "it-it",
        "language": "it",
        "adultPaxCount": "1",
    }
    url = API + "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (weekend-low-cost personale)",
        "Accept": "application/json",
    })
    for tentativo in range(3):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.load(r).get("fares", [])
        except Exception as e:  # rete, limite di richieste, risposta vuota
            if tentativo == 2:
                print(f"  ! {aeroporto} {v['id']} {v['tipo']}: {e}", file=sys.stderr)
                return None
            time.sleep(5 * (tentativo + 1))


def leggi_tariffa(f):
    """Estrae i campi utili da una tariffa Ryanair. Ritorna None se la struttura non torna."""
    try:
        out, inb = f["outbound"], f["inbound"]
        arr = out["arrivalAirport"]
        prezzo = f.get("summary", {}).get("price", {}).get("value")
        if prezzo is None:
            prezzo = out["price"]["value"] + inb["price"]["value"]
        return {
            "meta": arr["iataCode"],
            "citta": (arr.get("city") or {}).get("name") or arr.get("name") or arr["iataCode"],
            "paese": arr.get("countryName", ""),
            "andata": out["departureDate"][11:16],
            "arrivo_andata": out.get("arrivalDate", "")[11:16],
            "ritorno": inb["departureDate"][11:16],
            "arrivo_ritorno": inb.get("arrivalDate", "")[11:16],
            "prezzo": round(float(prezzo), 2),
            "compagnia": "Ryanair",
        }
    except (KeyError, TypeError, ValueError):
        return None


def link_ryanair(aeroporto, meta, v):
    q = urllib.parse.urlencode({
        "adults": 2, "teens": 0, "children": 0, "infants": 0,
        "dateOut": v["partenza"].isoformat(), "dateIn": v["ritorno"].isoformat(),
        "isReturn": "true", "originIata": aeroporto, "destinationIata": meta,
    })
    return "https://www.ryanair.com/it/it/trip/flights/select?" + q


# ---------- ricerca completa ----------

def ricerca(cfg, oggi, fetch=cerca_ryanair, pausa=1.0):
    risultati, errori, chiamate = [], 0, 0
    escluse = {m.upper() for m in cfg["mete_escluse"]}
    for v in viaggi(cfg, oggi):
        giorni = (v["ritorno"] - v["partenza"]).days + 1
        for a in cfg["aeroporti"]:
            fares = fetch(a, v, cfg)
            chiamate += 1
            if fares is None:
                errori += 1
                continue
            bud = budget_volo(cfg, a, giorni)
            for f in fares:
                t = leggi_tariffa(f)
                if not t or t["meta"] in escluse:
                    continue
                if t["andata"] < ora_andata(cfg, v) or t["ritorno"] < cfg["orari"]["ritorno_dalle"]:
                    continue
                if t["prezzo"] > bud:
                    continue
                auto = costo_auto(cfg, a, giorni)
                t.update({
                    "chiave": f"{a}|{t['meta']}|{v['id']}|{v['tipo']}",
                    "aeroporto": a, "viaggio": v["id"], "tipo": v["tipo"], "ponte": v["nome"],
                    "dal": v["partenza"].isoformat(), "al": v["ritorno"].isoformat(),
                    "giorni": giorni, "budget": bud, "auto": auto,
                    "totale": round(t["prezzo"] * cfg["persone"] + auto),
                    "link": link_ryanair(a, t["meta"], v),
                })
                risultati.append(t)
            if pausa:
                time.sleep(pausa)
    risultati.sort(key=lambda r: (r["totale"], r["dal"]))
    return risultati, errori, chiamate


# ---------- Google Voli (SerpApi): le altre compagnie ----------

def cerca_google(cfg, v, key, aeroporto):
    """Google Travel Explore: con una ricerca, il volo diretto più economico (non Ryanair)
    verso ogni meta raggiungibile, per le date del viaggio. Non fornisce gli orari."""
    params = {
        "engine": "google_travel_explore",
        "departure_id": aeroporto,
        "outbound_date": v["partenza"].isoformat(),
        "return_date": v["ritorno"].isoformat(),
        "travel_mode": "1",               # solo voli
        "stops": "1",                     # solo diretti
        "exclude_airlines": "FR",         # Ryanair la cerchiamo già gratis
        "currency": "EUR", "hl": "it", "gl": "it",
        "api_key": key,
    }
    url = SERPAPI + "?" + urllib.parse.urlencode(params)
    try:
        with urllib.request.urlopen(url, timeout=90) as r:
            data = json.load(r)
    except Exception as e:
        print(f"  ! Google {aeroporto} {v['id']} {v['tipo']}: {e}", file=sys.stderr)
        return None
    if data.get("error") and "any results" not in data["error"]:
        print(f"  ! Google {aeroporto} {v['id']}: {data['error']}", file=sys.stderr)
        return None
    return data


def leggi_google(data):
    """Una tariffa per meta. Il prezzo di Google è andata + ritorno a persona."""
    out = {}
    for x in data.get("destinations") or []:
        try:
            aero = x.get("destination_airport") or {}
            meta = (aero.get("code") or "").upper()
            prezzo = x.get("flight_price")
            if not meta or prezzo is None:
                continue
            t = {"meta": meta, "citta": x.get("name") or aero.get("name") or meta, "paese": x.get("country", ""),
                 "andata": "", "arrivo_andata": "", "ritorno": "", "arrivo_ritorno": "",
                 "prezzo": round(float(prezzo), 2), "compagnia": x.get("airline", "")}
        except (TypeError, ValueError):
            continue
        if meta not in out or t["prezzo"] < out[meta]["prezzo"]:
            out[meta] = t
    return list(out.values())


def link_google(aeroporto, meta, v):
    q = f"Flights from {aeroporto} to {meta} on {v['partenza'].isoformat()} through {v['ritorno'].isoformat()} nonstop"
    return "https://www.google.com/travel/flights?hl=it&curr=EUR&q=" + urllib.parse.quote(q)


def viaggi_google(cfg, oggi):
    """Fasce di distanza: i viaggi vicini ogni giorno, quelli più lontani a turno.
    Ogni fascia prende i successivi `viaggi` viaggi e ne cerca ogni giorno 1 su `ogni_giorni`.
    Con 3 vicini ogni giorno + 9 medi ogni 3 giorni + tutti gli altri ogni 14 giorni:
    circa 8 ricerche al giorno, 240 al mese, e nessun weekend resta scoperto."""
    tutti = viaggi(cfg, oggi)
    scelti, inizio = [], 0
    for f in cfg["google"]["fasce"]:
        fascia = tutti[inizio: inizio + f["viaggi"]]
        inizio += f["viaggi"]
        n = max(1, f["ogni_giorni"])
        scelti += fascia[oggi.toordinal() % n:: n]
    return scelti


def ricerca_google(cfg, oggi, quota, fetch=cerca_google, key=None):
    """Viaggi scelti dalle fasce, per ogni aeroporto Google. Rispetta il limite mensile."""
    g = cfg.get("google") or {}
    key = key or os.environ.get("SERPAPI_KEY")
    if not g.get("attivo") or not key:
        return [], 0, 0, "Google Voli non attivo (manca SERPAPI_KEY)."
    mese = oggi.strftime("%Y-%m")
    usate = quota.get(mese, 0)
    risultati, errori, chiamate = [], 0, 0
    escluse = {m.upper() for m in cfg["mete_escluse"]}
    scelte = {m.upper() for m in g.get("mete", [])}
    for v in viaggi_google(cfg, oggi):
        giorni = (v["ritorno"] - v["partenza"]).days + 1
        for a in g["aeroporti"]:
            if usate >= g["limite_mensile"]:
                break
            data = fetch(cfg, v, key, a)
            chiamate += 1
            usate += 1
            if data is None:
                errori += 1
                continue
            tariffe = leggi_google(data)
            bud = budget_volo(cfg, a, giorni)
            minimi = sorted((t["prezzo"], t["meta"], t["compagnia"]) for t in tariffe)[:3]
            print(f"  Google {a} {v['id']} {v['tipo']}: {len(tariffe)} mete, più economiche: "
                  + (", ".join(f"{m} {c} €{p:.0f}" for p, m, c in minimi) or "nessuna"))
            for t in tariffe:
                if t["meta"] in escluse or t["prezzo"] > bud:
                    continue
                if g.get("solo_mete_scelte", True) and scelte and t["meta"] not in scelte:
                    continue
                auto = costo_auto(cfg, a, giorni)
                t.update({
                    "chiave": f"G|{a}|{t['meta']}|{v['id']}|{v['tipo']}",
                    "aeroporto": a, "viaggio": v["id"], "tipo": v["tipo"], "ponte": v["nome"],
                    "dal": v["partenza"].isoformat(), "al": v["ritorno"].isoformat(),
                    "giorni": giorni, "budget": bud, "auto": auto,
                    "totale": round(t["prezzo"] * cfg["persone"] + auto),
                    "link": link_google(a, t["meta"], v),
                })
                risultati.append(t)
    quota[mese] = usate
    nota = f"Google Voli: {usate} ricerche usate su {g['limite_mensile']} questo mese."
    return risultati, errori, chiamate, nota


def confronta(risultati, stato_prec):
    """Segna offerte nuove e ribassi rispetto alla ricerca precedente."""
    for r in risultati:
        prima = stato_prec.get(r["chiave"])
        if prima is None:
            r["novita"] = "nuova"
        elif r["prezzo"] < prima - 0.5:
            r["novita"] = f"−€ {prima - r['prezzo']:.0f}"
        else:
            r["novita"] = ""
    return {r["chiave"]: r["prezzo"] for r in risultati}


# ---------- email ----------

def componi_email(cfg, risultati, errori, chiamate, oggi, nota=""):
    nuove = [r for r in risultati if r["novita"]]
    # Prima le novità (nuove o ribassate), poi le altre, sempre dalla più economica
    righe = sorted(risultati, key=lambda r: (not r["novita"], r["totale"], r["dal"]))[: cfg["email"]["max_righe"]]
    pers = cfg["persone"]
    bud = {a: budget_volo(cfg, a, 3) for a in cfg["aeroporti"]}
    oggetto = (f"Weekend low cost: {len(risultati)} voli nel budget"
               + (f", {len(nuove)} novità" if nuove else ", nessuna novità"))

    testo = [f"Ricerca del {oggi.strftime('%d/%m/%Y')}. {nota}",
             "Budget volo A/R a persona: " + ", ".join(f"{a} € {b}" for a, b in bud.items()) + ".",
             f"{len(risultati)} offerte nel budget, novità (nuove o ribassate): {len(nuove)}.", ""]
    for r in righe:
        testo.append(f"{'* ' if r['novita'] else '  '}{etichetta(d(r['dal']))} → {etichetta(d(r['al']))}"
                     f"{' (ponte ' + r['ponte'] + ')' if r['tipo'] == 'ponte' else ''}: "
                     f"{r['aeroporto']} → {r['citta']} ({r['meta']}) {r['compagnia']} {(r['andata'] + '/' + r['ritorno']) if r['andata'] else 'orari da verificare'}, "
                     f"volo € {r['prezzo']:.0f} a persona, totale in {pers} € {r['totale']} {r['novita']}")
        testo.append(f"    {r['link']}")
    if errori:
        testo.append(f"\nAttenzione: {errori} ricerche su {chiamate} non hanno risposto.")

    e = html.escape
    tr = []
    for r in righe:
        nov = f'<span style="color:#e8551f;font-weight:700">{e(r["novita"])}</span>' if r["novita"] else ""
        ponte = f'<br><span style="color:#1d5fe0">Ponte {e(r["ponte"])}</span>' if r["tipo"] == "ponte" else ""
        tr.append(
            "<tr>"
            f'<td style="padding:8px;border-bottom:1px solid #e3e7ee;white-space:nowrap">{e(etichetta(d(r["dal"])))} → {e(etichetta(d(r["al"])))}{ponte}</td>'
            f'<td style="padding:8px;border-bottom:1px solid #e3e7ee"><b>{e(r["citta"])}</b> {e(r["meta"])}<br>'
            f'<span style="color:#5b6573">da {e(NOMI_AEROPORTI.get(r["aeroporto"], r["aeroporto"]))} · {e(r["compagnia"])} · {e(r["andata"] + " / " + r["ritorno"]) if r["andata"] else "orari da verificare"}</span></td>'
            f'<td style="padding:8px;border-bottom:1px solid #e3e7ee;text-align:right;white-space:nowrap">€ {r["prezzo"]:.0f}<br>'
            f'<span style="color:#5b6573;font-size:12px">max € {r["budget"]}</span></td>'
            f'<td style="padding:8px;border-bottom:1px solid #e3e7ee;text-align:right;white-space:nowrap"><b>€ {r["totale"]}</b><br>{nov}</td>'
            f'<td style="padding:8px;border-bottom:1px solid #e3e7ee"><a href="{e(r["link"])}">Prenota</a></td>'
            "</tr>")
    corpo = (
        '<div style="font-family:Arial,sans-serif;color:#121820;max-width:760px">'
        f'<h2 style="margin:0 0 6px">{len(risultati)} voli nel budget, {len(nuove)} novità</h2>'
        f'<p style="margin:0 0 12px;color:#5b6573">Ricerca del {oggi.strftime("%d/%m/%Y")} · {e(nota)} · '
        "andata venerdì dalle " + e(cfg["orari"]["andata_venerdi_dalle"]) + ", ritorno dalle " + e(cfg["orari"]["ritorno_dalle"])
        + " · solo bagaglio sotto il sedile.<br>Budget volo A/R a persona: "
        + ", ".join(f"{a} € {b}" for a, b in bud.items())
        + f". Totale = volo × {pers} persone + auto, pedaggi e parcheggio.</p>"
        + ('<table style="border-collapse:collapse;width:100%;font-size:14px">'
           '<tr style="text-align:left;color:#5b6573;font-size:12px"><th style="padding:8px">Date</th><th style="padding:8px">Meta</th>'
           '<th style="padding:8px;text-align:right">Volo a pers.</th><th style="padding:8px;text-align:right">Totale</th><th></th></tr>'
           + "".join(tr) + "</table>" if righe else "<p>Oggi nessun volo rientra nel budget.</p>")
        + (f'<p style="color:#e8551f">Attenzione: {errori} ricerche su {chiamate} non hanno risposto.</p>' if errori else "")
        + (f'<p style="color:#5b6573;font-size:12px">Mostrate le prime {len(righe)} offerte su {len(risultati)}.</p>' if len(risultati) > len(righe) else "")
        + '<p style="color:#5b6573;font-size:12px">I prezzi cambiano: verifica sempre sul sito della compagnia prima di prenotare. Per i voli da Google Voli il link apre la ricerca: lì scegli il volo di ritorno.</p></div>')
    return oggetto, "\n".join(testo), corpo


def invia_email(oggetto, testo, corpo):
    user, pwd, to = os.environ.get("GMAIL_USER"), os.environ.get("GMAIL_APP_PASSWORD"), os.environ.get("MAIL_TO")
    if not (user and pwd and to):
        print("Email non configurata: stampo il riepilogo.\n")
        print(oggetto, "\n", testo, sep="")
        return False
    msg = MIMEMultipart("alternative")
    msg["Subject"], msg["From"], msg["To"] = oggetto, user, to
    msg.attach(MIMEText(testo, "plain", "utf-8"))
    msg.attach(MIMEText(corpo, "html", "utf-8"))
    with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=60) as s:
        s.login(user, pwd.replace(" ", ""))
        s.sendmail(user, [x.strip() for x in to.split(",")], msg.as_string())
    print("Email inviata:", oggetto)
    return True


def tabella_markdown(cfg, risultati, nota, oggi):
    """Riepilogo in Markdown per la segnalazione su GitHub (GitHub la inoltra per email)."""
    righe = sorted(risultati, key=lambda r: (not r["novita"], r["totale"], r["dal"]))[: cfg["email"]["max_righe"]]
    bud = {a: budget_volo(cfg, a, 3) for a in cfg["aeroporti"]}
    nuove = sum(1 for r in risultati if r["novita"])
    out = [f"**{len(risultati)} voli nel budget, {nuove} novità** · ricerca del {oggi.strftime('%d/%m/%Y')}", "",
           f"{nota}", "",
           "Budget volo andata + ritorno a persona: " + ", ".join(f"{a} € {b}" for a, b in bud.items())
           + f". Totale = volo × {cfg['persone']} persone + auto, pedaggi e parcheggio.", ""]
    if not righe:
        out.append("Oggi nessun volo rientra nel budget.")
        return "\n".join(out)
    out += ["| Date | Meta | Da | Compagnia | Orari | Volo a pers. | Totale | |", "|---|---|---|---|---|--:|--:|---|"]
    for r in righe:
        date = f"{etichetta(d(r['dal']))} → {etichetta(d(r['al']))}" + (f" (ponte {r['ponte']})" if r["tipo"] == "ponte" else "")
        orari = f"{r['andata']} / {r['ritorno']}" if r["andata"] else "da verificare"
        nov = f" **{r['novita']}**" if r["novita"] else ""
        cella = lambda s: str(s).replace("|", "/")
        out.append(f"| {cella(date)} | **{cella(r['citta'])}** {r['meta']} | {r['aeroporto']} | {cella(r['compagnia'])} | {orari} "
                   f"| € {r['prezzo']:.0f} | € {r['totale']}{nov} | [Prenota]({r['link']}) |")
    if len(risultati) > len(righe):
        out += ["", f"_Mostrate le prime {len(righe)} offerte su {len(risultati)}._"]
    out += ["", "_I prezzi cambiano: verifica sempre sul sito della compagnia prima di prenotare._"]
    return "\n".join(out)


def api_github(metodo, percorso, dati=None):
    token, repo = os.environ["GITHUB_TOKEN"], os.environ["GITHUB_REPOSITORY"]
    req = urllib.request.Request(
        f"https://api.github.com/repos/{repo}{percorso}", method=metodo,
        data=json.dumps(dati).encode() if dati is not None else None,
        headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
                 "Content-Type": "application/json", "User-Agent": "weekend-low-cost"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


def pubblica_segnalazione(oggetto, corpo_md):
    """Apre una segnalazione (issue) con il riepilogo e chiude quella del giorno prima.
    GitHub manda l'email al proprietario del repository: nessuna password necessaria."""
    if not (os.environ.get("GITHUB_TOKEN") and os.environ.get("GITHUB_REPOSITORY")):
        return False
    etichetta_issue = "ricerca-voli"
    for vecchia in api_github("GET", f"/issues?state=open&labels={etichetta_issue}&per_page=50"):
        api_github("PATCH", f"/issues/{vecchia['number']}", {"state": "closed"})
    dati = {"title": oggetto, "body": corpo_md, "labels": [etichetta_issue]}
    proprietario = os.environ.get("GITHUB_REPOSITORY_OWNER")
    if proprietario:
        dati["assignees"] = [proprietario]
    nuova = api_github("POST", "/issues", dati)
    print("Segnalazione pubblicata:", nuova.get("html_url"))
    return True


CAMPI_SITO = ("dal", "al", "tipo", "ponte", "viaggio", "aeroporto", "meta", "citta", "paese", "compagnia",
              "andata", "ritorno", "prezzo", "totale", "novita", "link")


def scrivi_sito(risultati, nota):
    """Scrive docs/risultati.json, letto dall'app pubblicata su GitHub Pages."""
    try:
        from zoneinfo import ZoneInfo
        adesso = dt.datetime.now(ZoneInfo("Europe/Rome"))
    except Exception:
        adesso = dt.datetime.now()
    voli = [{k: r[k] for k in CAMPI_SITO if r.get(k) not in (None, "", False) or k in ("ponte", "andata", "ritorno", "novita")}
            for r in risultati]
    for v in voli:
        if v.get("novita") is True:
            v["novita"] = "nuova"
        elif v.get("novita") in (None, False):
            v["novita"] = ""
    dati = {"aggiornato": adesso.strftime("%d/%m/%Y ore %H:%M"), "fonte": nota, "voli": voli}
    cartella = HERE / "docs"
    cartella.mkdir(exist_ok=True)
    (cartella / "risultati.json").write_text(json.dumps(dati, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def main():
    cfg = json.loads((HERE / "config.json").read_text(encoding="utf-8"))
    oggi = dt.date.today()
    file_stato = HERE / "stato.json"
    stato_prec = json.loads(file_stato.read_text(encoding="utf-8")) if file_stato.exists() else {}

    file_quota = HERE / "quota_google.json"
    quota = json.loads(file_quota.read_text(encoding="utf-8")) if file_quota.exists() else {}

    risultati, errori, chiamate = ricerca(cfg, oggi)
    print(f"Ryanair: {chiamate} ricerche, {errori} errori, {len(risultati)} offerte nel budget.")
    rg, eg, cg, nota_g = ricerca_google(cfg, oggi, quota)
    print(f"{nota_g} Oggi {cg} ricerche, {eg} errori, {len(rg)} offerte nel budget.")
    file_quota.write_text(json.dumps(quota, indent=1, sort_keys=True), encoding="utf-8")
    risultati = sorted(risultati + rg, key=lambda r: (r["totale"], r["dal"]))
    errori, chiamate = errori + eg, chiamate + cg
    nota = "Ryanair" + (" + altre compagnie da Google Voli (Torino, prossimi weekend). " + nota_g if cg else " (Google Voli non attivo)")
    if chiamate and errori == chiamate:
        print("Nessuna ricerca ha risposto: non aggiorno lo stato e non mando email.", file=sys.stderr)
        sys.exit(1)

    stato = confronta(risultati, stato_prec)
    file_stato.write_text(json.dumps(stato, indent=1, sort_keys=True), encoding="utf-8")
    (HERE / "ultimi_risultati.json").write_text(json.dumps(risultati, indent=1, ensure_ascii=False), encoding="utf-8")
    scrivi_sito(risultati, nota)
    try:
        import treni
        treni.esegui(cfg, oggi, HERE, viaggi(cfg, oggi))
    except Exception as e:
        print("Treni Parigi: errore", e)

    novita = any(r["novita"] for r in risultati)
    if novita or cfg["email"]["invia_anche_senza_novita"]:
        oggetto, testo, corpo = componi_email(cfg, risultati, errori, chiamate, oggi, nota)
        inviata = False
        try:
            inviata = invia_email(oggetto, testo, corpo)
        except Exception as e:
            print(f"! Email Gmail non inviata: {e}", file=sys.stderr)
        if not inviata:
            pubblica_segnalazione(oggetto, tabella_markdown(cfg, risultati, nota, oggi))


if __name__ == "__main__":
    main()
