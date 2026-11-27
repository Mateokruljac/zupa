# Arhitektura i onboarding

Ovaj dokument je početna karta projekta. Cilj strukture je da HTTP sloj samo
usmjerava zahtjev, a poslovna pravila ostanu u servisima koji se mogu zasebno
testirati.

## Tokovi zahtjeva

### Prijava

```text
pastoral/urls.py
  -> pastoral/view_modules/authentication.py
  -> pastoral/services/otp.py
  -> pastoral/tasks.py
  -> pastoral/services/mail.py
```

`authentication.py` upravlja HTTP odgovorima i porukama. Generiranje,
provjera, ograničenja i isporuka OTP-a pripadaju isključivo `otp.py`.
Celery task samo izvršava pozadinsko slanje, a `mail.py` sastavlja poruku.

### Administracijska stranica

```text
pastoral/urls.py
  -> pastoral/views.py
  -> pastoral/page_handlers.py / <aplikacija>/page_contexts.py
  -> <aplikacija>/services/<domena>.py
  -> predložak u templates/<aplikacija>/pages/
```

GET kontekst stranice gradi `page_handlers.py`, koristeći domenski servis.
`views.py` provjerava pristup, bira predložak i orkestrira zahtjev.

POST obrazac prolazi ovim putem:

```text
pastoral/views.py
  -> pastoral/page_actions/dispatcher.py
  -> <aplikacija>/page_actions.py
  -> pastoral/services/data.py
```

Handler akcije prepoznaje samo vlastitu domenu. Javni handler treba biti tanki
dispatcher prema imenovanim akcijama; izračune i složenije usklađivanje
relacijskih zapisa treba prepustiti servisu.

### JSON akcija

```text
pastoral/api_views.py
  -> pastoral/services/api_actions.py
  -> pastoral/services/api_action_handlers/<domena>.py
  -> pastoral/services/data.py
```

`api_actions.py` je kompatibilna fasada i registar stabilnih naziva akcija.
Nova domenska implementacija ide u `api_action_handlers`, ne u API view.

### Legacy UI dict i relacijski modeli

```text
pastoral/services/data.py
  -> pastoral/services/operational_store.py
      -> domenski legacy ↔ ORM adapteri
```

Predlošci i postojeći JavaScript još koriste stabilni camelCase `parish_data`
ugovor. `operational_store.py` zato je kompatibilni adapter, a ne mjesto za
poslovna pravila. Učitavanje i spremanje orkestrira po domenama: župna
zajednica, ured, financije i liturgija. Pretvorbe pojedinačnog zapisa pripadaju
odgovarajućem `services/*_records.py` modulu.

Kod SCD2 zapisa (`Street`, `Household`, članstva) ne smije se fizički brisati
trenutačni red niti zaobići postojeće `current` managere. Redoslijed spremanja
je namjeran: ulice → obitelji → posjeti → ured → financije → liturgija.

### Javne prijave

```text
pastoral/urls.py
  -> pastoral/view_modules/public_forms.py
  -> pastoral/services/public_forms.py
  -> pastoral/tasks.py
```

Javni view sprema prijavu prije slanja obavijesti. Neuspjelo slanje ne smije
izbrisati već zaprimljenu prijavu.

### Tehnički import/export

```text
<aplikacija>/admin.py
  -> core/admin_imports.py
  -> core/admin_import_forms.py
  -> core/admin_import_formats.py
  -> templates/admin/import_export/model_mapping_import.html
```

`GenericModelImportExportAdminMixin` dodaje isti dvofazni tok svim tehničkim
modelima osim posebno isključenih kalendarskih modela:

```text
datoteka -> postavke formata -> tablični pregled -> mapiranje
          -> dry-run validacija -> eksplicitna potvrda -> baza
```

CSV, XLS, XLSX, JSON i XML čita `admin_import_formats.py`. Mapiranje i
validaciju JSON ugovora drži `admin_import_forms.py`, a ORM transformaciju,
tenantovu zadanu župu i razrješavanje stranih ključeva `admin_imports.py`.
Bez mapiranog primarnog ključa nastaje novi zapis; s mapiranim ključem
uvoz ažurira postojeći zapis. Export koristi isti dopušteni skup modelnih
polja i standardni `django-import-export` ekran za izbor formata.

## Odgovornosti direktorija

- `pastoral/view_modules/` — samostalni HTTP tokovi poput prijave i javnih obrazaca.
- `pastoral/views.py` — zajednički shell, administracijske stranice i kompatibilni re-export viewova.
- `pastoral/page_handlers.py` — GET kontekst i odabir domenskog page servisa.
- `<aplikacija>/page_actions.py` — POST naredbe klasičnih Django obrazaca.
- `pastoral/page_actions/` — zajednički dispatcher domenskih POST naredbi.
- `pastoral/services/` — poslovna pravila, upiti, transformacije i integracije.
- `pastoral/services/api_action_handlers/` — domenske mutacije stabilnog JSON API-ja.
- `core/admin_imports.py` — zajednička admin registracija, ORM mapiranje i dvofazni import/export.
- `core/admin_import_formats.py` — parseri i postavke CSV/XLS/XLSX/JSON/XML datoteka.
- `core/admin_import_forms.py` — validacija mapiranja i potvrde uvoza.
- `<aplikacija>/services/*_records.py` — kompatibilne ORM ↔ legacy pretvorbe.
- `pastoral/models.py` i `pastoral/registry_models.py` — podatkovni model.
- `control_plane/` — tenant, članstva, licence i tehnička administracija.
- `phase_two/` — kod koji nije dio aktivnog MVP proizvoda.
- `website_project/` — zasebna javna web-stranica i zaseban deployment.

## Gdje dodati novu funkcionalnost

Za novu administracijsku stranicu:

1. Dodati stabilni slug u `ADMIN_PAGES` i `PAGE_TEMPLATE_NAMES`.
2. Dodati naslov u `PAGE_META` i GET kontekst u domenski servis.
3. Registrirati navigaciju u `pastoral/services/permissions.py`.
4. Dodati predložak u `templates/<aplikacija>/pages/`.
5. Ako postoji POST, dodati imenovanu domensku akciju i tanki handler u
   `<aplikacija>/page_actions.py`; novi domenski handler registrirati u
   zajedničkom dispatcheru.
6. Dodati test URL-a, ovlasti, prikaza i svake mutacije.

Za novu JSON akciju:

1. Implementirati je u odgovarajućem `api_action_handlers` modulu.
2. Registrirati postojeće javno ime u `ACTION_HANDLERS`.
3. Jasno označiti mijenja li podatke ili je samo za čitanje.
4. Testirati isti naziv akcije, ulazne ključeve i oblik odgovora.

## Ugovori koji moraju ostati stabilni

- postojeći URL-ovi i redirecti;
- nazivi POST akcija i JSON akcija;
- camelCase ključevi koje koriste predlošci i JavaScript;
- spremljeni parish JSON i relacijski zapisi;
- redoslijed spremanja kod javnih prijava i sinkronizacije matičnih zapisa;
- hrvatski tekstovi i postojeće ponašanje sučelja.

Promjena bilo kojeg od ovih ugovora zahtijeva migraciju ili kompatibilni sloj
te ciljane regresijske testove.

## Lokalna provjera

```bash
docker compose exec web python manage.py check
docker compose exec web python manage.py makemigrations --check
docker compose exec web python manage.py test pastoral.tests.test_route_smoke
docker compose exec web python manage.py test
```

Prvo treba pokrenuti testove promijenjene domene, a zatim cijeli paket. Pad koji
je postojao prije izmjene treba zabilježiti odvojeno; refaktor ga ne smije
prikriti niti usput mijenjati.
