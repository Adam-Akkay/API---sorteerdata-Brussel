# Sorteerhulp Brussel

Een publieke API die zegt waar huishoudelijk afval naartoe moet in het Brussels Hoofdstedelijk Gewest.

> **Dit is geen officiële dienst.** Het is een schoolproject, niet verbonden aan Net Brussel. Bij twijfel geldt altijd de [sorteergids van Net Brussel](https://arp-gan.be/nl/sortering).

**Publieke URL:** <https://sorteerhulp-brussel.onrender.com>

**Documentatie:** <https://sorteerhulp-brussel.onrender.com/docs>

## Doel

Je stuurt de naam van een product, bijvoorbeeld "vettige pizzadoos". De API antwoordt met de juiste zak, container of inzamelplaats.

1. De API zoekt eerst een exacte naam of een synoniem in `sorteerdata_brussel.json`.
2. Vindt ze niets, dan kiest een AI-model (via Groq) het best passende product uit die lijst. Dat werkt ook voor omschrijvingen in het Frans of Engels.
3. De code controleert of het gekozen product echt in de lijst staat. De sorteerregel komt altijd uit het JSON-bestand, nooit uit de AI.

## Installatie

Je hebt Python 3.13 nodig en een gratis sleutel van [Groq](https://console.groq.com/keys). De opdrachten hieronder zijn voor Windows PowerShell.

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
Copy-Item .env.example .env
```

Open `.env` en vul je eigen sleutel in bij `GROQ_API_KEY`. Start daarna de API:

```powershell
.\.venv\Scripts\python.exe -m uvicorn main:app
```

Open <http://127.0.0.1:8000/docs> om de API te testen. Zonder sleutel werken alleen de exacte zoekopdrachten.

De tests uitvoeren (die gebruiken een nagebootst Groq-antwoord, dus geen echte sleutel):

```powershell
.\.venv\Scripts\python.exe -m pytest
```

## Endpoints

| Methode | Pad | Wat doet het? |
|---|---|---|
| POST | `/sorteer` | Zoekt op hoe je een product sorteert |
| GET | `/producten` | Toont alle bekende producten en synoniemen |
| GET | `/recyparks` | Toont adressen, toegang en openingsuren van de Recyparks |
| GET | `/health` | Controleert of de API draait |
| GET | `/` | Korte uitleg met een link naar `/docs` |

### Voorbeeld

Verzoek:

```http
POST /sorteer
Content-Type: application/json

{"product": "vettige pizzadoos"}
```

Antwoord:

```json
{
  "gevonden": true,
  "product": "vettige pizzadoos",
  "bestemming": {
    "naam": "Witte zak (restafval)",
    "waar": "Witte zak, of grijze/zwarte container in flatgebouwen"
  },
  "instructie": "Vies of vettig karton wordt geweigerd in de gele zak. Propere delen mogen er wel in.",
  "voorwaarden": [
    "Alleen wat nergens anders gesorteerd kan worden",
    "Scherpe voorwerpen eerst goed inpakken in krantenpapier",
    "Maximaal 15 kg per zak",
    "Wordt niet aanvaard in het Recypark"
  ],
  "alternatieven": [],
  "fractie": null,
  "betalend": false,
  "basis": "afgeleid",
  "methode": "direct",
  "bron": "https://arp-gan.be/nl/sortering"
}
```

| Veld | Betekenis |
|---|---|
| `fractie` | Naam van de container in het Recypark |
| `betalend` | `true` als het Recypark volgens de data kosten aanrekent |
| `basis` | `bron`: staat zo bij Net Brussel. `afgeleid`: zelf afgeleid uit de regels van Net Brussel, dus kijk het na |
| `methode` | `direct`: exact gevonden. `ai`: via de AI gezocht |

Vindt de API geen passend product, dan is `gevonden` gelijk aan `false`. De andere velden zijn dan leeg, behalve `methode` en `bron`.

### Foutmeldingen

| Code | Betekenis |
|---|---|
| 422 | De invoer is leeg, te kort, te lang of geen geldige JSON |
| 429 | Meer dan 10 aanvragen per minuut |
| 503 | De AI is niet beschikbaar, of de daglimiet is bereikt |

## Beveiliging

- **Geheime sleutel:** de Groq-sleutel staat alleen in een omgevingsvariabele. `.env` staat in `.gitignore`.
- **Invoer:** een product telt 2 tot 200 tekens.
- **Limiet per bezoeker:** maximaal 10 aanvragen per minuut per IP-adres. `/health` en `/docs` tellen niet mee.
- **Limiet voor de AI:** maximaal 80 AI-aanvragen per dag voor alle gebruikers samen.
- **Controle van de AI:** een naam die niet in de lijst staat, wordt geweigerd. De AI kan dus geen sorteerregel verzinnen.
- **Foutmeldingen:** gebruikers zien geen interne details. De AI krijgt maximaal 15 seconden per stap om te reageren.

## Beperkingen

- De lijst bevat 124 producten en geldt alleen voor huishoudens, niet voor bedrijven.
- De gegevens zijn geraadpleegd op 1 januari 2027 en worden niet automatisch bijgewerkt.
- De AI kan een bestaand, maar verkeerd product kiezen. Controleer daarom altijd het veld `product` in het antwoord.
- Omschrijvingen die niet exact in de lijst staan, worden naar Groq gestuurd. Stuur geen persoonlijke gegevens.
- De tellers staan in het geheugen en beginnen opnieuw als de server herstart. De gratis versie van Render stopt na 15 minuten zonder bezoek. De eerste aanvraag daarna duurt ongeveer een minuut.
- Voor enkele glazen of borden is het niet duidelijk of het Recypark kosten aanrekent. De API toont daar `betalend: false`.

## Bron

De sorteerregels zijn een onofficiële samenvatting van de informatie van [Net Brussel](https://arp-gan.be/nl/sortering), het Gewestelijk Agentschap voor Netheid. De synoniemen zijn zelf toegevoegd. Vragen over afval? Bel Net Brussel op 0800 981 81.
