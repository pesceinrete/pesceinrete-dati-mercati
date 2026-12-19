"""Bollettino prezzi ittici del giovedì, modello mobile v2 (IT ed EN).

    python strumenti/genera_newsletter.py --dati web/data --uscita web/newsletter --sito https://www.pesceinrete.com

Prepara HTML, testo semplice e oggetto. L'invio resta manuale, una lista per
lingua. Newsletter di WordPress sostituisce {unsubscribe_url} per destinatario.
"""

from __future__ import annotations

import argparse
import html
import json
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
    "ssb.laks.fersk.prezzo": ("Fresco · Esportazioni norvegesi", "Fresh · Norwegian exports"),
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


def date_settimana(prodotto):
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
    return f"""<div style="border-top:1px solid #406074;padding:14px 0 9px;margin-top:18px;font-size:14px;line-height:20px;color:#DBEAF3">{t['apertura']}</div>
<table {TABELLA}><tr>{''.join(celle)}</tr></table>""", preheader


def statistiche(p, lingua):
    etichette = T[lingua]["col"]
    vol = p.get("volume_tonnellate")
    cifra = numero(vol, 0 if vol is not None and float(vol).is_integer() else 1, lingua)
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
    periodo_breve = ""
    if p["ultimo_periodo"] != settimana or (p.get("media_settimane") or 1) > 1:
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

def componi(indice: dict, prodotti: list[dict], lingua: str, sito: str) -> tuple[str, str, str]:
    t = T[lingua]
    primo = max(prodotti, key=lambda p: p['ultimo_periodo'])
    settimana = primo["ultimo_periodo"]
    numero_settimana = settimana[6:]
    date = date_settimana(primo)
    intro = introduzione(prodotti, lingua)
    numero_edizione = f"{t['settimana']} {numero_settimana}"
    oggetto = f"{t['titolo']} · {numero_edizione} · {nome(primo, lingua)} {numero(primo['prezzo_eur_kg'], 2, lingua)} €/kg ({segno(primo['variazioni'].get('settimana'), lingua)})"
    apertura, anteprima = testata(prodotti, lingua, settimana, sito)
    blocchi, testi = zip(*(scheda(p, lingua, settimana, sito) for p in prodotti))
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


def esegui(cartella_dati: str, uscita: str, sito: str) -> int:
    dati = Path(cartella_dati)
    out = Path(uscita)
    out.mkdir(parents=True, exist_ok=True)
    for lingua, suffisso in (("it", ""), ("en", ".en")):
        indice = json.loads((dati / f"mercati{suffisso}.json").read_text(encoding="utf-8"))
        prodotti = []
        for voce in indice["prodotti"]:
            f = dati / "prodotti" / f"{voce['id']}{suffisso}.json"
            if f.exists():
                prodotti.append(json.loads(f.read_text(encoding="utf-8")))
        if not prodotti:
            continue
        oggetto, corpo, semplice = componi(indice, prodotti, lingua, sito.rstrip("/"))
        settimana = max(p["ultimo_periodo"] for p in prodotti)
        (out / f"{settimana}{suffisso}.html").write_text(corpo, encoding="utf-8")
        (out / f"{settimana}{suffisso}.txt").write_text(semplice, encoding="utf-8")
        (out / f"{settimana}{suffisso}.oggetto.txt").write_text(oggetto, encoding="utf-8")
        print(f"[{lingua}] {oggetto}")
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dati", default=str(RADICE / "web/data"))
    parser.add_argument("--uscita", default=str(RADICE / "web/newsletter"))
    parser.add_argument("--sito", default="https://www.pesceinrete.com")
    a = parser.parse_args()
    raise SystemExit(esegui(a.dati, a.uscita, a.sito))
