"""Verifiche bilingui del percorso dalle osservazioni alla newsletter."""

import pytest

from config.prodotti import per_id
from core import bollettino, redazione
from core.store import Archivio, Osservazione
from costruisci_dati_sito import componi_prodotto
from strumenti.genera_newsletter import introduzione, periodo, statistiche


@pytest.mark.parametrize("lingua", ["it", "en"])
@pytest.mark.parametrize("specie,delta,atteso", [
    ("calamaro", -0.546274, "−0.5%"),
    ("astice", -7.345482, "−7.3%"),
])
def test_arrotondamento_unico(tmp_path, lingua, specie, delta, atteso):
    scheda = per_id(specie)
    serie = scheda["prezzo"]["serie"]
    archivio = Archivio(tmp_path / "test.sqlite")
    try:
        archivio.registra_serie(id=serie, prodotto=specie, mercato="Italia", fase="Import",
                                indicatore="Valore unitario", unita="EUR/kg", valuta="EUR",
                                frequenza="settimanale", fonte="EUMOFA")
        archivio.carica(serie, [
            Osservazione("2025-W49", 10, 5),
            Osservazione("2026-W48", 10, 6),
            Osservazione("2026-W49", 10 * (1 + delta / 100), 7),
        ])
        prodotto, _, _ = componi_prodotto(archivio, scheda, False, lingua)
        assert prodotto["variazioni"]["anno"] == pytest.approx(delta)
        if lingua == "it":
            atteso = atteso.replace(".", ",")
        for corpo in statistiche(prodotto, lingua):
            assert atteso in corpo
    finally:
        archivio.db.close()


@pytest.mark.parametrize("lingua", ["it", "en"])
def test_periodi_diversi_e_media_ponderata(lingua):
    a = {"id": "salmone", "nome": "Salmone" if lingua == "it" else "Salmon",
         "ultimo_periodo": "2026-W50"}
    b = {"id": "seppia", "nome": "Seppia" if lingua == "it" else "Cuttlefish",
         "ultimo_periodo": "2026-W49", "media_settimane": 4}
    nota = introduzione([a, b], lingua)
    assert "2026-W50" in nota and "2026-W49" in nota
    testo = periodo(b, lingua)
    assert ("ponderato" if lingua == "it" else "volume-weighted") in testo
    assert ("sola settimana 49" if lingua == "it" else "week 49 only") in testo


@pytest.mark.parametrize("lingua", ["it", "en"])
def test_revisione_di_una_sola_settimana(lingua):
    b = bollettino.Bollettino("2026-W49", lingua)
    bollettino._regola_revisioni(b, [{"periodo": "2026-W45"}] * 2)
    assert len(b.voci) == 1
    assert ("una settimana" if lingua == "it" else "one week") in b.voci[0].titolo
    assert b.voci[0].testo.count("2026-W45") == 1


def test_provenienza_in_inglese():
    assert redazione._from_country("United States") == "from the United States"
    assert redazione._from_country("Canada") == "from Canada"
