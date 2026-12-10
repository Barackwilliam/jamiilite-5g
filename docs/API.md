# API ya app ya simu (v1)

Kwa wamiliki wa WiFi pekee. Msingi: `https://wifi.jamiitek.co.tz/api/v1/`. JSON kila mahali.
Kuingia: `POST auth/login/` kisha tuma `Authorization: Token <token>` kwenye kila ombi. Token inaisha baada ya siku `JAMIILITE_APP_TOKEN_DAYS` (30): jibu ni 401, mmiliki aingie tena.
Makosa: `{"errors": {"<sehemu>": "ujumbe", "detail": "ujumbe wa jumla"}}` kwa lugha ya mmiliki.

| Njia | Ombi | Jibu |
| --- | --- | --- |
| `POST auth/login/` | `{phone, password}` | `{token, owner}` · 400 kosa · 403 si mmiliki/amesimamishwa · 429 majaribio mengi |
| `POST auth/logout/` | – | 204 (token inafutwa kwenye vifaa vyote) |
| `GET me/` | – | biashara, lugha, logo, usajili `{state, ends_at, days_left, monthly_fee}`, tangazo, WhatsApp, PDF ya mwongozo |
| `GET overview/` | – | salio, `summary` (leo/wiki/mwezi), `week` [7 siku], routers online, wateja online, mauzo 6 ya karibuni, hatua ya kuanza |
| `GET sales/?page=N` | – | mauzo 30 kwa ukurasa, `pages`, `summary` |
| `GET routers/` · `POST routers/` | `{name, location?, wifi_name?}` | orodha · router mpya pamoja na `setup_command` |
| `GET routers/<id>/` | – | router + `setup_command`, `portal_url` |
| `POST routers/<id>/action/` | `{action: reboot | reapply | rotate}` | router (rotate = siri mpya ya mstari) |
| `GET packages/` · `POST packages/` | `{name, price, duration_minutes, rate_limit?, shared_users?, is_active?}` au `{starter: true}` | vifurushi (na `sold_30_days`) |
| `PATCH packages/<id>/` | sehemu yoyote kati ya hizo | kifurushi |
| `GET vouchers/` · `POST vouchers/` | `{router, package, count}` (1–100) | makundi 20 ya karibuni · `{batch, codes, pdf_url}` · 402 usajili umeisha |
| `GET vouchers/<batch>/pdf/` | – | PDF ya vocha (kwa token) |
| `GET wallet/` | – | salio, kiasi cha chini cha kutoa, rekodi 30, maombi 10 ya kutoa |
| `POST wallet/withdraw/` | `{amount, phone, password}` | ombi jipya na salio jipya · 400 `errors.password` · 429 baada ya majaribio 5 mabaya |
| `GET app/version/` | bila kuingia | `{latest_version, latest_build, min_version, apk_url, size_bytes, download_page}`; chanzo ni `app/latest.json` kwenye Supabase Storage (Codemagic inaliandika) |
