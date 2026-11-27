# Powapp, Mech-service i Daras koncepti te otvorena pitanja za vlasnika projekta

Ovaj dokument objedinjuje ideje iz konceptualne usporedbe projekata Powapp,
Mech-service, Daras i Župe te sva evidentirana otvorena pitanja iz dosadašnjih
zapisa refaktoriranja.
Namijenjen je kasnijoj raspravi i donošenju poslovnih i arhitekturnih odluka.

Ništa navedeno u ovom dokumentu samo po sebi nije odobrenje za implementaciju.
Prije svake funkcionalne, podatkovne, sigurnosne ili infrastrukturne promjene
potrebno je potvrditi opseg, prioritete i očekivano ponašanje.

## 1. Koncepti iz Powappa koje vrijedi razmotriti za Župu

### 1.1. Centralni servis za tenant postavke

Sve postavke tenanta trebale bi prolaziti kroz jedan tipizirani servis s:

- validacijom strukture i vrijednosti;
- dokumentiranim zadanim vrijednostima;
- tenant-aware cacheom i sigurnom invalidacijom;
- jedinstvenim API-jem za čitanje i spremanje;
- jasnim razdvajanjem javnih postavki od tajni i infrastrukturne konfiguracije.

To uključuje boje portala i Django administracije, izgled, e-mail postavke,
obavijesti, dokumente i buduće integracije. Time se sprječava da portal,
tehnička administracija i pozadinski zadaci različito interpretiraju istu
postavku.

Trenutačna polazišta:

- `core/models.py` — model `Settings` i `PlatformColor`;
- `pastoral/context_processors.py` — prosljeđivanje teme sučelju;
- `pastoral/services/admin_interface_theme.py` — sinkronizacija Django admin teme.

Preporuka: ovo je prvi kandidat za buduću implementaciju jer predstavlja
temelj za sve ostale konfigurabilne funkcionalnosti.

### 1.2. Zajednički sloj poslovnih naredbi

Svaka poslovna promjena trebala bi prolaziti kroz istu domensku naredbu bez
obzira dolazi li iz portala, API-ja, tehničke administracije, importa ili
pozadinskog zadatka:

```text
portal / API / admin / import / task
    -> poslovna naredba
    -> provjera ovlasti i validacija
    -> transakcija
    -> audit događaj
    -> opcionalni pozadinski događaj
```

Župa već ima dobru podjelu na `page_actions`, API handlere i servise. Sljedeći
korak bio bi osigurati da različiti ulazi ne implementiraju zasebno ista pravila
spremanja. HTTP i admin slojevi trebaju ostati orkestratori, dok jedno mjesto
čuva redoslijed promjena, transakcijsku granicu i poslovne invarijante.

Preporuka: uvoditi postupno, samo za konkretne tokove kod kojih trenutačno
postoji više ulaza. Ne stvarati opći framework bez stvarne potrebe.

### 1.3. Opći audit važnih poslovnih promjena

Župa već ima nepromjenjivi audit matičnih radnji u
`isprave/models.py` (`RegistryAuditEvent`). Taj koncept vrijedi proširiti na:

- financijske promjene;
- korisnike, članstva i ovlasti;
- importe i izvoze osjetljivih podataka;
- promjene tenant postavki;
- izdavanje i poništavanje službenih dokumenata;
- sigurnosno važne javne prijave;
- administrativne grupne akcije.

Audit zapis trebao bi, prema potrebi, sadržavati korisnika, tenant/župu, vrstu
događaja, cilj, vrijeme, izvorni kanal, correlation ID, ishod, promijenjena
polja i sigurne metapodatke. Lozinke, tokeni i drugi osjetljivi sadržaji ne
smiju se pohranjivati u audit.

Ne preporučuje se slijepo dodavanje `django-simple-history` na svaki model jer
Župa već ima vlastiti SCD1/SCD2 sustav. Poslovni audit i povijest stanja nisu
ista stvar; audit treba bilježiti smislene radnje, a SCD2 verzije podatkovno
stanje.

### 1.4. Sustav obavijesti i automatiziranih podsjetnika

Powapp ima konfigurabilni notifier koncept. Župa već izračunava podsjetnike u
`ured/services/reminders.py`, ali se većina njih prikazuje tek kada korisnik
otvori portal.

Vrijedi razmotriti:

- tenant postavke za uključivanje i isključivanje pojedinih obavijesti;
- pravila za rokove, prioritete i primatelje;
- periodičko izvršavanje kroz Celery Beat;
- e-mail obavijesti, a kasnije eventualno druge kanale;
- evidenciju pokušaja, uspjeha i pogrešaka slanja;
- idempotency/deduplication zaštitu od dvostrukog slanja;
- retry politiku i vidljiv operativni status;
- mogućnost pregleda zašto je pravilo aktivirano.

Dinamičke izraze pravila treba uvoditi oprezno. Za početak su sigurnije
deklarativne, tipizirane postavke za poznate vrste podsjetnika nego opći jezik
izraza koji bi korisnicima dopuštao proizvoljnu logiku.

### 1.5. Cjelovit sustav generiranja i spremanja dokumenata

Iz Powappa vrijedi preuzeti koncept odvojenog generiranja i spremanja
dokumenata. Za Župu bi budući tok mogao biti:

```text
verzionirani predložak
    -> validirani ulazni podaci
    -> pregled
    -> generiranje PDF-a
    -> nepromjenjiva izdana kopija
    -> checksum i audit izdavanja
    -> spremanje preko storage adaptera
```

Potencijalne mogućnosti:

- verzionirani predlošci i jasna objava nove verzije;
- zaključani PDF koji odgovara stvarno izdanom dokumentu;
- čuvanje snapshot podataka korištenih pri izdavanju;
- checksum radi provjere integriteta;
- audit izdavanja, ponovnog ispisa i poništavanja;
- zamjenjivi storage adapteri: lokalni disk, objektni storage, SharePoint ili
  Google Drive;
- definirana retention i backup politika.

Postojeći modeli matičnih knjiga i verzija predložaka u `isprave/models.py`
predstavljaju dobro polazište. Prije implementacije treba odlučiti što se mora
trajno čuvati, tko smije pristupiti dokumentima i koji je autoritativni format.

### 1.6. Operativni health i readiness endpointi

Powapp ima osnovni health-check. Za Župu bi bilo korisnije razdvojiti:

- `/health/live/` — Django proces odgovara;
- `/health/ready/` — baza, Redis, potrebna tenant shema i ključne ovisnosti su
  dostupne;
- zasebnu provjeru ili metriku Celery workera i periodičkih zadataka.

Endpointi ne smiju izlagati tajne, interne iznimke ni podatke o tenantima.
Readiness provjere trebaju imati kratke timeoutove i jasno definirati koje su
ovisnosti nužne za posluživanje zahtjeva.

### 1.7. Selektivna poboljšanja tehničke administracije

Iz Powappa vrijedi preuzeti samo poboljšanja koja ne ruše standardni Django
admin ugovor:

- `autocomplete_fields` za velike relacije;
- paginirane inline tablice kada broj povezanih redaka postane velik;
- filtre po rasponu datuma;
- jasne objektne ili redne akcije samo gdje imaju poslovni smisao;
- read-only povijesne/audit prikaze.

Ne treba ponovno uvoditi globalne overrideove changelista, sidebara ili
standardnih admin blokova. Standardni Django search, filteri, paginacija,
grupne akcije i permission ponašanje moraju ostati sačuvani.

## 2. Koncepti iz Mech-servicea koje vrijedi razmotriti za Župu

### 2.1. Eksplicitni statusni prijelazi i dopuštene poslovne akcije

Mech-service odvaja akcije poput pokretanja, završavanja i otkazivanja servisa
od HTTP i admin prikaza. Župa već ima više modela sa statusima — primjerice
`SacramentalEvent`, `RegisterBook`, `RegisterEntry`, `PublicSubmission` i
`BulletinIssue` — ali dopušteni prijelazi nisu svugdje izraženi kao jedna jasna
matrica poslovnih pravila.

Vrijedi razmotriti domenske naredbe poput:

```text
nacrt -> potvrđeno -> zaključano
                     -> ispravak kroz novi povezani zapis
nacrt / potvrđeno -> otkazano
```

Svaka naredba trebala bi na jednom mjestu definirati:

- iz kojih je početnih statusa dopuštena;
- potrebnu korisničku ovlast;
- obvezna polja prije prijelaza;
- povezane promjene drugih zapisa;
- transakcijsku granicu;
- audit događaj;
- je li povratak dopušten ili zahtijeva korektivni zapis.

Frontend i Django admin tada samo prikazuju akcije koje su za trenutačno stanje
dopuštene. Ne treba uvoditi generičku state-machine biblioteku ako nekoliko
jasnih servisnih funkcija i deklarativna mapa prijelaza rješavaju problem.

### 2.2. Provjera vremenskih kolizija i dostupnosti resursa

Mech-service ima koncept preklapajućih rezervacija i dostupnosti dodijeljenog
mehaničara. U Župi se sličan koncept može primijeniti na:

- raspored misa i dostupnost crkve ili kapele;
- pastoralne i bolesničke posjete;
- događaje i obveze župnika;
- termine sakramentalne priprave i slavlja;
- korištenje prostorija ili drugih zajedničkih resursa, ako se počnu voditi.

Preporučeni oblik nije jedan globalni kalendar koji automatski zabranjuje svaki
preklop. Potrebno je razlikovati:

- stvarnu zabranu spremanja;
- upozorenje koje korisnik smije potvrditi;
- informativni preklop koji je potpuno dopušten;
- preklop osobe od preklopa lokacije ili drugog resursa.

Provjera mora biti na poslužitelju i unutar odgovarajuće transakcije; vizualna
provjera u kalendaru sama nije dovoljna za konkurentne zahtjeve.

### 2.3. Schema-driven obrasci i verzionirana pravila polja

Mech-service koristi JSON sheme za dinamična polja i strukturirane obrasce.
Župa već ima `RegisterTemplateVersion.field_schema`, `validation_schema` i
`print_configuration`, pa je arhitekturni temelj već prisutan.

Ovaj koncept može omogućiti da objavljena verzija predloška definira:

- koja se polja prikazuju;
- vrstu i obveznost polja;
- dopuštene vrijednosti;
- pomoćni tekst i redoslijed;
- poslužiteljsku validaciju;
- pravila ispisa;
- migraciju ili kompatibilno čitanje starijih verzija.

Važno je da JSON shema ne bude samo generator HTML-a. Poslužitelj mora
validirati payload prema točnoj objavljenoj verziji, a izdani zapis mora trajno
znati prema kojoj je verziji nastao. Prva primjena trebala bi biti ograničena na
jednu jasno odabranu domenu, najvjerojatnije verzionirane matične ili dokumentne
predloške.

### 2.4. Tipizirani privitci i dokazni materijal

Mech-service fotografije veže uz poslovni zapis te ih razvrstava po vrsti i
fazi. U Župi bi opći model privitka mogao služiti za:

- skenirane priloge uz matične zapise;
- dokumente zaprimljene javnom prijavom;
- račune i potvrde uz financijske zapise;
- priloge uz zapisnik vijeća ili uredski zadatak;
- izdane dokumente i njihove popratne datoteke.

Privitak bi trebao imati tenant/župu, vlasnički zapis, kategoriju, naziv,
MIME-tip, veličinu, checksum, vrijeme, korisnika i storage ključ. Za osjetljive
dokumente treba definirati prava čitanja, retention, audit pristupa i postupak
brisanja. Datoteke se ne bi smjele premještati u signalima koji ovise o
trenutačnom HTTP requestu; putanja i storage moraju biti određeni eksplicitnim
servisom.

### 2.5. Stavke dokumenta i nepromjenjivi financijski snapshot

Mech-service modelira pojedinačne stavke cijene uz glavni servis. Koncept je
koristan za račune, obveze, uplate i eventualne službene dokumente u Župi:

- opis stavke;
- količina i jedinica mjere;
- jedinična cijena;
- popust;
- porezna stopa kada je primjenjiva;
- izračunati iznos i valuta;
- stabilan redni broj stavke.

Kod nacrta se ukupni iznos može izračunavati iz stavki. Nakon izdavanja ili
zaključavanja dokument treba sačuvati snapshot iznosa i pravila korištenih pri
izračunu kako kasnija promjena cjenika ili postavki ne bi promijenila povijesni
dokument. Novčani izračuni moraju koristiti `Decimal`, ne `float`.

### 2.6. Kontekstualno ograničeni izbori u obrascima

Mech-service filtrira dostupne povezane objekte prema ulozi i aktivnosti.
Župa može isti koncept koristiti tako da obrasci nude samo zapise koje korisnik
smije povezati i koji pripadaju trenutačnom tenantu/župi. To je korisno za osobe,
obitelji, knjige, godine knjige, lokacije, korisnike i kategorije.

Filtrirani izbor poboljšava korisničko iskustvo, ali nije zamjena za sigurnosnu
provjeru pri spremanju. Isti tenant, permission i status uvjeti moraju se
ponovno provjeriti u poslovnoj naredbi.

### 2.7. Što iz Mech-servicea ne treba kopirati

Pregled je pronašao i obrasce koje ne treba prenositi u Župu:

- spremanje trenutačnog requesta u thread-local i korištenje iz modelskih
  signala;
- mijenjanje globalnog `django.conf.settings` objekta tijekom slanja e-maila;
- premještanje tenant datoteka kroz `post_save` signal uz privremeno odspajanje
  i ponovno spajanje signala;
- zajedničku privremenu lozinku spremljenu kao sistemski parametar;
- široke `except` blokove koji skrivaju uzrok greške;
- destruktivne akcije bez jasne metode, CSRF granice i provjere ovlasti;
- generiranje poslovnih brojeva pomoću `count() + 1`, što nije sigurno pri
  paralelnim zahtjevima;
- oslanjanje na custom Django admin kao jedino mjesto poslovne logike;
- preuzimanje paketa i admin overrideova bez konkretne potrebe;
- kopiranje koda bez karakterizacijskih testova — `services/tests.py` u
  pregledanom projektu praktično je prazan.

Vrijedi preuzeti domenske ideje, ali ih implementirati kroz postojeću sigurniju
arhitekturu Župe: tenant-aware servise, transakcije, eksplicitne ovlasti, audit i
regresijske testove.

## 3. Koncepti iz Darasa koje vrijedi razmotriti za Župu

### 3.1. Katalog pozadinskih poslova i evidencija svakog izvršenja

Daras odvojeno modelira posao, zadatak, tok i izvršni mehanizam. Župi nije
potreban generički orkestrator te razine, jer već ima Celery i
`django-celery-beat`, ali vrijedi preuzeti operativni koncept vidljivog posla i
njegovih izvršenja.

Za važnije pozadinske zadatke korisno je imati mali tenant-aware zapis izvršenja
s podacima kao što su:

- stabilni kod posla i Celery task ID;
- tenant shema i eventualna župa;
- izvor okidanja: raspored, korisnik, admin akcija ili drugi posao;
- correlation/idempotency ključ;
- status `queued`, `running`, `succeeded`, `failed`, `retrying` ili `cancelled`;
- broj pokušaja te vrijeme čekanja, početka i završetka;
- siguran sažetak parametara i rezultata;
- redigirana poruka greške bez osobnih podataka i tajni;
- poveznica na poslovni objekt ili import/export batch.

Ne treba spremati cijeli payload javne prijave, sadržaj dokumenta ili vjerodajnice
u Celery rezultat i zapis izvršenja. Za takve poslove task treba dobiti ID zapisa,
a podatke učitati unutar ispravne tenant sheme.

### 3.2. Ovisnosti, idempotency i ponovljiva izvršenja

Daras tokovi opisuju prethodne korake i redoslijed. U Župi je dovoljno koristiti
Celery `chain`, `group` ili eksplicitno sljedeći task samo gdje stvarno postoji
ovisnost, primjerice:

```text
uvoz liturgijskog kalendara
    -> osvježavanje primary oznaka
    -> dohvat HILP čitanja
    -> kontrola potpunosti godine
```

Svaki task mora biti siguran za ponavljanje. To znači stabilan idempotency ključ,
`get_or_create`/upsert ili provjeru već obrađenog stanja, transakciju oko lokalne
promjene i zabranu slanja iste obavijesti dvaput. Retry ne smije pretvoriti
djelomičan uspjeh u duplikat.

### 3.3. Staging, pregled i odobrenje prije objave podataka

Daras koristi draft/candidate zapise i zasebno odobrenje prije prijenosa u
autoritativni zapis. Taj koncept je posebno koristan za:

- velike ili osjetljive importe;
- javne prijave prije pretvaranja u osobu ili sakramentalni događaj;
- izmjene službenih predložaka;
- masovne korekcije matičnih ili financijskih podataka;
- podatke preuzete iz vanjskog izvora.

Postojeći tehnički import već ima dry-run i eksplicitnu potvrdu. Sljedeća razina,
ako je poslovno potrebna, bila bi trajni `ImportBatch` s redovima, greškama,
sažetkom, osobom koja je učitala podatke i osobom koja ih je odobrila. To ne
treba uvoditi za svaki mali import, nego za operacije kod kojih je potreban trag,
odvojeno odobrenje ili nastavak nakon prekida.

### 3.4. Periodične provjere kvalitete podataka

Daras je usmjeren na inventar, pravila kvalitete, statistiku i ponovni pregled.
U Župi je korisna jednostavnija verzija: skup čitljivih domenskih provjera koje
se mogu pokrenuti ručno ili rasporedom i proizvesti nalaze bez automatskog
mijenjanja podataka.

Primjeri provjera:

- više otvorenih SCD2 verzija istog poslovnog identiteta;
- veze između zapisa različitih župa ili tenant shema;
- matični zapis bez knjige, godine, predloška ili povezanog događaja;
- nelogičan sljedeći broj matične knjige ili duplicirani broj;
- zaključani/objavljeni zapis koji je naknadno promijenjen;
- aktivna članstva izvan razdoblja valjanosti;
- financijski zapis u kojem su plaćeni iznos, ukupno i status nedosljedni;
- javna prijava zaglavljena u prijelaznom statusu;
- liturgijska godina s nedostajućim danima, primary zapisom ili čitanjima;
- dokument ili budući privitak bez storage objekta i obratno.

Nalaz treba imati kod pravila, ozbiljnost, tenant, objekt, vrijeme prvog i zadnjeg
opažanja, status rješavanja i odgovornu ulogu. Provjera ne smije tiho popravljati
osjetljive podatke; automatski popravci moraju biti zasebne, eksplicitno odobrene
naredbe.

### 3.5. Vlasništvo nad podacima i nalazima

Daras razlikuje osobe odgovorne za podatke i obradu nalaza. U Župi se isto može
postići bez nove složene organizacijske hijerarhije, koristeći postojeći
`ParishMembership` i uloge.

Svaka vrsta obavijesti ili nalaza može imati odgovornu ulogu:

- župnik/upravitelj za kanonske i matične odluke;
- župni ured za javne prijave, osobe i dokumente;
- financije za račune, dugovanja i izvještaje;
- revizor za pregled audita i financijskih nepravilnosti;
- tehnički administrator za neuspjele integracije, import i storage.

Potrebno je razlikovati osobu koja je vlasnik poslovne odluke od tehničkog
primatelja alarma.

### 3.6. Rasporedi s kalendarskim pravilima

Daras podržava složene rasporede, radne i neradne dane te ovisnosti. Župi za
početak nije potreban vlastiti jezik rasporeda. `django-celery-beat` treba ostati
izvor rasporeda, a tenant postavke mogu odrediti vrijeme, vremensku zonu,
uključenost i pragove pojedinog posla.

Složenije pravilo poput „pošalji prethodnog radnog dana” ima smisla tek kada je
definiran autoritativni kalendar neradnih dana. Liturgijski kalendar nije isto
što i radni kalendar i ne smije se koristiti kao zamjena.

### 3.7. Konfigurabilne metrike i dashboard sažeci

Daras gradi standardizirane dashboard metrike i izvještaje. Župa već ima
koristan dashboard; dodatni koncept vrijedi primijeniti samo kada podaci narastu:

- stabilni kod metrike;
- vrijednost, razdoblje i vrijeme izračuna;
- tenant/župa;
- poveznica na izvorni detaljni prikaz;
- prag upozorenja;
- informacija je li vrijednost aktualna ili zastarjela.

Za male tenant skupove metrike je bolje računati izravno. Pozadinsko
preagregiranje treba uvesti tek nakon mjerenja sporih upita ili potrebe za
povijesnim trendovima.

### 3.8. Hijerarhijski godišnji pastoralni i financijski plan

Daras ima hijerarhijske planove, sudionike, metrike i vrijednosti po razdoblju.
U Župi bi sličan, ali mnogo jednostavniji koncept mogao podržati godišnji
pastoralni plan ili proračun vijeća:

- cilj ili programsko područje;
- odgovorna osoba ili vijeće;
- planirani datum i status;
- planirani i ostvareni iznos;
- mjesečni/kvartalni napredak;
- povezani zadaci, događaji i dokumenti.

Ovo je nova poslovna funkcionalnost, ne tehnički refaktor. Ne treba je graditi
bez potvrde da sadašnji kalendar, zadaci i financijski izvještaji nisu dovoljni.

### 3.9. Što iz Darasa ne treba kopirati

- puni generički job/task/engine/flow sustav kada Celery već rješava izvršenje;
- mogućnost spremanja proizvoljnog izvršnog koda ili nesigurnih parametara u
  bazu;
- duplicirane SCD i admin baze po Django aplikacijama;
- velika nasljeđivanja i dinamičke controllere bez jasne potrebe;
- masovne custom admin overrideove koji bi ponovno pregazili Django changelist;
- automatske popravke podataka skrivene unutar provjere kvalitete;
- složeni rasporedni jezik prije nego što postoje stvarne poslovne potrebe;
- ovisnost o dashboard snapshotima prije nego što je izmjeren problem upita.

## 4. Potencijalni Celery poslovi za Župu

Župa već ima Celery worker, Redis, `django-celery-beat` i tenant-aware taskove.
Postojeći poslovi su slanje obavijesti javne prijave, uvoz liturgijskog
kalendara, dohvat HILP čitanja i masovno brisanje liturgijskih zapisa.

### 4.1. Pravila za sve buduće taskove

Svaki task treba:

- primiti `schema_name` i ući u tenant kontekst prije ORM upita;
- primati ID zapisa umjesto cijelog osjetljivog payloada gdje god je moguće;
- imati idempotency ključ i biti siguran za retry;
- koristiti `transaction.atomic()` samo oko kratke lokalne promjene;
- vanjske mrežne pozive držati izvan dugotrajne DB transakcije;
- imati ograničene retrye s exponential backoffom i jitterom;
- razlikovati prolaznu grešku od trajno nevaljanih podataka;
- redigirati osobne podatke, sadržaj prijava, tokene i vjerodajnice iz logova;
- zapisati sažetak izvršenja i mjerljive brojače;
- imati timeout i razumnu veličinu batcha;
- koristiti tenantovu vremensku zonu za poslovni datum.

### 4.2. Poslovi koje projekt već ima, ali ih treba operativno ojačati

| Posao | Okidač | Preporučeno poboljšanje | Prioritet |
| --- | --- | --- | --- |
| `send_public_submission_task` | Nakon spremljene javne prijave | Slati ID prijave umjesto sadržaja, dodati delivery zapis, Celery retry i deduplikaciju. Trenutačno task hvata iznimku i vraća `ok=False`, pa worker nema automatski retry. | Visok |
| `import_calendar_package_task` | Ručna admin akcija, kasnije godišnji raspored | Evidencija izvršenja, lock po tenant/godina/provider i siguran nastavak nakon prekida. | Srednji |
| `fill_calendar_readings_task` | Nakon uvoza ili ručno | Rate limit prema HILP-u, retry po danu/batchu, checkpoint i sažetak nedostajućih čitanja. | Srednji |
| `delete_calendar_entries_task` | Velika admin akcija | Audit inicijatora, job status i zaštita da retry ne obriše naknadno dodane zapise izvan izričitog skupa ID-eva. | Srednji |

### 4.3. Preporučeni poslovi prve faze

| Predloženi task | Raspored/okidač | Svrha i idempotency | Prioritet |
| --- | --- | --- | --- |
| `deliver_pending_notifications` | Svakih 5–15 minuta | Isporučuje već stvorene notification zapise. Jedinstveni ključ `(tenant, event, channel, recipient)` sprječava duplikate. | Visok, nakon odluke OPEN-009 |
| `retry_failed_deliveries` | Svakih 15–30 minuta | Ponovno pokušava samo prolazne greške do zadanog maksimuma; trajne greške ostavlja za ručni pregled. | Visok |
| `cleanup_expired_otp_challenges` | Dnevno | U batchu briše ili anonimizira istekle/iskorištene OTP zapise prema sigurnosnoj politici. Granica vremena čini posao ponovljivim. | Visok |
| `scan_due_reminders` | Jednom dnevno po tenantovoj vremenskoj zoni | Pretvara postojeće izvore podsjetnika u trajne, deduplicirane notification događaje; ne šalje izravno. | Visok, nakon modela obavijesti |
| `run_tenant_integrity_checks` | Noću | Pokreće read-only pravila kvalitete i otvara/zatvara nalaze prema stabilnom kodu pravila i objekta. Ne popravlja podatke. | Visok |
| `cleanup_job_execution_history` | Tjedno/mjesečno | Briše ili agregira tehničke rezultate prema retention politici, ali zadržava poslovni audit. | Srednji |

### 4.4. Poslovi druge faze

| Predloženi task | Raspored/okidač | Svrha | Preduvjet |
| --- | --- | --- | --- |
| `prepare_next_liturgical_year` | Jednom godišnje, dovoljno prije nove godine | Uvozi sljedeću liturgijsku godinu i pokreće kontrolu potpunosti. | Dogovoriti provider i datum pokretanja |
| `refresh_missing_liturgical_readings` | Noću/tjedno samo za praznine | Dopunjuje nedostajuća čitanja umjesto ponovne obrade cijele godine. | Pravila vanjskog API-ja i cache |
| `send_daily_office_digest` | Jutarnji termin po tenantu | Sažetak novih prijava, današnjih obveza, posjeta, sakramenata i dospjelih računa. | Pravila primatelja i opt-out |
| `send_upcoming_event_notifications` | Dnevno | Najave sakramenata, pogreba, posjeta i vijeća prema konfiguriranim pragovima. | Sustav obavijesti |
| `send_finance_due_notifications` | Dnevno/tjedno | Dospjeli računi i dugovanja odgovornoj financijskoj ulozi; ne šalje vjernicima bez posebne odluke. | Poslovna i privacy pravila |
| `expire_or_flag_memberships` | Dnevno | Označava za pregled članstva kojima istječe valjanost; automatska promjena statusa samo ako je tako odlučeno. | Odluka o lifecycleu članstva |
| `public_submission_retention` | Dnevno/tjedno | Anonimizira ili briše prijave kojima je istekao potvrđeni rok čuvanja. | OPEN-005 i pravna politika |
| `generate_document_pdf` | Na zahtjev | U pozadini generira PDF, checksum i nepromjenjivi artefakt. | Sustav dokumenata i storage |
| `scan_uploaded_attachment` | Nakon uploada | Provjera vrste, veličine i eventualno malware skeniranje prije dostupnosti. | Model privitka i scanner |
| `process_import_batch` | Nakon potvrđenog velikog importa | Obrađuje redove u batchu, bilježi napredak i omogućuje siguran nastavak. | Trajni ImportBatch model |
| `build_large_export` | Na zahtjev | Izrađuje veliki export izvan HTTP zahtjeva i daje vremenski ograničeno preuzimanje. | Storage i export retention |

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

### 4.6. Što ne treba izvršavati kroz Celery

- primarne sigurnosne provjere ovlasti i validaciju prije HTTP odgovora;
- kratke transakcijske promjene kod kojih korisnik mora odmah znati ishod;
- baze podataka i storage backup — to pripada infrastrukturi i mora raditi čak i
  kada Django/Celery ne radi;
- migracije baze i tenant shema bez kontroliranog deployment procesa;
- beskonačne ili nekontrolirane sinkronizacije vanjskih sustava;
- taskove koji nose cijele osjetljive prijave ili dokumente kroz Redis broker;
- tihe automatske ispravke matičnih, financijskih ili kanonskih podataka.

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

### OPEN-004 — Dopušteni HTML u župnom listiću

**Lokacija:**

- `liturgija/templates/liturgija/listic/`
- servis za izradu župnog listića
- mjesta na kojima se spremljeni HTML renderira uz `safe`

**Trenutačna implementacija:** Spremljeni rich-HTML sadržaj prikazuje se uz
Django `safe`. Klijentska obrada nije sigurnosna granica.

**Identificirani problem:** Bez poslužiteljske sanitizacije zlonamjeran ili
slučajno neispravan HTML može proizvesti XSS ili pokvariti prikaz. Prestroga
sanitizacija može ukloniti elemente potrebne za postojeći dizajn listića.

**Predloženo poboljšanje:** Definirati poslužiteljski allowlist HTML elemenata,
atributa i URL protokola; sanitizirati pri spremanju ili kontroliranom
renderiranju te dodati vizualne i sigurnosne regresijske testove.

**Razlog neizvjesnosti:** Nije dogovoreno koje oblikovanje, ugrađeni sadržaji,
slike, tablice i stilovi moraju ostati dopušteni.

**Potencijalni utjecaj:** Sigurnost, izgled listića, postojeći spremljeni sadržaj
i kompatibilnost editora.

**Preporučena odluka:** Napraviti inventar stvarnog HTML-a, iz njega izvesti
minimalni allowlist i testirati prikaz prije uključivanja sanitizacije.

**Pitanje za vlasnika:** Koje HTML mogućnosti korisnik mora imati u župnom
listiću — samo osnovno oblikovanje ili i slike, tablice, linkove, inline stilove
i ugrađene sadržaje?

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

### OPEN-008 — Opseg centralnog servisa postavki

**Pitanje za vlasnika:** Treba li centralni servis u prvoj fazi obuhvatiti samo
vizualne tenant postavke ili odmah i e-mail, obavijesti, dokumente i storage?

**Preporuka:** Početi vizualnim postavkama i općim tipiziranim API-jem, a ostale
domene uključivati postupno.

**Prioritet:** Visok.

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

### OPEN-018 — Evidencija izvršenja pozadinskih poslova

**Lokacija:**

- `zupa/celery.py`
- `pastoral/tasks.py`
- `liturgija/tasks.py`
- budući zajednički operativni model izvršenja

**Trenutačna implementacija:** Celery izvršava postojeće taskove, a rezultat je
primarno dostupan kroz Redis backend i logove. Ne postoji tenant-aware poslovni
pregled svih važnih izvršenja, pokušaja i povezanih objekata.

**Identificirani problem:** Redis rezultat je privremen i nije dovoljan za audit,
podršku ni objašnjenje korisniku zašto slanje, import ili generiranje nije
završilo. S druge strane, trajno spremanje svakog beznačajnog taska može brzo
stvoriti veliku tablicu.

**Predloženo poboljšanje:** Uvesti mali `BackgroundJobRun` ili sličan model samo
za poslovno važne taskove, s redigiranim parametrima, tenantom, statusom,
pokušajima, vremenima, correlation ključem i sažetkom rezultata.

**Razlog neizvjesnosti:** Treba odlučiti koji taskovi zahtijevaju trajnu
evidenciju, koliko dugo je čuvati i tko je smije vidjeti.

**Potencijalni utjecaj:** Operativni nadzor, storage baze, privatnost, tehnička
administracija i podrška korisnicima.

**Preporučena odluka:** Trajno pratiti e-mail isporuke, velike importe/izvoze,
generiranje dokumenata i liturgijske uvoze; ne pratiti svaki mali interni task.

**Pitanje za vlasnika:** Koja izvršenja korisnik mora moći vidjeti u portalu ili
tehničkoj administraciji i koliko dugo čuvamo njihove rezultate?

**Prioritet:** Visok.

### OPEN-019 — Pouzdano slanje e-maila javne prijave

**Lokacija:**

- `pastoral/tasks.py`
- `sakramenti/services/public_forms.py`
- `pastoral/services/mail.py`

**Trenutačna implementacija:** Servis prosljeđuje tasku primatelja, predložak i
kontekst poruke. Task hvata sve iznimke i vraća `ok=False`, zbog čega Celery ne
pokreće automatski retry.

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

### OPEN-022 — Automatska priprema liturgijske godine

**Lokacija:**

- `liturgija/tasks.py`
- `liturgija/services/liturgical_imports.py`
- `liturgija/services/liturgical_hilp.py`
- `liturgija/services/liturgical_romcal.py`

**Trenutačna implementacija:** Uvoz godine i dopuna HILP čitanja mogu se
pokrenuti kroz tehničku administraciju, ali nije definirana automatska godišnja
politika ni postupak za djelomično neuspjelu godinu.

**Identificirani problem:** Nova godina može doći bez potpunog kalendara ili
čitanja, a potpuno ponovno punjenje stvara nepotreban mrežni promet.

**Predloženo poboljšanje:** Rasporedom pripremiti sljedeću godinu, zaključati
jedno izvršenje po tenant/provider/godina, dopunjavati samo praznine i nakon toga
pokrenuti kontrolu potpunosti.

**Razlog neizvjesnosti:** Treba potvrditi autoritativni provider, mjesec u kojem
su podaci dovoljno stabilni te pravila za ručne lokalne iznimke.

**Potencijalni utjecaj:** Liturgijski prikaz, HILP opterećenje, lokalne svetkovine
i korisničke ručne korekcije.

**Preporučena odluka:** Automatizirati tek nakon što je uvoz jedne pune godine
idempotentan i ima jasan izvještaj o razlikama.

**Pitanje za vlasnika:** U kojem mjesecu treba automatski pripremiti sljedeću
liturgijsku godinu i smije li automatika prebrisati lokalne ručne izmjene?

**Prioritet:** Srednji.

### OPEN-023 — Asinkroni veliki importi i izvozi

**Lokacija:**

- `core/admin_imports.py`
- `core/admin_import_forms.py`
- svi modeli uključeni u tehnički import/export

**Trenutačna implementacija:** Import ima mapiranje, dry-run i potvrdu, a velike
liturgijske admin akcije već prelaze na Celery prema pragu. Opći import/export
još je vezan uz HTTP tok.

**Identificirani problem:** Velike datoteke mogu prekoračiti timeout, a nakon
prekida nema trajnog batcha s napretkom i mogućnošću sigurnog nastavka.

**Predloženo poboljšanje:** Nakon izmjerene potrebe uvesti `ImportBatch` /
`ExportArtifact`, pohraniti datoteku izvan sessiona, obraditi je u batchu i
prikazati status, greške i audit odobrenja.

**Razlog neizvjesnosti:** Nisu poznate realne veličine datoteka, prihvatljivi
timeout i treba li odvojeno odobrenje za pojedine modele.

**Potencijalni utjecaj:** Storage, privatnost, tehnička administracija, UX,
rollback i opterećenje workera.

**Preporučena odluka:** Prvo bilježiti veličinu i trajanje stvarnih importa;
asinkroni tok uvoditi iznad potvrđenog praga.

**Pitanje za vlasnika:** Koliko redaka imaju najveći očekivani importi i izvozi
te koji modeli zahtijevaju odobrenje druge osobe prije spremanja?

**Prioritet:** Srednji.

### OPEN-024 — Godišnji pastoralni plan i proračun

**Lokacija:** Buduća funkcionalnost koja bi povezala `ured`, `financije`,
vijeća, kalendar i zadatke.

**Trenutačna implementacija:** Župa ima kalendar, zadatke, vijeća i financijske
izvještaje, ali nema jedinstveni hijerarhijski godišnji plan s ciljevima,
odgovornima i ostvarenjem po razdoblju.

**Identificirani problem:** Nije poznato postoji li stvarna potreba koju sadašnji
moduli ne rješavaju. Kopiranje Daras plan modela bilo bi prekomjerno bez jasnog
župnog procesa.

**Predloženo poboljšanje:** Ako postoji potreba, najprije dokumentirati stvarni
godišnji proces župe i napraviti minimalni model cilja, odgovorne osobe, roka,
proračuna i povezanih zadataka.

**Razlog neizvjesnosti:** Riječ je o novoj poslovnoj funkcionalnosti.

**Potencijalni utjecaj:** Navigacija, ovlasti, vijeća, financije, dashboard i
novi periodični izvještaji.

**Preporučena odluka:** Ne implementirati dok vlasnik ne potvrdi stvarni proces
i korisnike modula.

**Pitanje za vlasnika:** Vodi li župa danas godišnji pastoralni ili financijski
plan izvan aplikacije i koje informacije iz tog procesa moraju biti u sustavu?

**Prioritet:** Nizak do srednji.

### OPEN-025 — Rasporedi, vremenske zone i neradni dani po tenantu

**Lokacija:** `django_celery_beat`, tenant postavke i budući notification/job
servisi.

**Trenutačna implementacija:** Projekt ima jednu aplikacijsku vremensku zonu i
database scheduler. Nije definiran tenant ugovor za vrijeme dnevnog sažetka,
tihe sate, neradne dane ili ponašanje nakon propuštenog rasporeda.

**Identificirani problem:** Periodični posao može se izvršiti u neprikladno
vrijeme, poslati višestruki sažetak nakon restarta ili pogrešno tretirati blagdan
kao radni dan.

**Predloženo poboljšanje:** U tenant postavke dodati samo potrebne parametre:
vremensku zonu, vrijeme slanja, uključene dane i catch-up politiku. Ne graditi
opći jezik rasporeda.

**Razlog neizvjesnosti:** Nisu definirana očekivanja za različite župe i vrste
obavijesti.

**Potencijalni utjecaj:** Obavijesti, Celery Beat, korisničko iskustvo i
idempotency periodičkih poslova.

**Preporučena odluka:** Zadržati Europe/Zagreb kao zadano i konfigurirati samo
poslove koji komuniciraju s korisnikom.

**Pitanje za vlasnika:** Treba li svaka župa moći odabrati vrijeme dnevnih
obavijesti i treba li propušteni posao nakon prekida biti izvršen ili preskočen?

**Prioritet:** Srednji.

## 8. Obvezni format za buduća otvorena pitanja

Za svako novo neriješeno pitanje treba zabilježiti:

### Question ID

Jedinstveni identifikator, primjerice `OPEN-026`.

### Location

Točne relevantne putanje datoteka i reference na kod.

### Current implementation

Kako kod trenutačno radi.

### Identified problem

Zašto je poboljšanje potrebno ili vrijedno rasprave.

### Proposed improvement

Što bi se precizno promijenilo.

### Reason for uncertainty

Zašto promjena nije sigurna bez odluke vlasnika.

### Potential impact

Mogući utjecaj na poslovnu logiku, funkcionalnost, performanse, podatke,
sigurnost ili izgled.

### Recommended decision

Jasna preporuka gdje je moguće.

### Question for the owner

Jedno konkretno pitanje potrebno za donošenje odluke.

### Priority

Visok / srednji / nizak.

## 9. Izvori objedinjenog zapisa

- `docs/refactoring-2026-11-27.md`
- `docs/refactoring-audit.md`
- `ARHITEKTURA.md`
- izvorni zahtjev za autonomni refaktor, posebno obvezna sekcija otvorenih
  pitanja i struktura završnog izvještaja;
- konceptualna usporedba projekata Powapp i Župe provedena 27. studenoga 2026.;
- read-only pregled projekta `C:\Users\mateo\projects\mech-service`, posebno
  `services/actions/service_actions.py`, `services/models/field_schemas.py`,
  `services/models/model_services.py`, `services/admin/`, `services/views/`,
  middleware, signali i testni status;
- read-only pregled projekta `C:\Users\mateo\projects\daras`, posebno modeli i
  resursi u `app/mod_jpr`, draft/review/approval tokovi i provjere u
  `app/mod_dqt`, health check, dashboard metrike, planovi u `app/mod_cst` i
  validacija prijevoda;
- pregled postojeće Celery infrastrukture i kandidata u Župi:
  `zupa/celery.py`, `zupa/settings/base.py`, `docker-compose.yml`,
  `pastoral/tasks.py`, `liturgija/tasks.py`, `ured/services/reminders.py`,
  javne prijave, OTP, dokumenti, financije i tenant modeli.

