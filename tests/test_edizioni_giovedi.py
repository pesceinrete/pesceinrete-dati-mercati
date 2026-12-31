"""Prove isolate del bollettino. Nessun accesso di rete o invio."""
import json
from datetime import date, timedelta
from html import unescape
import re

import pytest

from costruisci_dati_sito import periodo_esteso
from strumenti import genera_newsletter as g

SITO = "https://www.pesceinrete.com"
NOMI = {
    "it": ["Salmone atlantico", "Orata", "Spigola", "Gambero", "Polpo", "Calamaro", "Seppia", "Astice", "Pesce spada"],
    "en": ["Atlantic salmon", "Gilthead sea bream", "Sea bass", "Shrimp", "Octopus", "Squid", "Cuttlefish", "Lobster", "Swordfish"],
}


def scrivi(dati, ssb, eumofa, mensili=True):
    (dati / "prodotti").mkdir(parents=True, exist_ok=True)
    for lingua, suffisso in [("it", ""), ("en", ".en")]:
        indice = {"lingua": lingua, "stato": "in linea", "prodotti": []}
        for i, ident in enumerate(g.SLUG_EN):
            w = ssb if i == 0 else eumofa
            lun = g.lunedi(w)
            anno, num, _ = lun.isocalendar()
            base = f"{anno-1}-W{min(num, date(anno-1,12,28).isocalendar().week):02d}"
            prezzo = 9 if i == 0 else 12 + i
            vol = 15344 if i == 0 else 100 + i
            origine = prezzo * 10 if i == 0 else prezzo
            cambio = 10 if i == 0 else None
            valori = {"settimana": (prezzo-8)/8*100, "anno": (prezzo-10)/10*100}
            voce = dict(id=ident, nome=NOMI[lingua][i], ultimo_periodo=w, prezzo_eur_kg=prezzo,
                        media_settimane=4 if ident == "seppia" else None)
            p = dict(voce, lingua=lingua, dimostrativo=False, serie={"id": g.SERIE[ident]},
                     stagionale={"percentile": 70, "attendibile": True},
                     fonte_prezzo="eumofa" if i else "ssb", ultimo_periodo_esteso=periodo_esteso(w, lingua),
                     prezzo_origine=origine, cambio=cambio, volume_tonnellate=vol, variazioni=valori,
                     storico=[{"periodo": base, "eur": 10},
                              {"periodo": (lun - timedelta(days=7)).strftime("%G-W%V"), "eur": 8,
                               "tonnellate": 27430 if i == 0 else 90},
                              {"periodo": w, "eur": prezzo, "tonnellate": vol, "origine": origine, "cambio": cambio}])
            if mensili:
                p["flussi"] = {"ultimo_mese": "2026-09"}
                indice["diario"] = [{"fonte": "Comext", "esito": "errore"}]
            (dati / "prodotti" / f"{ident}{suffisso}.json").write_text(json.dumps(p))
            indice["prodotti"].append(dict(voce, percentile=70, stagionale_attendibile=True,
                                           variazione_settimana=valori["settimana"], variazione_anno=valori["anno"]))
        (dati / f"mercati{suffisso}.json").write_text(json.dumps(indice))


def senza_tag(frammento):
    return " ".join(unescape(re.sub(r"<[^>]*>", "", frammento)).split())


def aperture(html, txt):
    """Escludi oggetto, anteprima nascosta e schede dai controlli sulla sintesi."""
    visibile = html.split("<body", 1)[1].split("</div>", 1)[1].split("<h3", 1)[0]
    prima_scheda = re.split(r"\n(?:Salmone atlantico|Atlantic salmon) · ", txt, maxsplit=1)
    assert len(prima_scheda) == 2
    return senza_tag(visibile), prima_scheda[0].split("\n", 1)[1]


@pytest.mark.parametrize("ssb,eumofa,n", [
    ("2026-W50", "2026-W50", 9), ("2026-W51", "2026-W50", 9),
    ("2026-W52", "2026-W50", 1), ("2026-W53", "2026-W52", 9),
    ("2026-W53", "2026-W53", 1), ("2026-W53", "2026-W51", 1),
    ("2026-W53", "2026-W50", 1), ("2027-W01", "2026-W52", 1),
    ("2027-W01", "2027-W01", 1), ("2027-W02", "2027-W02", 9),
    ("2027-W12", "2027-W11", 9), ("2027-W13", "2027-W11", 1)])
def test_bollettini(tmp_path, ssb, eumofa, n):
    dati = tmp_path / "input"
    prove = []
    for mensili in (True, False):
        out = tmp_path / str(mensili)
        scrivi(dati, ssb, eumofa, mensili)
        assert g.esegui(dati, out, SITO, ssb) == 0
        prove.append({p.name: p.read_bytes() for p in out.iterdir()})
        assert len(prove[-1]) == 6
        for suff, lingua in [("", "it"), (".en", "en")]:
            titolo, html, txt = [(out / f"{ssb}{suff}.{e}").read_text() for e in ("oggetto.txt", "html", "txt")]
            it = lingua == "it"
            atteso = (f"Prezzi ittici | Salmone a 9,00 €/kg (+12,5%) · Settimana {ssb[-2:]}" if it else
                      f"Seafood prices | Atlantic salmon €9.00/kg (+12.5%) · Week {ssb[-2:]}")
            assert titolo == atteso
            etichetta = "Edizione breve" if it else "Brief update"
            anteprima = re.search(r'<body[^>]*>\s*<div[^>]*display:none[^>]*>(.*?)</div>', html, re.S)
            assert anteprima and (etichetta in anteprima[1]) == (n == 1)
            assert (etichetta in html[anteprima.end():]) == (n == 1)
            assert (etichetta in txt) == (n == 1)
            assert html.count('class="price"') == n
            assert len(titolo.encode()) < 230 and txt.startswith(titolo + "\n")
            assert f"<title>{titolo}</title>" in html and f'<html lang="{lingua}">' in html
            assert html.count("{unsubscribe_url}") == txt.count("{unsubscribe_url}") == 1
            url = re.findall(r'https://\S+', txt)
            assert len(url) == len(set(url)) == 10
            assert all(u in unescape(html) and ssb.lower().replace("-","_")+"_"+lingua in u for u in url)
            assert all(txt.count(f"utm_content=scheda_{ident}\n") == 1 for ident in g.SLUG_EN)
            prezzo = "9,00 €/kg" if it else "€9.00/kg"
            testata = senza_tag(html.split("</h1>", 1)[1].split("<h2", 1)[0])
            assert prezzo.replace(" ", "") in testata.replace(" ", "")
            assert ("+12,5%" if it else "+12.5%") in testata
            schede = senza_tag(html.split("<h3", 1)[1])
            assert prezzo.replace(" ", "") in schede.replace(" ", "")
            assert prezzo in txt.split("\n", 1)[1]
            for label in (("Var. settimanale", "Var. annuale", "Volume") if it else
                          ("Weekly change", "Annual change", "Volume")):
                assert label in schede and label in txt
            if it:
                assert "Prezzo nella norma stagionale" in schede and "Prezzo nella norma stagionale" in txt
            assert ("13,00" in txt or "13.00" in txt) == (n == 9)
            if n == 9:
                assert ("ponderato" if lingua=="it" else "volume-weighted") in txt
                if not it:
                    assert "Italian imports" in schede.split("Explore seafood prices")[0]
                    assert "€13.00/kg" in schede and "€13.00/kg" in txt
            else:
                for sintesi in aperture(html, txt):
                    assert ("44,1%" if it else "44.1%") in sintesi
                    assert ("15.344" if it else "15,344") in sintesi
                    assert ("27.430" if it else "27,430") in sintesi
            if ssb == "2026-W53":
                assert ("28 dicembre 2026 – 3 gennaio 2027" if lingua=="it" else
                        "28 December 2026 – 3 January 2027") in txt
            if eumofa == "2027-W02":
                assert ("Var. settimanale n.d." if it else "Weekly change n/a") in txt
                # Otto confronti non omogenei più la legenda, in entrambi i formati.
                for corpo in (txt, senza_tag(html)):
                    assert corpo.lower().count("n.d." if it else "n/a") >= 9
    assert prove[0] == prove[1]


def prodotti_prova(dati, lingua):
    suff = ".en" if lingua == "en" else ""
    return [json.loads((dati / "prodotti" / f"{ident}{suff}.json").read_text()) for ident in g.SLUG_EN]


@pytest.mark.parametrize("lingua", ["it", "en"])
def test_sintesi_mercati_distinti(tmp_path, lingua):
    """Mai confondere il salmone, le medie mobili e gli import settimanali."""
    scrivi(tmp_path, "2026-W51", "2026-W50")
    prodotti = prodotti_prova(tmp_path, lingua)
    for p in prodotti[1:]:
        delta = {"astice": 7.4, "calamaro": -6.7, "seppia": 38.1}.get(p["id"], 0.1)
        p["variazioni"]["settimana"] = delta
        p["storico"][-2]["eur"] = p["prezzo_eur_kg"] / (1 + delta / 100)
    _, html, txt = g.componi({}, prodotti, lingua, SITO)
    for sintesi in aperture(html, txt):
        it = lingua == "it"
        assert ("importazioni italiane" if it else "italian imports") in sintesi.lower()
        assert ("7–13 dicembre" if it else "7–13 December") in sintesi
        assert ("astice vivo" if it else "live lobster") in sintesi.lower()
        assert ("calamaro congelato" if it else "frozen squid") in sintesi.lower()
        assert ("7,4%" if it else "7.4%") in sintesi
        assert ("6,7%" if it else "6.7%") in sintesi
        assert ("38,1%" if it else "38.1%") not in sintesi


@pytest.mark.parametrize("lingua", ["it", "en"])
@pytest.mark.parametrize("volume", [0, None])
def test_breve_volume_precedente_non_utilizzabile(tmp_path, lingua, volume):
    scrivi(tmp_path, "2026-W52", "2026-W50")
    prodotti = prodotti_prova(tmp_path, lingua)
    storico = prodotti[0]["storico"]
    storico[0]["tonnellate"] = 27430  # Un volume annuale non può sostituire quello settimanale.
    storico[-2]["tonnellate"] = volume
    _, html, txt = g.componi({}, prodotti, lingua, SITO)
    for sintesi in aperture(html, txt):
        assert ("44,1%" if lingua == "it" else "44.1%") not in sintesi
        assert ("27.430" if lingua == "it" else "27,430") not in sintesi
        assert not re.search(r"\b(nan|inf|none)\b", sintesi.lower())


@pytest.mark.parametrize("lingua", ["it", "en"])
def test_legenda_senza_confronto_annuale(tmp_path, lingua):
    scrivi(tmp_path, "2026-W51", "2026-W50")
    prodotti = prodotti_prova(tmp_path, lingua)
    polpo = next(p for p in prodotti if p["id"] == "polpo")
    polpo["variazioni"]["anno"] = None
    del polpo["storico"][0]
    _, html, txt = g.componi({}, prodotti, lingua, SITO)
    assert ("Var. annuale n.d." if lingua == "it" else "Annual change n/a") in txt
    for corpo in (txt, senza_tag(html)):
        assert corpo.lower().count("n.d." if lingua == "it" else "n/a") >= 2


@pytest.mark.parametrize("errore", ["anno","demo","cambio","manca","incoerente","prezzo","volume","serie",
                                    "data","lista","ordine","futuro","vecchio","variazione","lingua","stagione"])
def test_stop_senza_scrittura(tmp_path, errore):
    dati, out = tmp_path / "input", tmp_path / "output"
    scrivi(dati, "2026-W52", "2026-W53" if errore=="futuro" else "2026-W50")
    file = dati / "prodotti/salmone.en.json"
    p = json.loads(file.read_text())
    indice = dati / "mercati.en.json"
    i = json.loads(indice.read_text())
    if errore == "anno": p["ultimo_periodo"] = "2025-W53"
    if errore == "demo": p["dimostrativo"] = True
    if errore == "cambio": p["cambio"] = 0
    if errore == "incoerente": p["volume_tonnellate"] = p["storico"][-1]["tonnellate"] = 90
    if errore == "prezzo": p["prezzo_eur_kg"] = float("nan")
    if errore == "volume": p["volume_tonnellate"] = -1
    if errore == "serie": p["serie"]["id"] = g.SERIE["orata"]
    if errore == "data": p["ultimo_periodo_esteso"] = "21-27 December 2024"
    if errore == "lista": i["prodotti"].pop()
    if errore == "ordine": p["storico"].reverse()
    if errore == "lingua": p["lingua"] = "it"
    if errore == "stagione": p["stagionale"]["percentile"] = i["prodotti"][0]["percentile"] = 93
    if errore == "variazione": p["variazioni"]["settimana"] = i["prodotti"][0]["variazione_settimana"] = 199
    file.write_text(json.dumps(p))
    indice.write_text(json.dumps(i))
    if errore == "manca": file.unlink()
    with pytest.raises((ValueError, FileNotFoundError)):
        g.esegui(dati, out, SITO, "2026-W53" if errore=="vecchio" else "2026-W52")
    assert not out.exists()


def test_calendario():
    assert (date(2027, 1, 7) - timedelta(days=7)).strftime("%G-W%V") == "2026-W53"
    assert (date(2027, 1, 14) - timedelta(days=7)).strftime("%G-W%V") == "2027-W01"
    with pytest.raises(ValueError):
        g.lunedi("2025-W53")


@pytest.mark.parametrize("lingua,atteso", [("it", "meno di 0,1 t"), ("en", "under 0.1 t")])
def test_peso_doganale_arrotondato(lingua, atteso):
    p = dict(fonte_prezzo="eumofa", volume_tonnellate=0.0, variazioni={})
    assert all(atteso in t for t in g.statistiche(p, lingua))


def test_ritardo_misto():
    dati = [dict(id=k, ultimo_periodo=w) for k, w in
            zip(["salmone", "orata", "spigola", "polpo"], ["2026-W52", "2026-W52", "2026-W51", "2026-W50"])]
    attuali, rimandi = g.seleziona(dati)
    assert attuali == dati[:2] and rimandi == dati[2:]
