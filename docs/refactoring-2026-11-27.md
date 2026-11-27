# Završni zapis refaktoriranja — 2026-11-27

Ovaj zapis opisuje autonomni, ponašajno kompatibilni refaktor Django projekta
Župe. Povijesne migracije, modelna shema, URL-ovi, javni payloadi, hrvatske
poruke i frontend ugovori nisu mijenjani.

## Polazna i završna provjera

- Autoritativno okruženje: Docker, Python 3.13.18 i Django 5.2.16.
- Početna puna grupa: 73 testa, svi prolaze.
- Završna puna grupa: 137 testova, svi prolaze.
- Django system check: bez nalaza.
- Migration drift: nema promjena.
- Django predlošci: 71/71 se kompilira.
- JavaScript: 28/28 datoteka prolazi `node --check`.
- `git diff --check`: nema whitespace pogrešaka; Git javlja samo informativna
  LF/CRLF upozorenja za postojeće radne datoteke.

## Arhitekturni rezultat

### HTTP i POST akcije

Veliki granajući handleri zamijenjeni su tankim dispatcherima i imenovanim,
domenski kohezivnim akcijama. To obuhvaća financije, obitelji, ulice i posjete,
sakramente, formaciju, kalendar, vijeća i matične knjige. Postojeći nazivi POST
akcija i slijed poruka/spremanja ostali su isti.

`pastoral.views.admin_page_view` sada orkestrira tri jasne odgovornosti:
razrješavanje uklonjenih stranica, posebne dokumentne akcije i zajednički POST
dispatcher. OTP prijava analogno odvaja provjeru postojećeg koda od zahtjeva za
slanje novog koda.

### Legacy UI dict i ORM

`pastoral.services.operational_store` ostaje kompatibilni adapter, ali više nije
monolit. Učitavanje i spremanje podijeljeni su na župnu zajednicu, ured,
financije i liturgiju. SCD2 redoslijed spremanja ostao je namjerno isti:
ulice → obitelji → posjeti → ured → financije → liturgija.

Krštenja, vjenčanja i sprovodi imaju odvojenu čistu projekciju legacy zapisa u
vrijednosti modela te zasebnu ORM orkestraciju. Time su fallback pravila za
imena, datume, svjedoke, služitelje i stipendije izravno testabilna.

### Kontekst i analitika

Kontekst ulica podijeljen je na grupiranje obitelji, validaciju sortiranja,
stabilno sortiranje, kontekst karte i izgradnju query stringova. Karton obitelji
odvaja status lukna, praznine podataka te projekcije članova i uplata.

Financijska potraživanja i obveze sada se prikupljaju po izvoru, bez ponavljanja
agregacije u kontekstu stranice. Dashboard koristi zajednički izračun početaka
nedavnih mjeseci umjesto dviju kopija iste logike.

### Javne prijave i podsjetnici

Uvoz javnih prijava koristi deklarativni registar aliasa i importera po vrsti.
Prezentacijske sekcije legacy obrazaca koriste tablicu pravila umjesto velike
grane uvjeta. Podsjetnici su razdvojeni na izvore, uz očuvani redoslijed i tekst.

### Tehnički import/export

Zajednički admin sloj sada svim projektnim modelima, osim namjerno izdvojenih
kalendarskih modela, daje uvoz i izvoz. Uvoz prati Powappov slijed i vizualni
raspored: odabir datoteke, postavke formata, prikaz tablice, trostupčano
mapiranje, dry-run te zasebna potvrda spremanja. Podržani su CSV, XLS, XLSX,
JSON i XML, izrazi s više izvornih stupaca, fiksne vrijednosti i lookup
stranih ključeva.

Za tenant modele župa se predlaže kao sigurna fiksna vrijednost. Hrvatska
zaglavlja poput `Ime`, `Prezime` i `Datum rođenja` automatski se mapiraju.
Primarni ključ nije potreban pri unosu novih redaka, ali se može mapirati za
ažuriranje. Export koristi isti ograničeni skup polja i ne izlaže lozinku,
zadnju prijavu ni generirane vremenske oznake.

## Testovi dodani tijekom refaktora

Dodani su karakterizacijski testovi za sve izvore dugovanja, dispatcher ugovore,
payload projekcije sakramenata, matične knjige, javne prijave, podsjetnike,
analitiku, karton obitelji, ulice i karte, kalendar/vijeća te pastoralne view
pomoćnike. Import/export testovi dodatno pokrivaju registraciju svih modela,
formate, mapiranje izraza i stranih ključeva, sigurnost polja te URL-ove.
Testovi namjerno zaključavaju postojeće ponašanje, uključujući
legacy fallbackove koji nisu idealni, ali predstavljaju ugovor.

## Svjesno nepromijenjena područja

- Izvan tehničkog import/export ekrana HTML/CSS/JavaScript struktura i izgled
  nisu prepravljani. Import/export je ručno provjeren u pregledniku kroz upload,
  tablični prikaz, automatsko mapiranje, dry-run i stvarno CSV preuzimanje.
- Povijesne migracije nisu uređivane.
- Neizvjesna poslovna i sigurnosna pitanja navedena su ispod umjesto da se
  ponašanje promijeni bez odluke vlasnika.

## Otvorena pitanja

1. `zupa_vjernici/services/person_identity.py`: nepoznat obiteljski odnos
   trenutačno daje muški spol jer model nema vrijednost „nepoznato”. Za ispravak
   treba odluka o modelu, migraciji i prikazu postojećih zapisa.
2. `pastoral/migrations/0003_remove_parish_diocese_delete_diocese.py`: migracija
   briše `Diocese` i vezu bez prijenosa u `EcclesiasticalJurisdiction`. Potreban
   je zaseban forward-only plan oporavka/migracije podataka.
3. `zupa_vjernici/migrations/0004_split_church_donations_into_categories.py`:
   sufiks `-dar` može kolidirati ili prijeći ograničenje identifikatora, a reverse
   je no-op. Prije deploymenta na drugi skup podataka treba inventar ID-eva.
4. `liturgija/templates/liturgija/listic/` i servis župnog listića koriste
   spremljeni HTML uz `safe`. Treba definirati poslužiteljski allowlist prije
   uvođenja sanitizacije kako se ne bi promijenio postojeći izgled listića.
5. `MDs/PUBLIC_FORMS_SECURITY_REQUIREMENTS.md` traži rate limit, honeypot,
   retention i potpun audit javnih obrazaca. To je funkcionalni i operativni
   paket, ne običan refaktor, pa zahtijeva odluku o politici i spremanju.
