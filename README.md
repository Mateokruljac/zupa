# Pastoral — župna administracija

Django aplikacija za vođenje župnog ureda: vjernici, liturgija, sakramenti,
financije, isprave i uredski poslovi. Stranice se pretežno renderiraju na
serveru, a mali interni JSON API podržava OTP prijavu, liturgijski kalendar i
interaktivne liturgijske akcije.

Zadani razvojni tenant je **Župa Blažene Djevice Marije**, Slavonski Brod.

## Lokalno pokretanje

Lokalne postavke koriste PostgreSQL (isti kontejner `db` kao u
`docker-compose.yml`: baza/korisnik/lozinka `zupa`, port 5432). Cache i
Celery mogu ostati sinkroni; Mailhog i Redis trebaju se ako šaljete mail
ili pokrećete worker.

```bash
docker compose up -d db
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python manage.py migrate_schemas --shared
python manage.py create_tenant_user bdm-slavonski-brod \
  "Župa Blažene Djevice Marije" localhost --seed
python manage.py runserver
```

`migrate` bez `migrate_schemas` nije dovoljan. Prvo se migrira `public`
(Tenant/Domain), zatim naredba `create_tenant_user` napravi schemu župe
i pokrene tenant migracije. Host `localhost` mora biti u tablici `domain`. `127.0.0.1` u razvoju pada
na public schemu (control plane /admin tenanata).

HTTP viewovi ne trebaju `schema_context`: `TenantMainMiddleware` postavlja
schemu prema domeni. `schema_context` / `run_in_tenant_schema` koriste
Celery zadaci i management naredbe. Zadatak u drugoj schemi:

`python manage.py tenant_command seed_pastoral --schema=bdm-slavonski-brod`

`manage.py`, WSGI i ASGI u razvoju zadano koriste `zupa.settings.local`.

### Public control-plane

Host koji nije vezan uz tenant otvara odvojeni `/admin/` za vlasnika platforme.
Panel prikazuje samo tenante, njihove domene i stanje pretplate. Tenant staff
korisnici nemaju pristup tom panelu.

Prvi vlasnik platforme kreira se standardnom interaktivnom naredbom:

```shell
python manage.py createsuperuser --email vlasnik@example.com
```

Ako korisnički račun već postoji, vlasništvo se prenosi naredbom:

```shell
python manage.py set_platform_owner vlasnik@example.com
```

Nakon primjene migracije `0004` potrebno je jednom pokrenuti jednu od navedenih
naredbi. Migracija uklanja povijesni globalni superuser status tenant
korisnicima, a prijenos vlasništva uklanja ga svim drugim računima.
Tenant župnici i upravitelji mogu biti `is_staff` u svojoj tehničkoj
administraciji, ali nisu globalni superuseri niti vlasnici platforme.
Izvan Dockera Django spaja se na `127.0.0.1:5432`.

| Što | URL |
|-----|-----|
| Prijava | http://localhost:8000/login/ |
| Nadzorna ploča | http://localhost:8000/app/ |
| Moduli | http://localhost:8000/pages/nakane/ itd. |
| Javni obrasci | http://localhost:8000/public/ |
| Django admin | http://localhost:8000/admin/ |

### Prijava (OTP)

1. Unesite unaprijed odobrenu e-mail adresu i zatražite kod.
2. U razvoju kod otvorite u Mailhogu na http://localhost:8025/.
3. Unesite kod za ulaz u aplikaciju.

Prijava je dopuštena samo aktivnom korisniku s aktivnim `ParishMembership`
zapisom u trenutačnoj tenant schemi. Uloge imaju različite dozvole definirane u
`pastoral/services/permissions.py`; globalno polje `User.role` nije izvor
tenant ovlasti.

Za postojeću bazu članstvo se dodaje eksplicitno, po tenantu:

```shell
python manage.py tenant_command set_tenant_membership \
  korisnik@example.com zupnik --schema=bdm-slavonski-brod
```

`seed_pastoral` i `create_tenant_user` automatski stvaraju pripadajuće članstvo.

## Arhitektura

Projekt je podijeljen po poslovnim domenama:

```text
pregled/         nadzorna ploča
zupa_vjernici/  osobe, obitelji, ulice i zajednice
liturgija/       misne nakane, raspored misa i župni listić
sakramenti/      sakramentalne evidencije
financije/       blagajna, računi i izvještaji
isprave/         dokumenti i predlošci
ured/            postavke i uredski procesi
pastoral/        zajednički shell, autentikacija, API i kompatibilni servisni sloj
control_plane/   tenant i licencni kontekst
users/           korisnički model
zupa/            URL i settings konfiguracija projekta
```

Domenski zapisi spremaju se u tipizirane ORM modele. Model `Parish` i
`ParishDataService` ostaju agregacijska i kompatibilna granica za dijelove
sučelja koji rade nad jedinstvenim snapshotom župe.

## Demo korisnici

Naredba `seed_pastoral` ponovno učitava demo podatke i postavlja ove račune:

| E-mail | Uloga |
|--------|-------|
| ured@zupa-bdm-sb.hr | župnik |
| vikar@zupa-bdm-sb.hr | vikar |
| upravitelj@zupa-bdm-sb.hr | upravitelj |

Lozinka za Django admin je `pastoral-demo`.

> `seed_pastoral` je destruktivna demo naredba: postojeće podatke zadanog
> tenanta zamjenjuje početnim skupom.

## Docker razvojno okruženje

`docker-compose.yml` pokreće web, PostgreSQL, Redis, Celery worker, Celery beat i Mailhog. Prije
pokretanja izradite lokalni `.env` te odaberite settings modul i vjerodajnice
za bazu (`DB_NAME`, `DB_USER`, `DB_PASS`; zadano je `zupa` / `zupa` / `zupa`).
Lokalni i produkcijski settings koriste PostgreSQL.

```bash
docker compose up -d --build
docker compose exec -T web python manage.py migrate_schemas --shared
docker compose exec -T web python manage.py create_tenant_user \
  bdm-slavonski-brod "Župa Blažene Djevice Marije" localhost --seed
```

Mailhog sučelje dostupno je na http://localhost:8025/.
Web aplikacija je zadano dostupna na http://localhost:8001/; lokalni port može
se promijeniti varijablom `WEB_PORT`.

## Provjere

```bash
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py test
```

`requirements.txt` sadrži izravne ovisnosti, a `requirements.lock` zaključava
sve tranzitivne verzije i njihove SHA-256 hash vrijednosti. Docker build koristi
`pip --require-hashes`; nakon namjerne izmjene ovisnosti lock treba ponovno
generirati s Python 3.13 i `pip-compile --generate-hashes` te pregledati diff.

Produkcija mora koristiti `zupa.settings.production`, točne `ALLOWED_HOSTS`,
nov i jedinstven `SECRET_KEY`, zasebne jake DB/Redis tajne te HTTPS. Postavite
`TRUST_X_FORWARDED_PROTO=True` samo kada kontrolirani reverse proxy uklanja
klijentski `X-Forwarded-Proto` i sam ga ponovno postavlja. HSTS uključivanje
poddomena i preload ostaju isključeni dok nisu provjerene sve poddomene.
Produkcijska baza mora koristiti `DB_SSLMODE=verify-ca` ili `verify-full`;
`CACHE_URL`, `CELERY_BROKER_URL` i `CELERY_RESULT_BACKEND` moraju koristiti
`rediss://` i istu jaku `REDIS_PASSWORD` vrijednost. Aplikacija poslužiteljski
prekida neaktivnu sesiju nakon 30 minuta i svaku sesiju nakon najviše 8 sati.

`.env` nije dio repozitorija. Ako je ikada bio commitan, sve vrijednosti iz te
datoteke treba rotirati; samo uklanjanje datoteke iz novog commita ne briše
tajnu iz Git povijesti.

## Liturgijski kalendar

Romcal `croatia` radi lokalno (latinski locale). Pri uvozu godine hrvatski
naziv i liturgijska boja dolaze iz `liturgija/config/liturgical_days.json`
(ključ je latinski naziv slavlja). HILP i dalje dopunjuje čitanja.

Aktivni prikaz i API (`/api/liturgical/day/`, `/year/`, `/month/`) čitaju
retke `LiturgicalCalendarEntry` nakon uvoza u adminu.
