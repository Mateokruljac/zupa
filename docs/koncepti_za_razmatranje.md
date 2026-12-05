### 4.5. Poslovi tek nakon mjerenja ili nove poslovne odluke

- preagregiranje dashboard metrika i povijesnih trendova;
- godišnje otvaranje godina matičnih knjiga;
- periodično generiranje financijskih ili biskupijskih izvještaja;
- sinkronizacija vanjskih crkvenih šifrarnika;
- OCR i ekstrakcija metapodataka iz skeniranih isprava;
- automatska priprema nacrta župnog listića;
- godišnji pastoralni plan i kvartalni izračun ostvarenja.

Ovi poslovi ne trebaju postojati dok nema potvrđene poslovne potrebe, izvora
podataka i odgovorne osobe za rezultat.


## 5. Predloženi redoslijed rasprave i eventualne implementacije

1. Centralni servis za tenant postavke.
2. Zajednički sloj poslovnih naredbi i transakcijskih granica.
3. Opći audit poslovnih događaja i mali zapis izvršenja pozadinskih poslova.
4. Sigurnost javnih obrazaca i tenant/member kontekst.
5. Pouzdano slanje obavijesti, retry i evidencija isporuke.
6. Read-only provjere kvalitete podataka i vlasništvo nad nalazima.
7. Eksplicitni statusni prijelazi za matične knjige, sakramente i prijave.
8. Sustav dokumenata, tipizirani privitci i odluka o storageu.
9. Schema-driven obrasci na jednoj odabranoj i verzioniranoj domeni.
10. Trajni staging/approval samo za osjetljive velike importe.
11. Pravila vremenskih kolizija i dostupnosti resursa.
12. Financijske stavke i zaključani snapshot izdanih dokumenata.
13. Health/readiness i operativni nadzor.
14. Selektivna admin poboljšanja prema stvarnim problemima velikih skupova.

## 6. OTVORENA PITANJA ZA VLASNIKA PROJEKTA

### OPEN-001 — Nepoznat obiteljski odnos i određivanje spola

**Lokacija:** `zupa_vjernici/services/person_identity.py`

**Trenutačna implementacija:** Nepoznat ili nepodržan obiteljski odnos pri
izvođenju identiteta trenutačno završava muškom vrijednošću spola jer model nema
vrijednost „nepoznato”.

**Identificirani problem:** Sustav može zapisati ili prikazati netočan spol kada
iz izvornog odnosa nema dovoljno podataka za pouzdan zaključak.

**Predloženo poboljšanje:** Uvesti eksplicitnu vrijednost „nepoznato” ili
odvojiti nepoznat spol od logike odnosa, uz migraciju i prilagodbu svih prikaza,
validacija, importera i izvještaja.

**Razlog neizvjesnosti:** Promjena zahvaća model, postojeće podatke, poslovna
pravila i korisničko sučelje. Nije poznato želi li vlasnik obvezan binarni unos,
praznu vrijednost ili treću eksplicitnu vrijednost.

**Potencijalni utjecaj:** Modelna migracija, import/export, pretraživanje,
izvještaji, obrasci i postojeći zapisi.

**Preporučena odluka:** Ne koristiti muški spol kao implicitni fallback.

**Pitanje za vlasnika:** Treba li nepoznat spol biti zasebna vrijednost,
dozvoljeni prazni podatak ili korisnik mora ručno razriješiti zapis prije
spremanja?

**Prioritet:** Visok.

### OPEN-002 — Prijenos ukinute biskupije u crkvenu jurisdikciju

**Lokacija:**

- `pastoral/migrations/0003_remove_parish_diocese_delete_diocese.py`
- modeli župe i `EcclesiasticalJurisdiction`

**Trenutačna implementacija:** Povijesna migracija briše model `Diocese` i vezu
župe bez prijenosa podataka u `EcclesiasticalJurisdiction`. Lokalni audit ranije
je zabilježio župu bez nove jurisdikcije i sačuvan legacy naziv u postavkama.

**Identificirani problem:** Podaci o pripadnosti crkvenoj jurisdikciji mogu
ostati samo u legacy vrijednosti ili biti izgubljeni na drugim bazama.

**Predloženo poboljšanje:** Napraviti novu, forward-only data migraciju ili
kontrolirani management command koji inventarizira stare vrijednosti, mapira ih
na jurisdikcije i prijavljuje nerazriješene slučajeve. Ne mijenjati povijesnu
migraciju.

**Razlog neizvjesnosti:** Potrebno je autoritativno poslovno mapiranje biskupija,
nadbiskupija i eparhija te pregled stvarnih produkcijskih podataka.

**Potencijalni utjecaj:** Tenant provisioning, podaci župa, izvještaji,
dokumenti i crkvena hijerarhija.

**Preporučena odluka:** Prvo napraviti read-only inventar svih stvarnih
vrijednosti, zatim potvrditi mapiranje i tek potom pisati forward migraciju.

**Pitanje za vlasnika:** Koji je autoritativni izvor i pravilo mapiranja stare
`Diocese` vrijednosti na novu `EcclesiasticalJurisdiction` strukturu?

**Prioritet:** Visok.

### OPEN-003 — Sigurnost migracije kategorija crkvenih davanja

**Lokacija:**
`zupa_vjernici/migrations/0004_split_church_donations_into_categories.py`

**Trenutačna implementacija:** Migracija stvara izvedene identifikatore sa
sufiksom `-dar`, a reverse operacija je no-op. Lokalni razvojni podaci prošli su
migraciju, ali to ne dokazuje sigurnost za sve tenant baze.

**Identificirani problem:** Novi identifikator može kolidirati s postojećim
zapisom ili prijeći `public_identifier(max_length=64)`. Povratak migracije ne
vraća izvorno stanje.

**Predloženo poboljšanje:** Prije primjene na druge skupove podataka napraviti
read-only provjeru duljina i kolizija te definirati determinističko pravilo za
problematične identifikatore. Povijesnu migraciju ne prepravljati nakon što je
primijenjena; eventualni popravak napraviti novom migracijom.

**Razlog neizvjesnosti:** Nema inventara identifikatora iz svih stvarnih tenant
baza ni potvrđenog pravila za kolizije.

**Potencijalni utjecaj:** Deployment migracije, duplikati davanja, pogrešno
povezivanje uplata i nemogućnost rollbacka.

**Preporučena odluka:** Blokirati primjenu na novu bazu dok preflight provjera
ne potvrdi da nema prekoračenja i kolizija.

**Pitanje za vlasnika:** Postoje li druge produkcijske ili migracijske baze na
kojima ova migracija još nije izvršena i smijemo li prije deploymenta pokrenuti
read-only inventar identifikatora?

**Prioritet:** Visok.

### OPEN-005 — Sigurnosna politika javnih obrazaca

**Lokacija:**

- `MDs/PUBLIC_FORMS_SECURITY_REQUIREMENTS.md`
- `pastoral/view_modules/public_forms.py`
- `pastoral/services/public_forms.py`
- javni predlošci i povezani Celery zadaci

**Trenutačna implementacija:** Javni obrasci spremaju prijave i pokreću
obavijesti, ali dokumentirani paket zahtjeva za rate limit, honeypot, retention
i cjelovit audit nije implementiran kao jedna zaokružena sigurnosna politika.

**Identificirani problem:** Parcijalna zaštita može ostaviti spam, zlouporabu,
predugo čuvanje osobnih podataka ili nedostatan trag obrade.

**Predloženo poboljšanje:** Zajedno definirati i implementirati rate limiting,
bot zaštitu bez narušavanja pristupačnosti, audit, retention/brisanje,
privole/obavijesti, ograničenje veličine ulaza i operativno praćenje.

**Razlog neizvjesnosti:** Riječ je o poslovnoj, pravnoj, sigurnosnoj i
operativnoj politici, a ne samo tehničkom refaktoru. Potrebni rokovi čuvanja i
odgovornosti nisu potvrđeni.

**Potencijalni utjecaj:** Dostupnost javnih obrazaca, privatnost, GDPR, korisničko
iskustvo, pohrana i operativna podrška.

**Preporučena odluka:** Donijeti paket odluka prije implementacije; ne uvoditi
neusklađene parcijalne zaštite koje se međusobno zaobilaze.

**Pitanje za vlasnika:** Koliko dugo se svaka vrsta javne prijave mora čuvati,
tko joj smije pristupiti i koja razina zaštite od automatiziranih prijava je
prihvatljiva bez CAPTCHA prepreke?

**Prioritet:** Visok.

### OPEN-006 — Autoritativni tenant i parish kontekst korisnika

**Lokacija:**

- `pastoral.models.ParishMembership`
- tenant provisioning
- request middleware i permission servis

**Trenutačna implementacija:** Raniji audit utvrdio je da membership model
postoji, ali provisioning i request kontekst nisu posvuda dosljedno postavljali
`request.tenant_context` i `request.parish`.

**Identificirani problem:** Više paralelnih izvora konteksta povećava rizik da
HTML view, API ili pozadinski zadatak različito odrede aktivnu župu i ovlasti.

**Predloženo poboljšanje:** Definirati jedan autoritativni postupak razrješavanja
tenanta, aktivne župe i membershipa; koristiti ga u middlewareu, permission
servisu, API-ju i zadacima. Prije implementacije ponovno provjeriti je li dio
problema već riješen kasnijim refaktorom.

**Razlog neizvjesnosti:** Potrebna je odluka može li korisnik pripadati većem
broju župa, kako bira aktivnu župu i kako se migriraju postojeća članstva.

**Potencijalni utjecaj:** Izolacija tenant podataka, ovlasti, login, provisioning,
API i pozadinski zadaci.

**Preporučena odluka:** Ovo tretirati kao sigurnosnu granicu i prvo izraditi
matricu svih tokova koji razrješavaju tenant/župu.

**Pitanje za vlasnika:** Može li jedan korisnik raditi u više župa i, ako može,
kako se odabire i pamti trenutačno aktivna župa?

**Prioritet:** Visok.

### OPEN-007 — Repo housekeeping i rast regresijskih testova

**Lokacija:** Git indeks, `**/__pycache__/**`, postojeći testni paketi i
`docs/refactoring-audit.md`.

**Trenutačna implementacija:** Raniji audit evidentirao je velik broj praćenih
`.pyc` artefakata i tada ograničenu testnu bazu. Testovi su u međuvremenu znatno
prošireni, pa prije bilo kakve akcije treba ponovno utvrditi aktualno stanje
Git indeksa.

**Identificirani problem:** Generirani binarni artefakti stvaraju šum i konflikte
u repozitoriju, dok nedovoljna pokrivenost cross-app tokova povećava rizik
budućih promjena.

**Predloženo poboljšanje:** U zasebnoj, lako preglednoj housekeeping promjeni
ukloniti samo potvrđene generirane artefakte iz Git indeksa, dopuniti
`.gitignore` ako je potrebno te nastaviti dodavati karakterizacijske testove za
najvažnije tokove preko više aplikacija.

**Razlog neizvjesnosti:** Nalaz je iz ranijeg audita i mora se potvrditi prema
trenutačnom Git stanju. Uklanjanje praćenih datoteka ne treba miješati s
funkcionalnim promjenama.

**Potencijalni utjecaj:** Čistoća repozitorija, veličina diffa, konflikti i
pouzdanost budućeg refaktora; bez utjecaja na poslovno ponašanje ako se ciljaju
isključivo generirani artefakti.

**Preporučena odluka:** Ponovno provjeriti inventar i, ako je nalaz još aktualan,
izvesti zaseban housekeeping commit.

**Pitanje za vlasnika:** Želite li zasebnu housekeeping fazu za Git artefakte i
plan prioritetnih cross-app regresijskih testova?

**Prioritet:** Nizak do srednji.

## 7. Pitanja vezana uz nove koncepte


### OPEN-009 — Kanali i pravila obavijesti

**Pitanje za vlasnika:** Koje obavijesti moraju izlaziti izvan portala, kojim
primateljima i kojim kanalima: e-mail, SMS ili samo interna obavijest?

**Preporuka:** Prva faza neka bude interna obavijest i e-mail za mali broj jasno
definiranih rokova, s potpunom evidencijom isporuke.

**Prioritet:** Srednji.

### OPEN-010 — Autoritativna pohrana izdanih dokumenata

**Pitanje za vlasnika:** Mora li Župa trajno čuvati generirani PDF izdanog
dokumenta ili je dovoljno ponovno ga generirati iz podataka i verzije predloška?

**Preporuka:** Za službene dokumente čuvati nepromjenjivi izdani PDF, checksum,
snapshot ulaznih podataka i audit izdavanja.

**Prioritet:** Visok.

### OPEN-011 — Odabir storage providera

**Pitanje za vlasnika:** Treba li primarni storage biti lokalni/serverski,
objektni storage, SharePoint ili Google Drive i postoje li organizacijska pravila
koja taj izbor već određuju?

**Preporuka:** Poslovni kod vezati uz Django Storage sučelje, a konkretnog
providera odabrati tek nakon odluke o backupu, retenciji, lokaciji podataka i
trošku.

**Prioritet:** Srednji.

### OPEN-012 — Granica auditiranja

**Pitanje za vlasnika:** Koje radnje, osim matičnih knjiga, moraju imati trajni
audit: financije, članstva i ovlasti, postavke, import/export, dokumenti ili sve
navedeno?

**Preporuka:** Obvezno auditirati ovlasti, postavke, importe, službene dokumente
i financijske promjene; čitanja auditirati samo kada je to potrebno zbog
osjetljivosti podataka.

**Prioritet:** Visok.

### OPEN-013 — Domene koje trebaju strogo upravljanje statusnim prijelazima

**Lokacija:**

- `sakramenti/models.py`
- `isprave/models.py`
- `ured/models.py`
- `liturgija/models.py`
- pripadajući `services/*_records.py` i `page_actions.py`

**Trenutačna implementacija:** Više modela definira statuse, a dio zaštite
zaključanih zapisa već postoji u modelima. Promjene statusa ipak se provode kroz
više servisnih i kompatibilnih tokova bez jedinstvene deklaracije dopuštenih
prijelaza i akcija.

**Identificirani problem:** Moguće je da portal, API, import i tehnička
administracija različito tretiraju isti prijelaz ili propuste povezanu promjenu
i audit događaj.

**Predloženo poboljšanje:** Za odabrane domene definirati eksplicitne poslovne
naredbe i mapu dopuštenih prijelaza, uz transakciju, ovlasti, validaciju i audit.

**Razlog neizvjesnosti:** Nisu potvrđena kanonska i poslovna pravila za sve
statusne prijelaze, posebno zaključavanje, poništavanje, ponovno otvaranje i
ispravke.

**Potencijalni utjecaj:** Sakramentalni zapisi, matične knjige, javne prijave,
listići, API ugovori i administrativne akcije.

**Preporučena odluka:** Prvo obraditi `RegisterEntry`, jer već ima najjasniji
životni ciklus i najveći zahtjev za integritetom.

**Pitanje za vlasnika:** Koji su točno dopušteni prijelazi između nacrta,
potvrđenog, zaključanog, ispravljenog, poništenog i ponovno otvorenog zapisa?

**Prioritet:** Visok.

### OPEN-014 — Pravila preklapanja termina i resursa

**Lokacija:**

- `ured/services/kalendar.py`
- liturgijski rasporedi i mise
- pastoralne posjete
- termini sakramenata i priprave

**Trenutačna implementacija:** Župa prikazuje i sprema različite kalendarske
događaje, ali nije definirano zajedničko pravilo kada je vremenski preklop
zabranjen, kada samo upozorava i koji se resursi smatraju zauzetima.

**Identificirani problem:** Dva događaja mogu zauzeti istu osobu, lokaciju ili
drugi resurs, ali potpuno globalna zabrana preklapanja također bi bila pogrešna.

**Predloženo poboljšanje:** Uvesti tipizirane resurse i domenski servis za
detekciju konflikta koji vraća razinu `block`, `warning` ili `allowed`, uz
server-side provjeru pri spremanju.

**Razlog neizvjesnosti:** Potrebna su poslovna pravila za svaku vrstu događaja,
osobu i lokaciju.

**Potencijalni utjecaj:** Kalendar, mise, posjete, sakramenti, korisnički tok i
konkurentno spremanje termina.

**Preporučena odluka:** Najprije definirati pravila i prikazati upozorenje;
strogu zabranu uključiti samo za potvrđene konfliktne slučajeve.

**Pitanje za vlasnika:** Koji preklopi moraju biti strogo zabranjeni, a koje
korisnik smije spremiti nakon upozorenja?

**Prioritet:** Srednji.

### OPEN-015 — Prva primjena schema-driven obrazaca

**Lokacija:**

- `isprave.models.RegisterTemplateVersion`
- `isprave/forms.py`
- `isprave/services/documents.py`
- predlošci matičnih knjiga i dokumenata

**Trenutačna implementacija:** Verzija predloška već sadrži `field_schema`,
`validation_schema` i `print_configuration`, dok dio korisničkih obrazaca i
dalje ima statički definirana polja.

**Identificirani problem:** Dvije paralelne definicije polja mogu se razići, a
dinamički obrazac bez stroge serverske validacije može prihvatiti neispravan
payload.

**Predloženo poboljšanje:** Odabrati jednu domenu i iz objavljene verzije sheme
generirati prikaz i poslužiteljsku validaciju, uz trajnu vezu zapisa na verziju
sheme i kompatibilno čitanje starijih verzija.

**Razlog neizvjesnosti:** Nije potvrđeno koji se obrasci smiju mijenjati bez
deploya i tko ima ovlast objaviti novu verziju.

**Potencijalni utjecaj:** Obrasci, validacija, import/export, ispis, postojeći
zapisi i administracija predložaka.

**Preporučena odluka:** Napraviti mali pilot na jednom internom dokumentu prije
primjene na kanonski osjetljive matične zapise.

**Pitanje za vlasnika:** Koji dokument ili evidencija treba biti prvi pilot za
obrazac definiran verzioniranom shemom?

**Prioritet:** Srednji.

### OPEN-016 — Vrste privitaka, pristup i rokovi čuvanja

**Lokacija:** Budući zajednički model privitaka; povezane domene u `isprave`,
`ured`, `financije`, `sakramenti` i javnim obrascima.

**Trenutačna implementacija:** Projekt nema jedan zajednički, tipizirani i
auditirani ugovor za privitke različitih domena.

**Identificirani problem:** Uvođenje datoteka bez zajedničke politike može
dovesti do nejasnih prava pristupa, nekontroliranog rasta storagea, gubitka veze
s poslovnim zapisom ili predugog čuvanja osobnih podataka.

**Predloženo poboljšanje:** Definirati kategorije privitaka, dopuštene tipove i
veličine, antivirusni/validacijski postupak, storage ključ, checksum, ovlasti,
retention i audit pristupa prije izrade zajedničkog modela.

**Razlog neizvjesnosti:** Potrebna je poslovna i sigurnosna odluka za svaku vrstu
dokumenta, osobito za matične priloge i javne prijave.

**Potencijalni utjecaj:** Privatnost, storage, backup, dokumenti, javni obrasci,
financije i tehnička administracija.

**Preporučena odluka:** Prvo napraviti matricu vrsta privitaka i prava; tek onda
odabrati storage i implementirati upload.

**Pitanje za vlasnika:** Koje vrste datoteka Župa mora čuvati, koliko dugo i
koje uloge smiju vidjeti ili preuzeti svaku kategoriju?

**Prioritet:** Visok.

### OPEN-017 — Financijske stavke i zaključavanje izračuna

**Lokacija:**

- `financije/models.py`
- `financije/services/finance_records.py`
- `financije/services/invoices_page.py`
- budući sustav izdanih dokumenata

**Trenutačna implementacija:** Financijski zapisi čuvaju ukupne iznose i dio
statusa, ali nemaju univerzalni model stavki s pravilima izračuna i zaključanim
snapshotom nakon izdavanja.

**Identificirani problem:** Ako se ukupni iznos izvodi iz promjenjivih postavki
ili budućeg cjenika, povijesni dokument može izgubiti objašnjenje kako je iznos
nastao. Korištenje `float` u kompatibilnim projekcijama dodatno zahtijeva oprez
za novčane izračune.

**Predloženo poboljšanje:** Za dokumente koji stvarno trebaju stavke uvesti
model retka s `Decimal` vrijednostima te zaključati snapshot stavki, poreza,
valute i ukupnog iznosa pri izdavanju.

**Razlog neizvjesnosti:** Nije potvrđeno treba li Župa izdavati formalne račune
s više stavki ili su postojeći jednostavni zapisi poslovno dovoljni.

**Potencijalni utjecaj:** Financijska evidencija, izvještaji, PDF dokumenti,
import/export i migracija postojećih računa.

**Preporučena odluka:** Ne uvoditi složene stavke samo radi tehničke urednosti;
uvesti ih tek ako postoji stvarni poslovni dokument s više obračunskih elemenata.

**Pitanje za vlasnika:** Trebaju li računi i obveze u Župi podržavati više
stavki, količine, popuste i porezne stope ili je jedan ukupni iznos dovoljan?

**Prioritet:** Srednji.


### OPEN-019 — Pouzdano slanje e-maila javne prijave

**Lokacija:**

- `pastoral/tasks.py`
- `sakramenti/services/public_forms.py`
- `pastoral/services/mail.py`

**Trenutačna implementacija:** Task prima samo tenant shemu i tehnički ID već
spremljene prijave. Podatke za poruku učitava unutar tenant sheme, a prijava
čuva minimalno stanje pokušaja i uspješne isporuke.

**Identificirani problem:** Privremeni pad SMTP providera može trajno izgubiti
obavijest. Kontekst javne prijave može sadržavati osobne podatke koji nepotrebno
prolaze kroz Redis broker/result backend.

**Predloženo poboljšanje:** Tasku slati samo tenant shemu i ID prijave, podatke
učitati unutar sheme, uvesti `NotificationDelivery`, idempotency ključ i
kontrolirani Celery autoretry za prolazne greške.

**Razlog neizvjesnosti:** Treba potvrditi retention delivery zapisa, SMTP
providera, maksimalan broj pokušaja i treba li korisnika upozoriti na konačni
neuspjeh.

**Potencijalni utjecaj:** Pouzdanost obavijesti, privatnost, Redis, korisničko
iskustvo i podrška.

**Preporučena odluka:** Ovo je prvi Celery tok koji treba ojačati prije dodavanja
novih vrsta obavijesti.

**Pitanje za vlasnika:** Nakon koliko neuspjelih pokušaja i kome sustav treba
prikazati ili poslati alarm da obavijest javne prijave nije isporučena?

**Prioritet:** Visok.

**Odluka za pilot:** Implementirano bez zasebnog općeg delivery kataloga. Task
prima samo `schema_name` i ID spremljene prijave, a primatelja, predložak i
sadržaj učitava unutar tenant sheme. `PublicSubmission` čuva minimalno stanje
slanja i sprječava paralelnu ili ponovljenu dostavu. Prolazne SMTP/mrežne greške
imaju najviše tri retrya s backoffom i jitterom; trajne validacijske ili template
greške odmah završavaju kao `FAILURE`. Konačni neuspjeh ulazi u
`BackgroundTaskFailure`, bez osobnih podataka u Redis payloadu ili error zapisu.

### OPEN-020 — Rokovi čuvanja OTP-a, prijava, dostava i job rezultata

**Lokacija:**

- `pastoral.models.OtpChallenge`
- `ured.models.PublicSubmission`
- budući `NotificationDelivery` i `BackgroundJobRun`
- `MDs/PUBLIC_FORMS_SECURITY_REQUIREMENTS.md`

**Trenutačna implementacija:** OTP ima vrijeme isteka, ali nije definirano kada
se fizički briše ili anonimizira. Za javne prijave, evidenciju dostave i buduće
rezultate poslova ne postoji jedna potvrđena retention matrica.

**Identificirani problem:** Bez roka čuvanja tehnički i osobni podaci rastu bez
kontrole; preuranjeno brisanje može ukloniti potreban poslovni ili sigurnosni
trag.

**Predloženo poboljšanje:** Definirati retention po vrsti podataka, zatim uvesti
idempotentne batch taskove za brisanje, anonimizaciju ili agregiranje.

**Razlog neizvjesnosti:** Rokovi ovise o sigurnosnim, poslovnim, crkvenim i
pravnim obvezama.

**Potencijalni utjecaj:** Privatnost, veličina baze, audit, istrage i obnova iz
backupa.

**Preporučena odluka:** Prvo donijeti matricu rokova; taskove ne implementirati
prije odluke.

**Pitanje za vlasnika:** Koliko dugo čuvamo istekle OTP zapise, obrađene i
odbijene javne prijave, evidenciju e-mail dostave te tehničke rezultate poslova?

**Prioritet:** Visok.

### OPEN-021 — Opseg i ponašanje provjera kvalitete podataka

**Lokacija:** Svi tenant modeli, posebno `core/models.py`, `isprave/models.py`,
`sakramenti/models.py`, `financije/models.py` i liturgijski kalendar.

**Trenutačna implementacija:** Modeli imaju više lokalnih constrainta i
validacija, ali ne postoji objedinjeni periodični pregled međudomenskih
invarijanti i povijesnih podataka.

**Identificirani problem:** Greške nastale legacy migracijom, starim importom ili
promjenom više povezanih zapisa mogu ostati nevidljive dok korisnik ne otvori
konkretnu stranicu.

**Predloženo poboljšanje:** Uvesti registry read-only pravila kvalitete, trajne
nalaze s ozbiljnošću i odgovornom ulogom te noćni tenant-aware task. Popravak
ostaje zasebna odobrena akcija.

**Razlog neizvjesnosti:** Treba odrediti početni skup pravila, prihvatljive
iznimke i što je upozorenje, a što blokirajuća greška.

**Potencijalni utjecaj:** Povjerenje u podatke, broj upozorenja, opterećenje baze
i operativni rad korisnika.

**Preporučena odluka:** Početi s malim skupom kritičnih pravila za SCD2,
tenant veze, matične brojeve i zaključane zapise.

**Pitanje za vlasnika:** Koje četiri ili pet nepravilnosti smatramo dovoljno
kritičnima da ih sustav mora provjeravati svake noći?

**Prioritet:** Visok.


