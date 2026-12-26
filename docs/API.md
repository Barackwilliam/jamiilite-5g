# API ya app ya simu (v1)

Kwa wamiliki wa WiFi pekee. Msingi: `https://wifi.jamiitek.co.tz/api/v1/`. JSON kila mahali.
Kuingia: `POST auth/login/` kisha tuma `Authorization: Token <token>` kwenye kila ombi. Token inaisha baada ya siku `JAMIILITE_APP_TOKEN_DAYS` (30): jibu ni 401, mmiliki aingie tena.
Makosa: `{"errors": {"<sehemu>": "ujumbe", "detail": "ujumbe wa jumla"}}` kwa lugha ya mmiliki.

| Njia | Ombi | Jibu |
| --- | --- | --- |
| `POST auth/login/` | `{phone, password}` | `{token, owner}` · 400 kosa · 403 si mmiliki/amesimamishwa · 429 majaribio mengi |
| `POST auth/signup/` | `{business_name, phone, password, language}` | 201 `{token, owner, trial_days}` · 400 `{errors: {business_name, phone, password}}` · 403 usajili umefungwa · 429 akaunti nyingi kutoka IP moja |
| `POST auth/logout/` | `{device?}` | 204 (token inafutwa kwenye vifaa vyote; `device` = token ya FCM ya simu hii, inaacha kupokea arifa) |
| `GET me/` | – | biashara, lugha, logo, usajili `{state, ends_at, days_left, monthly_fee}`, tangazo, WhatsApp, PDF ya mwongozo |
| `PATCH me/` | `business_name`, `phone`, `language`, `logo` (multipart, picha ≤ MB 2), `remove_logo`; `password` ikiwa namba inabadilika | wasifu kama `GET me/` |
| `GET overview/` | – | salio, `summary` (leo/wiki/mwezi), `week` [7 siku], routers online, wateja online, mauzo 6 ya karibuni, hatua ya kuanza |
| `GET sales/?page=N` | – | mauzo 30 kwa ukurasa, `pages`, `summary` |
| `GET live/?since=cursor` | – | ramani live (kama dashboard): `stats` za leo, `routers`, `events` mapya tangu `cursor`, `backfill` mara ya kwanza |
| `GET routers/` · `POST routers/` | `{name, location?, wifi_name?}` | orodha · router mpya pamoja na `setup_command` |
| `GET routers/<id>/` · `PATCH routers/<id>/` | `{name?, location?, wifi_name?}` | router + `setup_command`, `portal_url`, `clients` (walio online: code, mac, package, seconds_left, down, up), `pending` (maagizo yanayosubiri), `wifi_enabled`, `speed_limit`, `speed_choices`, `add_time_choices`. WiFi mpya = reapply kwenye router |
| `POST routers/<id>/action/` | `{action: reboot \| reapply \| rotate}` · `{action: kick, code, mac?, end?}` · `{action: add_time, code, seconds}` · `{action: wifi, on}` · `{action: speed, limit}` | router. Maagizo yanatekelezwa kwenye ripoti inayofuata ya router (~sekunde 10). `end` = vocha inaisha sasa; `add_time` inaongeza muda kwenye kila router yenye vocha |
| `GET packages/` · `POST packages/` | `{name, price, duration_minutes, rate_limit?, shared_users?, is_active?}` au `{starter: true}` | vifurushi (na `sold_30_days`) |
| `PATCH packages/<id>/` | sehemu yoyote kati ya hizo | kifurushi |
| `GET vouchers/` · `POST vouchers/` | `{router, package, count}` (1–100) | makundi 20 ya karibuni · `{batch, codes, pdf_url}` · 402 usajili umeisha |
| `GET vouchers/<batch>/pdf/` | – | PDF ya vocha (kwa token) |
| `GET wallet/` | – | salio, kiasi cha chini cha kutoa, rekodi 30, maombi 10 ya kutoa |
| `POST wallet/withdraw/` | `{amount, phone, password}` | ombi jipya na salio jipya · 400 `errors.password` · 429 baada ya majaribio 5 mabaya |
| `POST devices/` · `DELETE devices/` | `{token}` (token ya FCM) | 201 `{push_enabled}` · 204; simu 10 za karibuni tu zinabaki |
| `POST app/announce/` | bila kuingia (Codemagic baada ya kupakia) | `{announced, version, devices}` au `reason` (`already`, `too_old`, `no_release`); toleo jipya (≤ saa 24) linatangazwa kwa arifa mara moja tu · 429 baada ya maombi 10/saa |
| `GET app/version/` | bila kuingia | `{latest_version, latest_build, min_version, apk_url, size_bytes, apks, notes, download_page}` (`apks` = APK ndogo kwa kila ABI: `{"arm64-v8a": {url, size_bytes}}`; app za zamani zinatumia `apk_url`) (`notes` = "Nini kipya" kwa lugha ya `Accept-Language`, sw au en); chanzo ni `app/latest.json` kwenye Supabase Storage (Codemagic inaliandika) |

## Arifa (push)

Zinatumwa kupitia Firebase Cloud Messaging (HTTP v1) ikiwa `FIREBASE_SERVICE_ACCOUNT` ipo. Kila arifa ina `data.kind` (`sale` au `withdrawal`) na `data.id`; channel ya Android ni `jamiilite_events`. Matukio: mauzo mapya (malipo yakithibitishwa), kutoa pesa kumelipwa au kumekataliwa, na toleo jipya la app (`kind=update`, kwa simu zote). Maandishi yako kwa lugha ya mmiliki.
