# Sigurnosni pregled — 12. prosinca 2026.

Opseg: Django aplikacija, tenant granica, OTP, admin/API ovlasti, javni obrasci,
import/export, browser zaglavlja, tajne i razvojni Docker sastav. Referentni
cilj je priloženi vodič i OWASP ASVS 5.0 L3; ovaj dokument je pregled koda, ne
potvrda pune ASVS sukladnosti ni infrastrukturni penetracijski test.
Detaljniji model prijetnji, matrica provedbe i produkcijski gateovi nalaze se u
[`security-control-matrix.md`](security-control-matrix.md).

## Riješeni nalazi visokog prioriteta

- Tenant pristup sada zahtijeva jedno aktivno `ParishMembership` članstvo u
  trenutačnoj schemi. Sesija drugog tenanta se opoziva i zahtjev se odbija.
- OTP više ne stvara korisnika ni mijenja ulogu. Izazov je vezan uz sesiju,
  aktivnog korisnika i članstvo, ima ograničene pokušaje te se šalje na adresu
  identiteta. Javni odgovor ne potvrđuje postoji li račun.
- Tehnička administracija i poslovni workflowi više ne vjeruju globalnom
  `User.role`/`is_staff` kao tenant ovlasti. Osjetljivi OTP i membership modeli
  uklonjeni su iz generičkog importa/izvoza, a popis korisnika ograničen je na
  trenutačnu župu.
- Produkcijske postavke odbijaju wildcard hostove, slab ključ i HTTP CSRF
  origine. Uvedeni su host-only sigurni cookies, stroža browser zaglavlja,
  ograničenja tijela zahtjeva i opt-in povjerenje u proxy zaglavlje.
- Praćeni `.env` uklonjen je iz Git indeksa bez brisanja lokalne datoteke.
  Dodan je siguran `.env.example`.
- Django je podignut s 5.2.16 na sigurnosno izdanje 5.2.20, a Pillow s
  ranjivog 12.3.0 na ispravljeni 13.0.0.
- Javni obrasci imaju rate limit, honeypot i poslužiteljske granice slobodnog
  teksta. Import je ograničen na 5 MB, 50.000 redaka i 500 stupaca; izvoz
  neutralizira formule. Osjetljiva polja pregleda dokumenta više nisu u URL-u.
- Docker servisi slušaju samo loopback u razvojnom sastavu, slike su verzionirane,
  aplikacijski kontejner radi kao neprivilegirani korisnik, a `.dockerignore`
  isključuje lokalni `.env`, Git metapodatke i razvojne artefakte iz slike.
- Argon2 je primarni password hasher, programsko tenant kreiranje validira
  lozinku, a autentificirane sesije imaju poslužiteljski idle rok od 30 minuta
  i apsolutni rok od 8 sati.
- Osjetljivi odgovori imaju `private, no-store`, svaki aplikacijski odgovor
  dobiva server-generirani korelacijski ID, a API logovi ne spremaju ulazne
  validacijske vrijednosti.
- XML import odbija DTD, entitete, pretjeranu dubinu i broj elemenata. Fiksna
  HILP integracija ne slijedi redirecte te prihvaća samo HTML do 2 MB.
- Sve tranzitivne Python ovisnosti zaključane su SHA-256 hashovima i Docker ih
  instalira s `--require-hashes`. Python baza je vezana uz digest, a razvojni
  Postgres/Redis uz provjerene patch verzije 17.12 i 7.4.12.
- Produkcijski profil odbija PostgreSQL bez provjere TLS certifikata i
  Redis/Celery veze koje nisu `rediss://` ili ne koriste očekivanu tajnu.

## Završna verifikacija

- Finalna Docker slika izgrađena je s Django 5.2.20 i Pillow 13.0.0; izravna
  provjera slike potvrđuje da `/code/.env` ne postoji.
- `pip check` ne nalazi neusklađene ovisnosti, a `pip-audit` ne nalazi poznate
  ranjivosti u hashirano zaključanim Python ovisnostima.
- `manage.py check` nema grešaka, `makemigrations --check --dry-run` ne nalazi
  promjene i svih 253 testa prolazi na finalnoj slici.
- `check --deploy` prolazi uz dvije svjesno zadržane HSTS preporuke:
  `SECURE_HSTS_INCLUDE_SUBDOMAINS` i `SECURE_HSTS_PRELOAD` ostaju isključeni dok
  se ne potvrdi HTTPS pokrivenost svih poddomena i spremnost za preload.
- `docker compose config --quiet`, `git diff --check` i provjera staged diffa
  završavaju uspješno; lokalni `.env` više nije pod Git praćenjem.

## Obvezni operativni koraci prije produkcije

1. Rotirati `SECRET_KEY` i sve druge vrijednosti koje su ikada bile u praćenom
   `.env` zapisu. Ako je repozitorij dijeljen, procijeniti čišćenje Git povijesti.
2. Za svakog postojećeg tenant korisnika eksplicitno pokrenuti
   `tenant_command set_tenant_membership`; zatim negativno provjeriti pristup
   istoj sesiji na domeni drugog tenanta.
3. Ispred aplikacije postaviti limit tijela zahtjeva (najviše 5 MB ili manje),
   vremenska ograničenja i rate limiting. Origin ne smije biti izravno javno
   dostupan. `TRUST_X_FORWARDED_PROTO` uključiti tek nakon provjere uklanjanja
   dolaznog zaglavlja na proxyju.
4. Pokrenuti `check --deploy`, cijeli test suite i migracijski smoke test u
   čistom stagingu s PostgreSQL-om i Redisom. Provesti ručne testove OTP-a,
   tenant izolacije, admina, javnih obrazaca, importa i izvoza.
5. Postaviti centralne redigirane logove, upozorenja za OTP/mail/rate-limit
   događaje, nepromjenjive backup kopije i praktično testirati restore.
6. Content Security Policy trenutačno je `Report-Only` jer postoje inline
   skripte. Prikupiti kršenja, premjestiti inline skripte u statičke datoteke ili
   uvesti nonce, pa istu politiku uključiti kao obveznu.

## Preostale odluke

- MFA otporan na phishing, formalni recovery tok i upravljanje sesijama nakon
  promjene ovlasti zahtijevaju proizvodnu odluku; e-mail OTP sam nije L3 faktor.
- Retention za OTP, javne prijave, audit, izvoze i backup mora potvrditi vlasnik
  podataka prije automatiziranog brisanja.
- Produkcijski WSGI/ASGI poslužitelj, reverse proxy, TLS, egress politika,
  upravitelj tajni, monitoring i backup nisu definirani ovim razvojnim composeom.
- Potpuna ASVS matrica s ID-em, vlasnikom, dokazom i datumom još nije izrađena;
  ovaj pregled daje prioritetnu tehničku osnovu za tu verifikaciju.
