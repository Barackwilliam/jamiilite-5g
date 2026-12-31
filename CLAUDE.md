# CLAUDE.md — JamiiLite 5G

Faili hili ni "kumbukumbu" ya project. Linasomwa kiotomatiki mwanzoni mwa kila session. Ni chanzo kikuu cha ukweli kuhusu project hii: lisome kwanza, liamini, na liweke likiwa sahihi.

## 🔒 SHERIA ZA KUDUMU (Claude: soma na fuata hizi kila session)

### A. Mwanzo wa session
- Soma faili hili lote kabla ya kufanya kitu chochote.
- Kama sehemu zilizo chini bado zina [placeholders]: project hii haijaandikiwa bado. Chunguza code (folders, package.json/requirements, config files), jaza kila sehemu, commit na push, kisha nieleze kwa ufupi ulichojaza.
- Kama faili tayari limejazwa: nieleze kwa mistari 3-5 hali ilivyo sasa na hatua inayofuata, kisha niulize tuanze na nini. Usianze kazi kabla sijajibu.
- Usisome files nyingi bila sababu. Soma tu zinazohitajika kwa kazi iliyopo, ili kuokoa token.

### B. Wakati wa kazi
- Fuata Maamuzi muhimu na Conventions zilizo hapa chini. Usizijadili upya bila sababu.
- Ukitaka kufanya kitu kinachopingana na faili hili, niulize kwanza.
- Kabla ya mabadiliko makubwa (kufuta files, kubadilisha database schema, kubadilisha stack, ku-install dependencies mpya), nieleze mpango kwa ufupi na usubiri nikubali.
- Kazi ikiwa na hatua nyingi, fanya hatua moja baada ya nyingine na uthibitishe kila moja inafanya kazi.
- Majibu yawe mafupi na ya moja kwa moja. Usirudie code nzima kama umebadilisha mistari michache tu.

### C. Ku-update faili hili (kiotomatiki)
- Kila unapokamilisha kazi kamili (feature, bug fix, refactor, au badiliko la muundo), update faili hili KABLA ya ku-commit, na mabadiliko yake yaingie kwenye commit ile ile.
- Sehemu za ku-update:
  - Hali ilivyo sasa: ongeza kilichokamilika, ondoa kilichopitwa na wakati.
  - Hatua zinazofuata: futa zilizokamilika, ongeza mpya, panga kwa kipaumbele.
  - Maamuzi muhimu: ongeza uamuzi mpya pamoja na sababu (mstari mmoja).
  - Bugs zinazojulikana: ongeza mpya, futa zilizotatuliwa.
  - Stack / Muundo / Commands / Env vars: ikiwa zimebadilika.
- Usi-update kwa kila badiliko dogo (typo, mstari mmoja). Ni kwa kila kazi iliyokamilika tu.
- Nikisema "tumemaliza", fanya update ya mwisho, commit, push, kisha nionyeshe kwa ufupi ulichobadilisha.

### D. Ubora wa faili hili
- Andika hali ya sasa tu, sio historia ("leo tulifanya…" hapana).
- Lisizidi mistari ~200. Likikaribia, fupisha na ondoa maelezo yaliyopitwa na wakati.
- Usiguse sehemu ambazo hazijabadilika.
- KAMWE usiweke password, API keys, tokens, au data binafsi humu.

### E. Git
- Commit messages ziwe wazi, kwa mfano: `feat: ongeza login ya Google`, `fix: rekebisha hesabu ya bei`.
- Usi-push kwenye main moja kwa moja kama project inatumia branches. Angalia sehemu ya Conventions.
- Usi-commit .env au files zenye siri.

## 📌 Project ni nini
JamiiLite 5G (wifi.jamiitek.co.tz) ni SaaS ya Tanzania kwa wamiliki wa WiFi hotspot wenye router ya MikroTik. Wateja wao wananunua vifurushi kwa simu (Pesapal) kwenye ukurasa wa hotspot, wanaunganishwa na kukatwa wenyewe muda ukiisha. Mmiliki anaona mauzo, vocha na salio kwenye dashboard, na analipa ada ya mwezi (siku za bure kwanza).

## 🛠️ Tech stack
- Lugha: Python 3.13, HTML/CSS/JS (bila framework ya frontend)
- Frontend: Django templates, CSS na JS za kawaida (`static/`, `ui/static/ui/`)
- Backend: Django 5.2, gunicorn (gthread), whitenoise (Brotli), Django REST Framework (API ya app, token)
- Database: Supabase Postgres (session pooler, port 5432; region us-east-1)
- Faili (logo, media): Supabase Storage kupitia django-storages S3
- Auth: Django auth (mmiliki = User + `core.Owner`; Super Admin = superuser)
- Hosting / Deploy: Render (service `jamiilite`, region virginia, Blueprint `render.yaml`), Cloudflare mbele ya domain
- Huduma za nje: Pesapal (Airtel Money, Mixx by Yas, Visa, Amex), Firebase Cloud Messaging (arifa za app, bure), Sentry (si lazima), RouterOS ya MikroTik (7.15+)
- PDF: reportlab (vocha), Playwright (mwongozo `docs/guide/build.py`, nje ya production tu)

## 📁 Muundo wa project
- `config/` — settings, urls, wsgi, test runner (majaribio yanaendeshwa kwa Kiswahili kama msingi)
- `core/` — models kuu (Owner, Router, Package, PlatformConfig), `config.py` (mipangilio iliyohifadhiwa kwenye cache), healthz
- `dashboard/` — dashboard ya mmiliki: routers, vifurushi, vocha (PDF), mauzo, salio, usajili, signup/login
- `portal/` — ukurasa wa hotspot kwa wateja (`/p/<router>/`): vifurushi, malipo, vocha
- `billing/` — malipo (Pesapal), vocha, salio/kutoa pesa, usajili wa mmiliki
- `radius/` — mstari wa usanidi wa MikroTik (`routeros.py`), check-in za router, usawazishaji wa vocha
- `control/` — Super Admin (`/control/`): wamiliki, kutoa pesa, routers, mipangilio ya jukwaa, tangazo
- `pages/` — website ya nje: mwanzo, mahitaji, mwongozo, makala, masharti/faragha, SEO, sitemap
- `api/` — API ya JSON ya app ya simu (`/api/v1/`, token); maelezo: `docs/API.md`
- `ui/` — base ya app, middleware za lugha/cache, template tags (`icon`, `flag`, `lang_href`), app.css/auth.css
- `locale/en`, `locale/sw` — tafsiri (msgid ni Kiswahili; sw ni nakala ya utambulisho)
- `static/` — css, js, fonts, img, `docs/` (PDF za mwongozo)
- `deploy/` — chaguo la GCP kwa RADIUS (si lazima); `docs/DEPLOY.md` — maelekezo ya deploy

## ▶️ Jinsi ya ku-run
```
python -m venv .venv && .venv/bin/pip install -r requirements.txt
DEBUG=True DATABASE_URL=sqlite:////tmp/jamii.sqlite3 DB_SSL_REQUIRE=False .venv/bin/python manage.py migrate
DEBUG=True DATABASE_URL=sqlite:////tmp/jamii.sqlite3 DB_SSL_REQUIRE=False .venv/bin/python manage.py runserver
DEBUG=True DATABASE_URL=sqlite:////tmp/jamii.sqlite3 DB_SSL_REQUIRE=False .venv/bin/python manage.py test
```
- Build ya Render: `pip install -r requirements.txt && python manage.py collectstatic --noinput && python manage.py migrate --noinput && python manage.py ensure_superuser`
- Mwongozo PDF: `python docs/guide/build.py` (inahitaji Playwright + Chromium)

## 🔑 Environment variables
Majina tu, bila values. Values zinakaa kwenye Render / `.env` (haiko kwenye git). Mfano kamili: `.env.example`.
- `SECRET_KEY`, `DEBUG`, `ALLOWED_HOSTS`: msingi wa Django
- `DATABASE_URL`, `DB_SSL_REQUIRE`, `DB_CONN_MAX_AGE`: Supabase Postgres
- `SUPABASE_PROJECT_REF`, `SUPABASE_STORAGE_BUCKET`, `SUPABASE_S3_ACCESS_KEY_ID`, `SUPABASE_S3_SECRET_ACCESS_KEY`, `SUPABASE_S3_REGION`: hifadhi ya faili
- `PAYMENT_PROVIDER`, `PESAPAL_CONSUMER_KEY`, `PESAPAL_CONSUMER_SECRET`, `PESAPAL_ENV`, `PESAPAL_IPN_ID`, `ALLOW_SANDBOX_PAYMENTS`: malipo
- `JAMIILITE_PUBLIC_URL`, `JAMIILITE_AUTH_MODE` (local), `JAMIILITE_CHECKIN_SECONDS`, `JAMIILITE_HOTSPOT_INTERFACE`, `JAMIILITE_WALLED_GARDEN_EXTRA`: routers
- `JAMIILITE_MONTHLY_FEE`, `JAMIILITE_TRIAL_DAYS`, `JAMIILITE_MIN_WITHDRAWAL`, `JAMIILITE_SALE_FEE_PERCENT`, `JAMIILITE_WHATSAPP_NUMBER`: biashara (control › mipangilio inazishinda)
- `JAMIILITE_PAYMENT_METHODS`, `JAMIILITE_VOUCHER_SITE`, `JAMIILITE_CONTACT_EMAIL`: maandishi kwa wateja
- `JAMIILITE_CACHE_PAGES`, `JAMIILITE_CACHE_DIR`: cache ya kurasa za nje
- `DJANGO_SUPERUSER_USERNAME`, `DJANGO_SUPERUSER_PASSWORD`: Super Admin wa kwanza (`ensure_superuser`)
- `SENTRY_DSN`, `SENTRY_ENVIRONMENT`, `SENTRY_TRACES_SAMPLE_RATE`: makosa kwa email
- `GOOGLE_SITE_VERIFICATION`, `BING_SITE_VERIFICATION`: SEO
- `JAMIILITE_APP_TOKEN_DAYS`: siku ambazo token ya app inadumu (30)
- `FIREBASE_SERVICE_ACCOUNT`: JSON ya service account ya Firebase kwa arifa (push) za app; tupu = zimezimwa
- `JAMIILITE_APP_VERSION`, `JAMIILITE_APP_MIN_VERSION`, `JAMIILITE_APP_APK_URL`: hiari, zinashinda `app/latest.json` ya Supabase (dharura tu)
- `JAMIILITE_TRUST_CLOUDFLARE` (True): soma IP ya mteja kutoka `CF-Connecting-IP` ombi likitoka Cloudflare
- `DJANGO_ADMIN_PATH` (`control/django-admin/`): anwani ya Django admin
- `RADIUS_PUBLIC_ADDRESS`, `RADIUS_REQUIRE_MESSAGE_AUTHENTICATOR`: RADIUS (tu kama AUTH_MODE si local)

## 🧭 Maamuzi muhimu
- Routers zinahifadhi vocha zenyewe (`JAMIILITE_AUTH_MODE=local`), kwa sababu hakuna VPS/RADIUS server inayohitajika.
- Mstari mmoja wa usanidi unatengeneza hotspot wenyewe, kwa sababu wamiliki si mafundi (hakuna "Hotspot Setup" ya mkono).
- Kiingereza ni lugha ya msingi, Kiswahili kwa `?lang=sw` au cookie, kwa sababu ya SEO na wateja wa nje.
- msgid ni Kiswahili na `locale/sw` ni nakala ya utambulisho, kwa sababu bila hiyo Kiswahili kinaonyesha Kiingereza.
- Kurasa za nje zinahifadhiwa (FileBasedCache, dakika 10) na hazina CSRF, kwa sababu Render Free ina CPU ndogo.
- Pesapal pekee ndiyo njia ya malipo, kwa sababu ina Airtel, Mixx na kadi (si M-Pesa wala HaloPesa).
- Ukurasa wa hotspot hauna picha nzito, kwa sababu unafunguliwa kabla mteja hajaunganishwa.
- "Maarufu" inatoka kwenye mauzo halisi tu (siku 30, ≥3), na hakuna alama za punguzo.
- Tangazo la Super Admin ni la dhahabu; mtindo (utepe au fremu) unachaguliwa kwenye control.
- App ya simu (Flutter, repo `jamiilite-app`) ni ya wamiliki tu na inatumia API hii hii juu ya fomu na mantiki za dashboard, kwa sababu sheria ziwe moja.
- App inasambazwa kama APK kutoka website (Android tu) mpaka Play Store; ufunguo wa kusaini ukae Codemagic tu.
- Codemagic inapakia APK na `app/latest.json` kwenye Supabase Storage; website na app zinasoma faili hilo, kwa sababu toleo jipya lisihitaji kubadilisha Render.
- App inajisasisha yenyewe (inapakua APK na kufungua installer), kwa sababu wamiliki hawatarudi website kila toleo.
- Arifa za app zinatumwa na backend kupitia FCM HTTP v1 (`api/push.py`, google-auth) baada ya transaction na kwenye thread, kwa sababu malipo ya mteja yasisubiri Google na kosa la arifa lisivunje malipo.
- Toleo jipya linatangazwa na Codemagic kwa `POST /api/v1/app/announce/` bila siri, kwa sababu backend inasoma `latest.json` yenyewe, inatangaza kila build mara moja tu na si toleo la zamani kuliko saa 24.
- "Nini kipya" (`notes` za `latest.json`, en/sw, ≤ 6) zinarudishwa na `app/version/` kwa lugha ya simu na kuingia kwenye arifa ya toleo, kwa sababu karatasi ya sasisho ni ya app iliyosakinishwa na inahitaji maandishi kutoka server.
- Udhibiti wa router kutoka app (kata mteja, muda wa bure, WiFi, kasi, jina) ni foleni ya `RouterCommand` inayotekelezwa kwenye check-in (~sekunde 10), kwa sababu router iko nyuma ya NAT na haipokei miunganisho kutoka nje; kila amri iko ndani ya `:parse` + on-error ili kosa moja lisivunje vocha.
- Ukurasa wa `/app/` unaeleza kwa utulivu kila ujumbe wa Android (Chrome, ruhusa, Play Protect) kwa michoro ya HTML/CSS, si picha za simu halisi, kwa sababu maneno yanatofautiana kwa simu na michoro inatafsirika; picha halisi za app ziko `static/img/app/*.webp` (540px).
- Mwongozo unaelekeza app rasmi ya MikroTik ya simu (Play Store) kwanza na Winbox kama mbadala, kwa sababu wamiliki wengi hawana kompyuta.
- Router ya MikroTik (RouterOS 7.15+) ni lazima: ndiyo inayopokea mstari wa usanidi (ukurasa wa vifurushi, vocha, kukata). Router za 4G (Huawei, ZTE) na Access Point kama Cudy AX3000 haziwezi kuchukua nafasi yake; zinatumika tu kuleta intaneti (kabla ya ether1) au kupanua WiFi (baada ya MikroTik, AP mode, DHCP imezimwa, WiFi bila password). Mbadala wa vifaa vichache: MikroTik yenye LTE ndani (Chateau LTE, hAP ax lite LTE6).
- Ada ya mwezi inalipwa kwa simu moja kwa moja (si salio), kwa sababu mmiliki mpya hana mauzo bado; pesa haipiti kwenye salio lake.
- App inafungua akaunti yenyewe kwa `POST /api/v1/auth/signup/` (fomu `SignupForm` na kikomo cha IP vilevile vya website, inarudisha token), kwa sababu kumpeleka mmiliki kwenye browser kulimpoteza.
- Kurasa za kujisajili/kuingia za website zinafanana na app: logo ya Muhuri (`static/img/jamiilite-muhuri*.webp`) ndani ya duara la vistari, bila data ya mfano; kujisajili ni sehemu 3 (lugha inatoka kitufe cha EN/SW, `password2` ni hiari na ikitumwa lazima ilingane), kwa sababu mmiliki alitaka fomu fupi isiyo na vitu visivyo na maana.
- Ramani ya Live inaonyesha "Benki" kwa Pesapal, kwa sababu mmiliki anajali pesa inakoenda, si jina la mtoa huduma.
- Token ya app inaisha (siku 30), na kutoa pesa au kubadili namba ya kupokea pesa kwenye API kunahitaji password tena, kwa sababu simu ikiibiwa token peke yake isitoshe kuchukua pesa.

## 📐 Conventions
- Naming: snake_case (Python), majina ya URL/views kwa Kiswahili (mfano `mahitaji`, `vifurushi`).
- Mtindo wa code: Django ya kawaida, templates + CSS/JS ndogo bila build step; comments kwa Kiswahili.
- Lugha ya UI: Kiingereza kwanza, Kiswahili kamili; kila neno jipya liongezwe kwenye `locale/en` na `locale/sw` (polib).
- Git workflow: kazi kwenye branch ya Claude, kisha PR kwenda `main`; mmiliki ndiye anayemerge.
- Majaribio: `manage.py test` lazima yapite kabla ya push; kila kipengele kipya kipate jaribio.
- Epuka: siri kwenye code au chat, force-push, kubadilisha muundo bila kuonyesha picha (screenshot) kwanza.

## ✅ Hali ilivyo sasa
Imekamilika:
- Salamu ya Mwaka Mpya 2027 (fataki + kadi, SW/EN, mara moja kwa kila kikao, inajifunga baada ya sekunde 8): `static/js/newyear.js`, inapakiwa na `pages/templates/pages/base.html` tu (si portal ya hotspot wala dashboard). Template inaipakia tarehe 1-7 Jan 2027 tu (saa za EAT, wiki 1 kwa ombi la mmiliki), JS inajizima 8 Jan 00:00 EAT; ondoa baada ya hapo.
- Website ya nje (usiku navy, router hero, skyline), SEO, makala, sitemap, picha ya link (og.jpg)
- Dashboard ya mmiliki, vocha PDF, usajili (siku za bure kutoka control), mwongozo PDF wa kuunganisha
- Ukurasa wa hotspot mpya: kipima kasi, vichupo, "Maarufu", bei na "Lipa sasa" chini
- Control: mipangilio, tangazo la dhahabu (utepe/fremu), wamiliki, kutoa pesa
- Cache ya kurasa za nje na mipangilio (server ~200 ms kutoka ~450 ms)
- API ya app ya simu `/api/v1/` (kuingia, kujisajili, muhtasari, mauzo, live, routers, vifurushi, vocha, salio, toleo la app, simu za arifa)
- Udhibiti wa router kwa API: wateja walio online, kata (na kumaliza vocha), ongeza muda, WiFi on/off, kasi ya juu ya router (queue `jamiilite-cap`), kubadili jina
- Arifa (push) za mauzo mapya, kutoa pesa na toleo jipya la app kupitia FCM (`FIREBASE_SERVICE_ACCOUNT` iko Render)
- App ya Flutter (`jamiilite-app`): skrini zote, sasisho ndani ya app; toleo 1.5.0 (build 15) liko hewani tangu 2026-12-26, APK ndogo za arm64 (~MB 19.6) na arm (~MB 17.2) kwa sasisho, ya pamoja (~MB 34) kwa website
- Ukurasa wa `/app/` (premium): simu zenye picha halisi za app, ruhusa 4, hatua 7 za kusakinisha zenye michoro ya dirisha la Android na kitufe cha kugusa, maswali; homepage ina kitufe na sehemu ya app, menyu ina "App"
- Mwongozo `/mwongozo/` hatua 8 kama PDF, kwa picha halisi za app ya MikroTik (`static/img/mikrotik/*.webp`): kuingia, Quick Setup › MAIN MENU, RouterOS 7.15+, Terminal; kitufe cha Play Store
- Wasifu kwa API (`PATCH me/`): jina, namba, lugha na logo (WebP 256px, fomu ile ile ya dashboard)
- Malipo ya production ni Pesapal kwa chaguo-msingi (sandbox ni DEBUG tu); `render.yaml` ina `autoDeployTrigger: commit`
- Ada ya mwezi kwa simu (`SubscriptionPayment`, Dashboard › Usajili): Pesapal ikithibitisha, usajili unaongezwa wenyewe
- Malipo yaliyorudishwa (REVERSED) kwenye IPN: mauzo yanaondolewa kwenye salio (`sale_reversal`) na vocha inaisha
- IP ya mteja nyuma ya Cloudflare inasomwa kutoka `CF-Connecting-IP` (anwani ya Cloudflare tu); Django admin iko `/control/django-admin/`

Inaendelea:
- Majaribio ya malipo halisi (Airtel/Mixx) kwa wateja wa kwanza

## 🐛 Bugs zinazojulikana
- Render Free inalala baada ya dakika 15: mtu wa kwanza anasubiri sekunde 30–60.
- Codemagic haianzi build yenyewe PR ya app ikiunganishwa (webhook ya GitHub haijaunganishwa ingawa `codemagic.yaml` ina trigger ya push): kwa sasa build inaanzishwa kwa API (`POST /builds`, workflow `android-release`, branch `main`).
- Cloudflare "Managed robots.txt" inaongeza `Content-Signal`, SEO inabaki 92 mpaka izimwe.

## 🎯 Hatua zinazofuata (kwa kipaumbele)
1. Jaribu udhibiti wa router (kata, muda, WiFi, kasi) kwenye MikroTik halisi (hAP lite na hAP ax)
2. Thibitisha app 1.5.0 kwenye simu halisi: sasisho dogo (APK ya arm64/arm), arifa ya toleo, kulipa usajili kwa simu, logo na udhibiti wa router
3. Unganisha webhook ya GitHub kwenye Codemagic (Settings › Webhooks) ili build zianze zenyewe kila merge ya `main`
4. Kuondoa usingizi wa Render (Starter au UptimeRobot kwa `/healthz/` kila dakika 5)
5. Jaribio la malipo halisi kwa Airtel Money na Mixx
6. Zima "Manage robots.txt" ya Cloudflare; thibitisha Google Search Console na Bing
7. Backup za kila wiki na Sentry

Ilisasishwa mwisho: 2026-12-26 (Claude ataisasisha kila update).
