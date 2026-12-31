"""Bollettino prezzi ittici del giovedì, edizione completa o breve (IT ed EN).

    python strumenti/genera_newsletter.py --dati web/data --uscita web/newsletter --sito https://www.pesceinrete.com

Prepara solo le bozze. Per verificare una specifica uscita usare --edizione
AAAA-Wnn e una cartella temporanea. La spedizione rimane a WordPress, che
controlla data, file, liste e disiscrizione per destinatario.
"""

from __future__ import annotations

import argparse
import html
import json
import math
import re
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from urllib.parse import urlencode, urlsplit, urlunsplit

RADICE = Path(__file__).resolve().parents[1]
LOGO = "https://mcusercontent.com/ac32f7d24cb1831a3bbfe205e/images/736ecb30-f6e1-4e6a-a624-afcd91bd8519.png"
FONT = "https://raw.githubusercontent.com/google/fonts/b31870aff700ab7a1d74fa0c6887d95beb9e0037/ofl/manrope/Manrope%5Bwght%5D.ttf"
STILE = "font-family:Manrope,Arial,Helvetica,sans-serif;"
TABELLA = 'role="presentation" width="100%" border="0" cellpadding="0" cellspacing="0"'
NAVY, TEXT, MUTED, LINK = "#0C344D", "#203C4A", "#506875", "#006879"

T = {
    "it": {
        "titolo": "Prezzi ittici", "settimana": "Settimana", "rubrica": "Dati e mercati",
        "apertura": "Le maggiori variazioni settimanali",
        "sezione": "Prezzi e volumi", "scheda": "Apri scheda",
        "col": ("Settimana", "Anno", "Volume"),
        "intro": "Variazioni rispetto alla settimana precedente e a un anno fa. Volumi in tonnellate.",
        "stagione": ("Nella norma stagionale", "Sopra la norma stagionale", "Sotto la norma stagionale", "Storico limitato"),
        "pulsante": "Apri l’Osservatorio prezzi",
        "note": "Per il salmone, prezzo medio all’esportazione dalla Norvegia (SSB). Per le altre specie, valore medio dichiarato in dogana per kg importato in Italia da Paesi extra UE (EUMOFA). Le schede riportano fonti e metodo.",
        "piede": "Ricevi questa email perché hai scelto il bollettino prezzi ittici di Pesceinrete.",
        "revoca": "Annulla l’iscrizione", "radice": "dati-mercati",
    },
    "en": {
        "titolo": "Seafood prices", "settimana": "Week", "rubrica": "Market data",
        "apertura": "Biggest weekly price changes",
        "sezione": "Prices and volumes", "scheda": "View data",
        "col": ("Week", "Year", "Volume"),
        "intro": "Changes from the previous week and the same week last year. Volumes in tonnes.",
        "stagione": ("Within the seasonal range", "Above the seasonal range", "Below the seasonal range", "Limited history"),
        "pulsante": "Explore seafood prices",
        "note": "Salmon prices are average Norwegian export prices (SSB). Other prices are the average customs value per kg of Italian imports from outside the EU (EUMOFA). Each product page lists the sources and methodology.",
        "piede": "You received this email because you subscribed to Pesceinrete’s seafood price bulletin.",
        "revoca": "Unsubscribe", "radice": "market-data",
    },
}

SLUG_EN = {
    "salmone": "salmon", "orata": "sea-bream", "spigola": "sea-bass",
    "gambero": "shrimp", "polpo": "octopus", "calamaro": "squid",
    "seppia": "cuttlefish", "astice": "lobster", "pesce_spada": "swordfish",
}

# Una dicitura è riutilizzabile solo finché identifica la stessa serie.
MERCATI = {
    "ssb.laks.fersk.prezzo": ("Fresco o refrigerato · Esportazioni norvegesi", "Fresh or chilled · Norwegian exports"),
    "eumofa.it.import.orata.tr.settimanale": ("Fresca · Import dalla Turchia", "Fresh · Imports from Türkiye"),
    "eumofa.it.import.spigola.tr.settimanale": ("Fresca · Import dalla Turchia", "Fresh · Imports from Türkiye"),
    "eumofa.it.import.gambero.ec.settimanale": ("Congelato · Import dall’Ecuador", "Frozen · Imports from Ecuador"),
    "eumofa.it.import.polpo.ma.settimanale": ("Import dal Marocco", "Imports from Morocco"),
    "eumofa.it.import.calamaro.world.settimanale": ("Congelato · Import extra UE", "Frozen · Non-EU imports"),
    "eumofa.it.import.seppia.world.settimanale": ("Congelata · Import extra UE", "Frozen · Non-EU imports"),
    "eumofa.it.import.astice.world.settimanale": ("Vivo · Import extra UE", "Live · Non-EU imports"),
    "eumofa.it.import.pesce_spada.world.settimanale": ("Filetti e lombi freschi · Import extra UE", "Fresh fillets and loins · Non-EU imports"),
}


def url_scheda(sito, lingua, prodotto):
    base = f"{sito.rstrip('/')}/{T[lingua]['radice']}/"
    slug = SLUG_EN.get(prodotto) if lingua == "en" else prodotto.replace("_", "-")
    return base + slug + "/" if slug else base


def collega(url, settimana, lingua, posizione):
    parti = urlsplit(url)
    campagna = f"bollettino_prezzi_{settimana.lower().replace('-', '_')}_{lingua}"
    utm = urlencode(dict(utm_source="newsletter_pesceinrete", utm_medium="email",
                         utm_campaign=campagna, utm_content=posizione))
    return urlunsplit(parti._replace(query=utm))


def lunedi(chiave):
    if not re.fullmatch(r"[0-9]{4}-W[0-9]{2}", chiave):
        raise ValueError(f"Periodo non valido: {chiave}")
    return date.fromisocalendar(int(chiave[:4]), int(chiave[-2:]), 1)


def date_settimana(prodotto):
    inizio = lunedi(prodotto["ultimo_periodo"])
    fine = inizio + timedelta(days=6)
    if inizio.year != fine.year:
        if prodotto.get("lingua") == "en":
            return f"{inizio.day} December {inizio.year} – {fine.day} January {fine.year}"
        return f"{inizio.day} dicembre {inizio.year} – {fine.day} gennaio {fine.year}"
    data = prodotto.get("ultimo_periodo_esteso")
    return data.replace("-", "–") if data else prodotto["ultimo_periodo"]


def introduzione(prodotti, lingua):
    gruppi = {}
    for p in prodotti:
        gruppi.setdefault(p["ultimo_periodo"], []).append(p)
    if len(gruppi) == 1:
        return T[lingua]["intro"]
    # Se una settimana raccoglie la maggioranza delle specie, basta nominare
    # le altre. Le date provengono dalle schede, anche a cavallo di due anni.
    periodi = []
    for gruppo in sorted(gruppi.values(), key=len):
        if len(gruppo) > len(prodotti) / 2:
            specie = "altre specie" if lingua == "it" else "other species"
        else:
            specie = ", ".join(nome(p, lingua) for p in gruppo)
        periodi.append(f"{specie} ({date_settimana(gruppo[0])})")
    return " · ".join(periodi) + ". " + T[lingua]["intro"]


def periodo(prodotto, lingua):
    data = date_settimana(prodotto)
    n = prodotto.get("media_settimane")
    if n and n > 1:
        settimana = int(prodotto["ultimo_periodo"][6:])
        if prodotto.get("fonte_prezzo") == "eumofa" and settimana <= n:
            if lingua == "it":
                return (f"Prezzo medio ponderato sui volumi degli ultimi {n} periodi doganali, "
                        f"compreso quello accorpato di fine anno. Volume della sola settimana {settimana} ({data}).")
            return (f"The price is a volume-weighted average over the last {n} customs periods, including the combined "
                    f"year-end period. Volume covers week {settimana} only ({data}).")
        if lingua == "it":
            return (f"Prezzo medio ponderato sui volumi delle ultime {n} settimane. "
                    f"Volume della sola settimana {settimana} ({data}).")
        return (f"The price is a {n}-week volume-weighted moving average. "
                f"Volume covers week {settimana} only ({data}).")
    return data


def numero(v, d, lingua):
    if v is None:
        return "n.d." if lingua == "it" else "n/a"
    valore = Decimal(str(v)).quantize(Decimal(1).scaleb(-d), rounding=ROUND_HALF_UP)
    s = f"{valore:,.{d}f}"
    return s.replace(",", "@").replace(".", ",").replace("@", ".") if lingua == "it" else s


def arrotonda(v):
    return Decimal(str(v)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP) if v is not None else None


def segno(v, lingua):
    x = arrotonda(v)
    if x is None:
        return "—"
    return ("+" if x > 0 else ("−" if x < 0 else "")) + numero(abs(x), 1, lingua) + "%"


def nome(p, lingua):
    if lingua == "en" and p['id'] == 'orata' and p['nome'].lower() == 'gilt-head sea bream':
        return 'Gilthead sea bream'
    return p["nome"]


def fascia(p, lingua):
    stagione = p.get("stagionale") or {}
    n = stagione.get("percentile")
    i = 3 if n is None or not stagione.get("attendibile") else 1 if n >= 80 else 2 if n <= 20 else 0
    return T[lingua]["stagione"][i]


def evidenza(prodotti, settimana):
    # Il confronto in apertura riguarda soltanto la settimana del numero.
    candidati = [(p, arrotonda(p["variazioni"].get("settimana"))) for p in prodotti
                 if p["ultimo_periodo"] == settimana and p.get("prezzo_eur_kg") is not None]
    rialzi = [(p, v) for p, v in candidati if v is not None and v > 0]
    cali = [(p, v) for p, v in candidati if v is not None and v < 0]
    scelti = []
    if rialzi:
        scelti.append(max(rialzi, key=lambda x: x[1]))
    if cali:
        scelti.append(min(cali, key=lambda x: x[1]))
    return scelti


def testata(prodotti, lingua, settimana, sito):
    t = T[lingua]
    scelti = evidenza(prodotti, settimana)
    if not scelti:
        return "", t["intro"]
    preheader = " · ".join(f"{nome(p, lingua)} {segno(v, lingua)}" for p, v in scelti)
    celle = []
    for i, (p, v) in enumerate(scelti):
        colore = "#76E5CF" if v > 0 else "#FFB39E"
        url = collega(url_scheda(sito, lingua, p["id"]), settimana, lingua, "apertura_" + p["id"])
        bordo = "border-left:1px solid #406074;padding-left:17px" if i else "padding-right:10px"
        celle.append(f"""<td width="{100 // len(scelti)}%" valign="top" style="{bordo}">
<a style="display:block;text-decoration:none;color:#ffffff;{STILE}" href="{html.escape(url)}">
<span style="font-size:16px;line-height:23px;font-weight:700">{html.escape(nome(p, lingua))}</span><br>
<span class="move" style="font-size:32px;line-height:41px;font-weight:800;letter-spacing:-1px;color:{colore}">{segno(v, lingua)}</span></a>
</td>""")
    titolo = t["apertura"]
    if sum(p["ultimo_periodo"] == settimana for p in prodotti) == 1:
        titolo = "Variazione settimanale" if lingua == "it" else "Weekly price change"
    return f"""<div style="border-top:1px solid #406074;padding:14px 0 9px;margin-top:18px;font-size:14px;line-height:20px;color:#DBEAF3">{titolo}</div>
<table {TABELLA}><tr>{''.join(celle)}</tr></table>""", preheader


def statistiche(p, lingua):
    etichette = T[lingua]["col"]
    vol = p.get("volume_tonnellate")
    cifra = numero(vol, 0 if vol is not None and float(vol).is_integer() else 1, lingua)
    if vol == 0 and p.get("fonte_prezzo") == "eumofa":
        # La serie doganale ha peso positivo. La scheda arrotonda a 0,1 t.
        cifra = "meno di 0,1" if lingua == "it" else "under 0.1"
    valori = [segno(p["variazioni"].get(k), lingua) for k in ("settimana", "anno")]
    valori.append(cifra + (" t" if vol is not None else ""))
    celle = []
    for i, (label, valore) in enumerate(zip(etichette, valori)):
        colore = "#006D62" if valore.startswith("+") else "#AA3F2B" if valore.startswith("−") else NAVY
        bordo = 'border-left:1px solid #D4E5EA;' if i else ''
        celle.append(f"""<td width="{34 if i == 2 else 33}%" valign="top" align="center" style="{bordo}{STILE}padding:0 2px;color:{MUTED};font-size:12px;line-height:17px">
{label}<br><strong class="metric" style="font-size:16px;line-height:23px;letter-spacing:-.3px;color:{colore};font-weight:800">{valore}</strong></td>""")
    blocco = f"""<table {TABELLA} bgcolor="#EFF6F8" style="border-radius:8px;background:#EFF6F8"><tr>
<td style="padding:9px 0"><table {TABELLA}><tr>{''.join(celle)}</tr></table></td></tr></table>"""
    return blocco, " · ".join(f"{k} {v}" for k, v in zip(etichette, valori))


def scheda(p, lingua, settimana, sito):
    t = T[lingua]
    specie = nome(p, lingua)
    prezzo = numero(p.get("prezzo_eur_kg"), 2, lingua)
    prezzo_esteso = prezzo + " €/kg"
    serie = p.get("serie") or {}
    mercato = MERCATI.get(serie.get("id"), ("", ""))[int(lingua == "en")] or serie.get("mercato", "")
    dati, riga = statistiche(p, lingua)
    url = collega(url_scheda(sito, lingua, p["id"]), settimana, lingua, "scheda_" + p["id"])
    etichetta = fascia(p, lingua)
    periodo_breve = f'<br><strong style="color:{TEXT}">{html.escape(periodo(p, lingua))}</strong>'
    # Almeno 44 px di area attiva per ciascun collegamento alla scheda.
    blocco = f"""<tr><td class="pad" bgcolor="#ffffff" style="padding:0 24px;{STILE}">
<table {TABELLA}><tr><td style="padding:19px 0 4px;border-top:1px solid #D5E4E9">
<table {TABELLA}><tr>
<td valign="top" style="padding-right:7px;{STILE}"><h3 class="name" style="margin:0;color:{NAVY};font-size:20px;line-height:27px;font-weight:800;letter-spacing:-.55px">{html.escape(specie)}</h3></td>
<td align="right" valign="top" style="{STILE}white-space:nowrap;line-height:26px"><strong class="price" style="font-size:22px;color:{NAVY};font-weight:800;letter-spacing:-.7px">{prezzo}</strong> <span style="font-size:13px;font-weight:600;color:{MUTED}">€/kg</span></td>
</tr></table>
<div style="color:{MUTED};font-size:14px;line-height:20px;padding:3px 0 12px">{html.escape(mercato)}{periodo_breve}</div>
{dati}
<table {TABELLA}><tr>
<td style="padding:5px 8px 5px 0;{STILE}color:{MUTED};font-size:13px;line-height:18px">{etichetta}</td>
<td align="right" style="white-space:nowrap;{STILE}"><a aria-label="{t['scheda']} · {html.escape(specie)}" href="{html.escape(url)}" style="display:inline-block;font-size:14px;line-height:44px;text-decoration:none;color:{LINK};font-weight:800">{t['scheda']} &rarr;</a></td>
</tr></table></td></tr></table></td></tr>"""
    testo = [f"{specie} · {prezzo_esteso}", mercato, periodo(p, lingua), riga, etichetta, url]
    return blocco, "\n".join(filter(None, testo))

def periodo_accorpato(p):
    # EUMOFA, Metadata 1 §3.2. I giorni della 53 entrano nel primo
    # periodo doganale successivo. Non presentarlo come sette giorni.
    return p["id"] != "salmone" and p["ultimo_periodo"][-2:] in ("53", "01")


def seleziona(prodotti):
    riferimento = next(p for p in prodotti if p["id"] == "salmone")
    inizio = lunedi(riferimento["ultimo_periodo"])
    scarti = [(inizio - lunedi(p["ultimo_periodo"])).days // 7 for p in prodotti]
    if min(scarti) < 0:
        raise ValueError("Salmone precedente ai dati doganali")
    breve = max(scarti) >= 2
    attuali, rimandi = [], []
    for p, scarto in zip(prodotti, scarti):
        if (breve and scarto) or periodo_accorpato(p):
            rimandi.append(p)
        else:
            attuali.append(p)
    return attuali, rimandi


def archivio(rimandi, lingua, settimana, sito):
    """Conserva i link previsti da Newsletter senza riproporre prezzi datati."""
    it = lingua == "it"
    titolo = "Le altre specie nell’Osservatorio" if it else "Other species in the price tracker"
    if any(periodo_accorpato(p) for p in rimandi):
        nota = ("A cavallo dell’anno EUMOFA accorpa i dati doganali della settimana 53 e della prima settimana del nuovo anno. Le schede riportano le serie disponibili."
                if it else "At the turn of the year, EUMOFA combines customs data for week 53 with the first week of the new year. See the latest figures for each species below.")
    else:
        date = ", ".join(sorted({date_settimana(p) for p in rimandi}))
        nota = (f"Ultimi dati doganali completi per queste specie al momento dell’uscita ({date}). Le schede si aggiornano con le nuove rilevazioni EUMOFA."
                if it else f"The latest complete customs figures for these species cover {date}. The links below take you to the latest data as EUMOFA releases them.")
    celle, testi = [], [titolo, nota]
    for p in rimandi:
        label = nome(p, lingua)
        url = collega(url_scheda(sito, lingua, p["id"]), settimana, lingua, "scheda_" + p["id"])
        celle.append(f'<td width="50%" style="{STILE}padding:0 6px 0 0;border-top:1px solid #D5E4E9">'
                     f'<a style="display:block;padding:12px 0;line-height:20px;font-weight:700;font-size:14px;color:{LINK}" href="{html.escape(url)}">{html.escape(label)}</a></td>')
        testi.append(label + "\n" + url)
    if len(celle) % 2:
        celle.append("<td></td>")
    righe = "".join(f"<tr>{a}{b}</tr>" for a, b in zip(celle[::2], celle[1::2]))
    blocco = f"""<tr><td class="pad" style="{STILE}padding:12px 24px 20px">
<h2 style="margin:0;color:{NAVY};font-size:20px;line-height:26px">{titolo}</h2>
<p style="margin:6px 0 15px;color:{MUTED};font-size:14px;line-height:21px">{html.escape(nota)}</p>
<table {TABELLA}>{righe}</table></td></tr>"""
    return blocco, "\n\n".join(testi)


def componi(indice: dict, prodotti: list[dict], lingua: str, sito: str) -> tuple[str, str, str]:
    t = T[lingua]
    primo = next(p for p in prodotti if p["id"] == "salmone")
    settimana = primo["ultimo_periodo"]
    numero_settimana = settimana[6:]
    date = date_settimana(primo)
    attuali, rimandi = seleziona(prodotti)
    it = lingua == "it"
    intro = introduzione(attuali, lingua)
    if numero_settimana == "53":
        anno = int(settimana[:4]) - 1
        intro = (f"Per il salmone, confronto con la settimana precedente e con la settimana 52 del {anno}. Volumi in tonnellate."
                 if it else f"Salmon prices are compared with the previous week and week 52 of {anno}. Volumes in tonnes.")
        if len(attuali) > 1:
            intro += (" Le date delle altre specie sono indicate nelle singole schede." if it else
                      " Each of the other species has its own reference dates below.")
    # Evita confronti della seconda settimana con il periodo doganale accorpato.
    def base_accorpata(p):
        return (p["id"] != "salmone" and 2 <= int(p["ultimo_periodo"][-2:])
                <= 1 + (p.get("media_settimane") or 1))

    if any(base_accorpata(p) for p in attuali):
        attuali = [dict(p, variazioni={**p["variazioni"], "settimana": None})
                   if base_accorpata(p) else p for p in attuali]
        intro += (" Il trattino indica un confronto non disponibile o non omogeneo." if it else
                  " A dash indicates missing or non-comparable data.")
    numero_edizione = f"{t['settimana']} {numero_settimana}"
    variazione = segno(primo["variazioni"].get("settimana"), lingua)
    prezzo = numero(primo["prezzo_eur_kg"], 2, lingua)
    focus = f"{nome(primo, lingua)} {prezzo} €/kg" if it else f"{nome(primo, lingua)} €{prezzo}/kg"
    if variazione != "—":
        focus += f" ({variazione})"
    etichetta = ("Edizione breve" if it else "Brief update") if rimandi else ""
    oggetto = " · ".join(filter(None, (t["titolo"], numero_edizione, etichetta, focus)))
    if etichetta:
        numero_edizione += " · " + etichetta
    apertura, anteprima = testata(attuali, lingua, settimana, sito)
    coppie = [scheda(p, lingua, settimana, sito) for p in attuali]
    if rimandi:
        coppie.append(archivio(rimandi, lingua, settimana, sito))
    blocchi, testi = zip(*coppie)
    indice_url = collega(url_scheda(sito, lingua, ""), settimana, lingua, "osservatorio_pulsante")
    corpo = f"""<!doctype html>
<html lang="{lingua}"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="x-apple-disable-message-reformatting"><meta name="format-detection" content="telephone=no,date=no,address=no,email=no">
<title>{html.escape(oggetto)}</title>
<style>
@font-face{{font-family:Manrope;src:url('{FONT}') format('truetype');font-style:normal;font-weight:200 800;font-display:swap}}
body,table,td,a{{-webkit-text-size-adjust:100%;-ms-text-size-adjust:100%}}
table,td{{mso-table-lspace:0pt;mso-table-rspace:0pt}}
img{{border:0;outline:none;-ms-interpolation-mode:bicubic}}
a[x-apple-data-detectors]{{color:inherit!important;text-decoration:none!important}}
a:focus-visible{{outline:2px solid #1F8DCC;outline-offset:2px}}
@media only screen and (min-width:540px){{
.shell{{padding:24px 12px!important}}.pad{{padding-left:34px!important;padding-right:34px!important}}
.name{{font-size:22px!important}}.price{{font-size:25px!important}}.metric{{font-size:18px!important}}
.move{{font-size:36px!important;line-height:46px!important}}.ttl{{font-size:36px!important;line-height:44px!important}}
}}
@media only screen and (max-width:480px){{
.pad{{padding-left:18px!important;padding-right:18px!important}}
.logo{{width:135px!important;height:auto!important}}
.name{{font-size:18px!important;line-height:24px!important}}
}}
@media only screen and (max-width:359px){{
.pad{{padding-left:13px!important;padding-right:13px!important}}.name{{font-size:17px!important}}
.metric{{font-size:15px!important}}.price{{font-size:20px!important}}
.move{{font-size:28px!important}}.logo{{width:119px!important}}
}}
</style>
<!--[if mso]><style>body,table,td,a,h1,h2,h3,div,span,strong{{font-family:Arial,Helvetica,sans-serif!important}}</style><![endif]-->
</head>
<body style="padding:0;margin:0;background:#EAF1F4;color:{TEXT};{STILE}">
<div style="display:none;font-size:1px;color:#EAF1F4;line-height:1px;max-height:0;max-width:0;opacity:0;overflow:hidden;mso-hide:all">{html.escape(anteprima)}</div>
<table {TABELLA} bgcolor="#EAF1F4"><tr><td class="shell" align="center" style="padding:0">
<!--[if mso]><table role="presentation" width="620" align="center" border="0" cellpadding="0" cellspacing="0"><tr><td><![endif]-->
<table {TABELLA} bgcolor="#ffffff" align="center" style="max-width:620px;width:100%;background:#fff;text-align:left">
<tr><td class="pad" style="padding:15px 24px;border-top:4px solid #1F8DCC">
<table {TABELLA}><tr>
<td valign="middle"><img class="logo" width="148" alt="Pesceinrete" src="{LOGO}" style="display:block;width:148px;max-width:100%;height:auto;color:{NAVY};font-size:19px;font-weight:bold"></td>
<td align="right" valign="middle" style="{STILE}padding-left:8px;font-size:11px;line-height:16px;font-weight:800;letter-spacing:1.2px;text-transform:uppercase;color:{LINK}">{t['rubrica']}</td>
</tr></table></td></tr>
<tr><td class="pad" bgcolor="{NAVY}" style="background:{NAVY};padding:23px 24px;color:#ffffff;{STILE}">
<div style="font-size:12px;line-height:17px;font-weight:800;text-transform:uppercase;letter-spacing:1.8px;color:#88DBFA">{numero_edizione}</div>
<h1 class="ttl" style="margin:5px 0 3px;font-size:31px;line-height:38px;letter-spacing:-1px;font-weight:800;color:#ffffff">{t['titolo']}</h1>
<div style="font-size:15px;line-height:22px;color:#E2EFF4">{html.escape(date)}</div>
{apertura}
</td></tr>
<tr><td class="pad" style="{STILE}padding:21px 24px 17px">
<h2 style="margin:0 0 5px;color:{NAVY};font-size:22px;line-height:29px;font-weight:800;letter-spacing:-.6px">{t['sezione']}</h2>
<p style="margin:0;font-size:14px;line-height:21px;color:{MUTED}">{html.escape(intro)}</p></td></tr>
{''.join(blocchi)}
<tr><td class="pad" style="padding:6px 24px 24px;{STILE}">
<table {TABELLA}><tr><td align="center" style="background:{LINK};border-radius:8px" bgcolor="{LINK}">
<a href="{html.escape(indice_url)}" style="font-size:16px;line-height:22px;font-weight:800;color:#ffffff;text-decoration:none;display:block;padding:15px 9px;mso-padding-alt:14px 8px">{t['pulsante']} &rarr;</a></td></tr></table>
<p style="margin:18px 0 0;color:{MUTED};font-size:13px;line-height:20px">{t['note']}</p>
</td></tr>
<tr><td class="pad" align="left" bgcolor="#EFF6F8" style="{STILE}padding:20px 24px 11px;border-top:1px solid #D5E4E9;color:{MUTED};font-size:13px;line-height:20px">
{t['piede']}<br><a href="{{unsubscribe_url}}" style="display:inline-block;line-height:44px;color:{LINK};font-weight:bold;text-decoration:underline">{t['revoca']}</a></td></tr>
</table>
<!--[if mso]></td></tr></table><![endif]-->
</td></tr></table></body></html>"""
    semplice = "\n\n".join([oggetto, date, anteprima, intro, *testi,
                            t["pulsante"] + "\n" + indice_url, t["note"],
                            t["piede"] + "\n" + t["revoca"] + " · {unsubscribe_url}"])
    return oggetto, corpo, semplice


def verifica_scheda(p, voce, lingua):
    """Un ritardo non è un errore. Serie errate, incoerenti o di prova lo sono."""
    ident = voce["id"]
    salmone = ident == "salmone"
    def verifica(condizione, campo):
        if not condizione:
            raise ValueError(f"{lingua}/{ident}: {campo}")

    def positivo(x):
        return type(x) in (float, int) and math.isfinite(x) and x > 0

    verifica(p["id"] == ident and p["lingua"] == lingua and p["dimostrativo"] is False, "anagrafica")
    verifica(p["fonte_prezzo"] == ("ssb" if salmone else "eumofa")
             and p["serie"]["id"] == SERIE[ident], "fonte")
    verifica(p["media_settimane"] == (4 if ident == "seppia" else None), "media")
    for campo in ("ultimo_periodo", "prezzo_eur_kg", "media_settimane", "nome"):
        verifica(p[campo] == voce[campo], f"indice diverso per {campo}")
    inizio = lunedi(p["ultimo_periodo"])
    fine = inizio + timedelta(days=6)
    mesi = ("gennaio febbraio marzo aprile maggio giugno luglio agosto settembre ottobre novembre dicembre"
            if lingua == "it" else "January February March April May June July August September October November December").split()
    primo = str(inizio.day) if inizio.month == fine.month else f"{inizio.day} {mesi[inizio.month-1]} "
    separatore = "-" if inizio.month == fine.month else "- "
    verifica(p["ultimo_periodo_esteso"] == f"{primo}{separatore}{fine.day} {mesi[fine.month-1]} {fine.year}", "date")
    prezzo = p["prezzo_eur_kg"]
    vol = p["volume_tonnellate"]
    verifica(positivo(prezzo) and (positivo(vol) or
             (not salmone and type(vol) in (float, int) and vol == 0)), "prezzo o volume")
    stagione = p["stagionale"]
    pct = stagione["percentile"]
    verifica((pct is None or 0 <= pct <= 100) and pct == voce["percentile"]
             and stagione["attendibile"] == voce["stagionale_attendibile"], "stagionalità")
    righe = p["storico"]
    storico = {r["periodo"]: r["eur"] for r in righe}
    verifica(len(storico) == len(righe) and list(storico) == sorted(storico), "ordine o duplicati")
    ultima = righe[-1]
    verifica(ultima["periodo"] == p["ultimo_periodo"] and ultima["eur"] == prezzo
             and ultima["tonnellate"] == p["volume_tonnellate"], "storico")
    if salmone:
        verifica(positivo(p["cambio"]) and positivo(p["prezzo_origine"])
                 and p["cambio"] == ultima["cambio"] and p["prezzo_origine"] == ultima["origine"]
                 and math.isclose(prezzo, p["prezzo_origine"] / p["cambio"], rel_tol=1e-12), "cambio BCE")
    anno, numero_iso, _ = inizio.isocalendar()
    n = min(numero_iso, date(anno - 1, 12, 28).isocalendar().week)
    riferimenti = {"settimana": (inizio - timedelta(days=7)).strftime("%G-W%V"),
                   "anno": f"{anno-1}-W{n:02}"}
    for campo, periodo_base in riferimenti.items():
        delta = p["variazioni"][campo]
        verifica(voce["variazione_" + campo] == delta, "variazione indice")
        base = storico.get(periodo_base)
        if base is None:
            verifica(delta is None and not (salmone and campo == "settimana"), f"base {campo}")
        else:
            verifica(positivo(base) and delta is not None and math.isfinite(delta)
                     and math.isclose(delta, (prezzo-base)/base*100, rel_tol=1e-10, abs_tol=1e-9),
                     f"variazione {campo}")


SERIE = {("salmone" if k.startswith("ssb.") else k.split(".")[3]): k for k in MERCATI}


def esegui(cartella_dati: str, uscita: str, sito: str, edizione: str | None = None) -> int:
    dati = Path(cartella_dati)
    bozze, firme = {}, {}
    for lingua, suffisso in (("it", ""), ("en", ".en")):
        indice = json.loads((dati / f"mercati{suffisso}.json").read_text(encoding="utf-8"))
        voci = {v["id"]: v for v in indice["prodotti"]}
        if (len(indice["prodotti"]) != len(SLUG_EN) or voci.keys() != SLUG_EN.keys()
                or indice["lingua"] != lingua or indice["stato"] != "in linea"):
            raise ValueError(f"Indice {lingua} incompleto, di prova o non conforme")
        prodotti = []
        for ident in SLUG_EN:
            f = dati / "prodotti" / f"{ident}{suffisso}.json"
            p = json.loads(f.read_text(encoding="utf-8"))
            verifica_scheda(p, voci[ident], lingua)
            firma = [p[k] for k in ("ultimo_periodo", "prezzo_eur_kg", "volume_tonnellate",
                                     "variazioni", "storico", "media_settimane")]
            firma.extend((p["stagionale"]["percentile"], p["stagionale"]["attendibile"]))
            if firme.setdefault(ident, firma) != firma:
                raise ValueError(f"Dati IT/EN discordanti per {ident}")
            prodotti.append(p)
        settimana = prodotti[0]["ultimo_periodo"]
        if edizione is not None and settimana != edizione:
            raise ValueError(f"Attesa {edizione}, salmone alla {settimana}")
        if max(p["ultimo_periodo"] for p in prodotti) > settimana:
            if edizione is not None:
                raise ValueError("Periodo successivo all’edizione")
            print("In attesa del salmone, nessuna nuova bozza")
            return 0
        oggetto, corpo, semplice = componi(indice, prodotti, lingua, sito.rstrip("/"))
        for ext, contenuto in (("html", corpo), ("txt", semplice), ("oggetto.txt", oggetto)):
            bozze[f"{settimana}{suffisso}.{ext}"] = contenuto
        print(f"[{lingua}] {oggetto}")
    # Non scrivere neppure la prima lingua finché non sono valide entrambe.
    out = Path(uscita)
    out.mkdir(parents=True, exist_ok=True)
    for nome_file, contenuto in bozze.items():
        (out / nome_file).write_text(contenuto, encoding="utf-8")
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dati", default=str(RADICE / "web/data"))
    parser.add_argument("--uscita", default=str(RADICE / "web/newsletter"))
    parser.add_argument("--sito", default="https://www.pesceinrete.com")
    parser.add_argument("--edizione", help="Controllo prima dell'invio: richiede la settimana ISO indicata")
    a = parser.parse_args()
    raise SystemExit(esegui(a.dati, a.uscita, a.sito, a.edizione))
