# Sigurnosne kontrole i produkcijske granice

Datum provjere: 12. prosinca 2026. Ovaj dokument povezuje stvarnu arhitekturu
projekta s priloženim sigurnosnim vodičem. Nije certifikat OWASP ASVS 5.0 L3;
formalnu ASVS provjeru s točnim ID-evima mora potvrditi neovisni pregledavatelj.

## Model prijetnji

Najvažnija imovina su zajednički identiteti, tenant članstva, sakramentalni i
obiteljski zapisi, financijski podaci, javne prijave, izvozi, e-mail OTP i
produkcijske tajne. Primarne granice povjerenja su:

1. Internet → kontrolirani TLS proxy → Django tenant određen provjerenim Hostom.
2. Django → tenant PostgreSQL schema, Redis cache/broker i SMTP.
3. Celery worker → ista tenant schema te fiksno odobreni HILP HTTPS endpoint.
4. Operater → tenant admin ili odvojeni public control-plane račun.
5. Build sustav → hashirane Python ovisnosti → neprivilegirana Docker slika.

Glavne prijetnje i provedene kontrole:

| Prijetnja | Kontrola u repozitoriju | Status |
|---|---|---|
| Cross-tenant pristup i IDOR | Aktivno tenant članstvo na svakom zahtjevu, tenant uloga u API/admin/workflow provjerama, schema izolacija | Implementirano i testirano |
| Preuzimanje računa i OTP brute force | Kod je hashiran, jednokratan, vezan uz sesiju i članstvo, ima TTL/cooldown/limit pokušaja i ujednačen javni odgovor | Implementirano; phishing-otporan MFA još nije |
| Krađa ili ponovno korištenje sesije | Host-only secure cookies u produkciji, rotacija pri loginu, opoziv članstvom, 30 min idle i 8 h apsolutni rok | Implementirano i testirano |
| XSS, clickjacking i cache curenje | Escapiranje/sanitizacija, DENY frame politika, CSP Report-Only, no-store osjetljivih odgovora | Djelomično; CSP enforcement je produkcijski gate |
| Zlonamjerni import i formula injection | 5 MB/50.000 redaka/500 stupaca, DTD/entity/depth zabrana, tekstualni XLSX i neutralizacija formula | Implementirano i testirano |
| SSRF kroz izlaznu integraciju | HILP odredište nastaje samo iz valjanog datuma, HTTPS je fiksan, redirecti su zabranjeni, odgovor je HTML do 2 MB | Implementirano i testirano |
| Curenje iz logova i grešaka | Neutralne error stranice, generičke API greške, redigirani poslovni audit, bez logiranja payload vrijednosti | Implementirano u aplikaciji; centralni sink/alerting nije |
| Kompromitacija ovisnosti ili slike | Izravne i tranzitivne verzije zaključane su SHA-256 hashovima, base image digest, non-root/no-new-privileges/cap-drop | Implementirano; potpisivanje/SBOM/provenance u CI-ju nije |
| Presretanje DB/Redis prometa | Production settings odbijaju DB bez provjere certifikata i Redis/Celery URL bez `rediss://` | Implementirano fail-closed; infrastruktura mora dati certifikate |
| Gubitak ili ransomware | Aplikacijski kod ne daje pristup backupu | Operativno nedovršeno: immutable backup, PITR i restore vježba |

Schema-per-tenant je primarna DB granica; Row-Level Security primjer iz vodiča
nije izravno primjenjiv na tenant tablice koje nisu zajedničke. Public tablice
identiteta zahtijevaju aplikacijsku membership provjeru na svakom tenant
zahtjevu, što middleware provodi zatvorenim ponašanjem.

## Produkcijski gateovi koje kod ne može sam zatvoriti

Produkcijsko puštanje nije odobreno dok vlasnik sustava ne priloži dokaz za:

- rotaciju svih tajni koje su ikada bile u Git povijesti i upravitelj tajni;
- TLS proxy bez javnog pristupa originu, točan Host i uklanjanje klijentskog
  `X-Forwarded-Proto`, limit tijela i vremena zahtjeva;
- WebAuthn/passkey ili drugi phishing-otporan MFA za privilegirane operatere te
  dokumentiran recovery i break-glass postupak;
- centralne redigirane logove, alarme za login/OTP/ovlasti/izvoz i zaseban
  append-only sigurnosni sink;
- definirane rokove čuvanja, GDPR/DPIA odluku i postupak povrede podataka;
- šifrirani PITR/immutable backup, izmjeren RPO/RTO i uspješnu restore vježbu;
- CSP izvještaje bez kršenja, uklanjanje inline skripti/stilova ili nonceove te
  prelazak s Report-Only na obvezni CSP;
- izolirani CI bez produkcijskih tajni, skeniranje tajni/ovisnosti/slike,
  SBOM, potpisan artefakt i provjeru provenancea pri deployu;
- neovisni autorizirani pregled aplikacije i infrastrukture te sanaciju svih
  kritičnih i visokih nalaza.

Svaki dokaz treba imati vlasnika, datum, okruženje, rezultat i sljedeći rok
provjere. Privremena iznimka mora imati dokumentiran rizik, kompenzacijsku
kontrolu i datum isteka.
