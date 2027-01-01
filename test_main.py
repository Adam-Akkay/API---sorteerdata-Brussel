"""Tests voor de Sorteerhulp. Er gaat nooit een echte aanvraag naar Groq."""

import json
import os

# Dit moet vóór "import main" staan: een bestaande variabele wordt niet
# overschreven door .env, dus de tests gebruiken nooit de echte sleutel.
os.environ["GROQ_API_KEY"] = "nepsleutel-voor-tests"
os.environ["GROQ_MODEL"] = "test-model"
os.environ.pop("RENDER", None)

import httpx
import pytest
from fastapi.testclient import TestClient

import main

client = TestClient(main.app)


class NepGroq:
    """Doet alsof het Groq is en onthoudt welke aanvragen er kwamen."""

    def __init__(self):
        self.aanvragen = []
        self.inhoud = json.dumps({"product": main.GEEN_MATCH})
        self.status = 200
        self.fout = None

    def kiest(self, naam):
        self.inhoud = json.dumps({"product": naam})

    def post(self, url, **opties):
        self.aanvragen.append(opties)
        if self.fout:
            raise self.fout
        return httpx.Response(
            self.status,
            json={"choices": [{"message": {"content": self.inhoud}}]},
            request=httpx.Request("POST", url),
        )


@pytest.fixture(autouse=True)
def groq(monkeypatch):
    """Zet voor elke test de tellers op nul en vervang Groq door NepGroq."""
    main.aanvragen_per_ip.clear()
    main.ai_teller.update(dag="", aantal=0)
    nep = NepGroq()
    monkeypatch.setattr(main.httpx, "post", nep.post)
    return nep


def sorteer(product, **opties):
    return client.post("/sorteer", json={"product": product}, **opties)


# --- Directe match ---------------------------------------------------------


def test_directe_match_op_naam(groq):
    reactie = sorteer("vettige pizzadoos")
    assert reactie.status_code == 200
    data = reactie.json()
    assert set(data) == {
        "gevonden", "product", "bestemming", "instructie", "voorwaarden",
        "alternatieven", "fractie", "betalend", "basis", "methode", "bron",
    }
    assert data["gevonden"] is True
    assert data["product"] == "vettige pizzadoos"
    assert data["bestemming"]["naam"] == "Witte zak (restafval)"
    assert data["basis"] == "afgeleid"
    assert data["betalend"] is False
    assert data["methode"] == "direct"
    assert groq.aanvragen == []  # de AI was niet nodig


def test_directe_match_op_synoniem_met_hoofdletters_en_spaties(groq):
    data = sorteer("  GYPROC ").json()
    assert data["product"] == "gipsplaat"
    assert data["fractie"] == "Gipsplaten"
    assert data["betalend"] is True
    assert groq.aanvragen == []


def test_alternatieven_krijgen_een_leesbare_naam():
    data = sorteer("batterij").json()
    assert [a["naam"] for a in data["alternatieven"]] == ["Recypark"]


def test_elk_product_en_synoniem_geeft_een_geldig_antwoord():
    for term, product in main.OP_ZOEKTERM.items():
        antwoord = main.maak_antwoord(product, "direct")
        assert antwoord.gevonden and antwoord.product == product["naam"], term


# --- AI-match --------------------------------------------------------------


def test_ai_match_gebruikt_regel_uit_json(groq):
    groq.kiest("vettige pizzadoos")
    data = sorteer("greasy pizza box").json()
    assert data["gevonden"] is True
    assert data["methode"] == "ai"
    assert data["instructie"] == main.OP_NAAM["vettige pizzadoos"]["instructie"]

    verzonden = groq.aanvragen[0]
    assert verzonden["json"]["model"] == "test-model"
    assert verzonden["json"]["messages"][1]["content"] == "greasy pizza box"
    assert verzonden["timeout"] == main.GROQ_TIMEOUT


def test_geen_match(groq):
    data = sorteer("ruimteschip").json()
    assert data["gevonden"] is False
    assert data["product"] is None
    assert data["bestemming"] is None
    assert data["bron"] == "https://arp-gan.be/nl/sortering"


@pytest.mark.parametrize("verzinsel", ["magische doos", "Gooi het in de gele zak", "", 42, None])
def test_verzonnen_ai_antwoord_wordt_geweigerd(groq, verzinsel):
    groq.kiest(verzinsel)
    reactie = sorteer("iets vreemds")
    assert reactie.status_code == 200
    data = reactie.json()
    assert data["gevonden"] is False
    assert data["product"] is None
    assert data["instructie"] is None


# --- Foute invoer ----------------------------------------------------------


@pytest.mark.parametrize("product", ["", "   ", "a", " a ", "x" * 201, None, 123, ["fles"]])
def test_foute_invoer(groq, product):
    reactie = sorteer(product)
    assert reactie.status_code == 422
    assert "2 tot 200 tekens" in reactie.json()["detail"]
    assert groq.aanvragen == []


def test_ontbrekend_veld_en_kapotte_json():
    assert client.post("/sorteer", json={}).status_code == 422
    assert client.post("/sorteer", content="{kapot").status_code == 422


@pytest.mark.parametrize("product", ["tv", "x" * 200])
def test_grenzen_van_de_lengte_zijn_toegelaten(product):
    assert sorteer(product).status_code == 200


# --- Limieten --------------------------------------------------------------


def test_rate_limiting():
    for _ in range(10):
        assert sorteer("batterij").status_code == 200
    reactie = sorteer("batterij")
    assert reactie.status_code == 429
    assert reactie.headers["Retry-After"] == "60"
    assert client.get("/health").status_code == 200  # telt niet mee


def test_rate_limit_stopt_na_een_minuut():
    for _ in range(10):
        sorteer("batterij")
    for tijden in main.aanvragen_per_ip.values():
        for i in range(len(tijden)):
            tijden[i] -= 61  # doe alsof er 61 seconden voorbij zijn
    assert sorteer("batterij").status_code == 200


def test_ook_foute_invoer_telt_mee():
    for _ in range(10):
        sorteer("")
    assert sorteer("batterij").status_code == 429


def test_op_render_heeft_elke_bezoeker_een_eigen_limiet(monkeypatch):
    monkeypatch.setenv("RENDER", "true")
    for _ in range(10):
        sorteer("batterij", headers={"CF-Connecting-IP": "203.0.113.1"})
    assert sorteer("batterij", headers={"CF-Connecting-IP": "203.0.113.1"}).status_code == 429
    assert sorteer("batterij", headers={"CF-Connecting-IP": "203.0.113.2"}).status_code == 200


def test_valse_headers_omzeilen_de_limiet_niet(monkeypatch):
    # Lokaal tellen beide headers niet.
    for i in range(10):
        kop = {"CF-Connecting-IP": f"203.0.113.{i}", "X-Forwarded-For": f"198.51.100.{i}"}
        sorteer("batterij", headers=kop)
    assert sorteer("batterij", headers={"CF-Connecting-IP": "203.0.113.99"}).status_code == 429

    # Op Render telt X-Forwarded-For niet.
    main.aanvragen_per_ip.clear()
    monkeypatch.setenv("RENDER", "true")
    codes = [
        sorteer(
            "batterij",
            headers={"CF-Connecting-IP": "203.0.113.1", "X-Forwarded-For": f"198.51.100.{i}"},
        ).status_code
        for i in range(11)
    ]
    assert codes == [200] * 10 + [429]


def test_daglimiet_voor_ai(groq):
    for _ in range(main.MAX_AI_PER_DAG):
        main.vraag_ai("onbekend ding")
    reactie = sorteer("onbekend ding")
    assert reactie.status_code == 503
    assert "daglimiet" in reactie.json()["detail"]
    assert len(groq.aanvragen) == 80
    assert sorteer("batterij").status_code == 200  # direct zoeken blijft werken

    main.ai_teller["dag"] = "2000-01-01"  # een nieuwe dag begint opnieuw bij nul
    assert sorteer("onbekend ding").status_code == 200


# --- Storingen bij de AI ---------------------------------------------------


@pytest.mark.parametrize(
    "storing",
    [
        {"fout": httpx.ReadTimeout("geheim detail")},
        {"fout": httpx.ConnectError("geheim detail")},
        {"status": 401},
        {"status": 429},
        {"status": 500},
        {"inhoud": "geen json"},
        {"inhoud": None},
        {"inhoud": "[]"},
    ],
)
def test_ai_storing_geeft_nette_503(groq, storing):
    for naam, waarde in storing.items():
        setattr(groq, naam, waarde)
    reactie = sorteer("onbekend ding")
    assert reactie.status_code == 503
    assert list(reactie.json()) == ["detail"]
    for geheim in ("geheim detail", "nepsleutel", "groq", "Traceback"):
        assert geheim not in reactie.text


def test_zonder_sleutel_werkt_direct_zoeken_nog(monkeypatch, groq):
    monkeypatch.delenv("GROQ_API_KEY")
    assert sorteer("batterij").status_code == 200
    assert sorteer("onbekend ding").status_code == 503
    assert groq.aanvragen == []


# --- Andere endpoints ------------------------------------------------------


def test_andere_endpoints():
    assert client.get("/health").json() == {"status": "ok"}
    assert client.get("/producten").json()["aantal"] == 124
    assert len(client.get("/recyparks").json()["recyparks"]) == 6
    assert 'href="/docs"' in client.get("/").text
    assert client.get("/docs").status_code == 200
    assert client.get("/openapi.json").status_code == 200
