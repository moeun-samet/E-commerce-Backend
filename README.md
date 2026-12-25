<div align="center">

# 🚀 Omni Delivery & POS Ecosystem — Backend API

### ប្រព័ន្ធ Backend សម្រាប់ E-Commerce, POS, ផ្ទះបាយ (KDS) និងការដឹកជញ្ជូន Live GPS

[![Python](https://img.shields.io/badge/Python-3.12-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115+-009688?style=for-the-badge&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-Neon_Cloud-4169E1?style=for-the-badge&logo=postgresql&logoColor=white)](https://neon.tech/)
[![WebSockets](https://img.shields.io/badge/Real--Time-WebSockets-FF6F00?style=for-the-badge&logo=socketdotio&logoColor=white)](https://fastapi.tiangolo.com/advanced/websockets/)
[![Cloudinary](https://img.shields.io/badge/Media-Cloudinary-3448C5?style=for-the-badge&logo=cloudinary&logoColor=white)](https://cloudinary.com/)
[![Telegram Bot](https://img.shields.io/badge/Security_Alerts-Telegram_Bot-26A5E4?style=for-the-badge&logo=telegram&logoColor=white)](https://core.telegram.org/bots/api)
[![Render](https://img.shields.io/badge/Deploy-Render.com-46E3B7?style=for-the-badge&logo=render&logoColor=black)](https://render.com/)
[![License: MIT](https://img.shields.io/badge/License-MIT-F7DF1E?style=for-the-badge)](https://opensource.org/licenses/MIT)

*បង្កើតឡើងដោយ **FastAPI + PostgreSQL + WebSockets** ដើម្បីគាំទ្រទាំង **Mobile App (Flutter)** និង **Web Storefront / Admin POS Portal** ដោយមានល្បឿនលឿន សុវត្ថិភាពកម្រិតខ្ពស់ និងគាំទ្រភាសាខ្មែរ UTF-8 ពេញលេញ។*

</div>

---

## 📖 សេចក្តីផ្តើម

**Omni Delivery & POS Backend API** គឺជាមជ្ឈមណ្ឌលគ្រប់គ្រងទិន្នន័យ និងប្រតិបត្តិការអាជីវកម្មពេញលេញ (All-in-One Backend) ដែលភ្ជាប់គ្រប់ផ្នែកនៃហាងទំនើបចូលគ្នា៖

* 📱 **Customer Mobile App & Web Storefront** — ដើរមើលម៉ឺនុយ, ស្វែងរកទំនិញ, ប្រើកាតបញ្ចុះតម្លៃ, កុម្ម៉ង់ទំនិញ និងតាមដានការដឹកជញ្ជូន Live លើផែនទី។
* 🖥️ **POS & Kitchen Display (KDS)** — ទទួលការកុម្ម៉ង់ភ្លាមៗតាម WebSocket, កែស្ថានភាពរៀបចំអាហារ និងគ្រប់គ្រងស្តុកស្វ័យប្រវត្តិ។
* 🛵 **Dispatcher & Driver Portal** — ចាត់តាំងអ្នកដឹកជញ្ជូន, ទទួល/បដិសេធការងារ, ផ្ញើទីតាំង GPS ផ្ទាល់ និងបញ្ជាក់ការដឹកជញ្ជូនជោគជ័យ។
* 🛡️ **Admin Security & Backup Center** — តាមដានសកម្មភាព Login + VPN/GPS, បិទ IP វាយប្រហារដោយស្វ័យប្រវត្តិ, ការពារការលុបទិន្នន័យ (Anti-Delete Guard) និងស្ដារទិន្នន័យមកវិញ (Data Recovery Vault)។

---

## 🏆 ចំណុចខ្លាំងពិសេសរបស់ប្រព័ន្ធ

| ផ្នែកស្នូល | ភាពខ្លាំងដែលប្រព័ន្ធយើងមាន |
| :--- | :--- |
| **🛡️ សុវត្ថិភាពសកម្ម (Active Defense)** | ប្រព័ន្ធការពារ **១២ ស្រទាប់**៖ ស្កេន Endpoint តែ ១ Request បិទ IP ២៤ ម៉ោងភ្លាម, Honeypot 35+ paths, Anti-IP-Spoofing លើ Render, បិទការចុះឈ្មោះពី VPN/Proxy, Revoke JWT ភ្លាមៗ, Auto-Suspend គណនីវាយប្រហារ, Anti-Delete & Mass-Delete Guard និង Telegram Bot ជូនដំណឹងភ្លាមៗ។ |
| **⚡ ល្បឿនលឿនកម្រិតអតិបរមា** | Zero-SQL O(1) RAM Middleware លើ 99.9% នៃ requests, Pre-Serialized UTF-8 JSON Bytes + Weak `ETag` / `304 Not Modified`, GZip Compression, Startup Cache Pre-Warming, LIFO Connection Pooling និង Composite DB Indexes ១០ កន្លែង។ |
| **📡 ទំនាក់ទំនង Real-Time** | ប្រព័ន្ធ WebSocket ដែលមានការផ្ទៀងផ្ទាត់ JWT សម្រាប់ផ្ញើព្រឹត្តិការណ៍ `order.created`, `order.updated`, `inventory.updated`, `product.updated` និង `driver.location` ភ្លាមៗដោយមិនបាច់ Reload។ |
| **🔒 សុក្រឹតភាពទិន្នន័យ ១០០%** | គណនាតម្លៃលើ Server ផ្ទាល់, កាត់ស្តុកដោយ Atomic SQL (`WHERE stock >= qty`) និងចាក់សោ `SELECT ... FOR UPDATE` លើកាតបញ្ចុះតម្លៃ ដើម្បីការពារការកុម្ម៉ង់ជាន់គ្នា ឬលួចប្រើកូដបញ្ចុះតម្លៃ ២ ដង។ |
| **☁️ ប្រព័ន្ធ Cloud ពេញលេញ** | ផ្ទុករូបភាពលើ **Cloudinary**, ធ្វើសមកាលកម្មទ្វេទិសជាមួយ **Google Sheets (2-Way Sync)**, ផ្ញើវិក្កយបត្រតាម **Resend Email** និងដាក់ដំណើរការដោយស្វ័យប្រវត្តិលើ **Render.com / Docker**។ |

---

## 🛠️ បច្ចេកវិទ្យា និងឧបករណ៍ដែលប្រើប្រាស់ (Tech Stack)

| ប្រភេទ | បច្ចេកវិទ្យា / Library | មុខងារក្នុងប្រព័ន្ធ |
| :--- | :--- | :--- |
| **Core Backend** | `Python 3.12`, `FastAPI`, `Uvicorn` | ម៉ាស៊ីន API ល្បឿនលឿន គាំទ្រ Async និង WebSockets |
| **Validation & Config** | `Pydantic v2`, `pydantic-settings`, `python-dotenv` | ត្រួតពិនិត្យទិន្នន័យចូល/ចេញ និងគ្រប់គ្រង Environment Variables |
| **Database & ORM** | `PostgreSQL (Neon)`, `SQLAlchemy 2.0`, `psycopg2-binary`, `psycopg` | ផ្ទុកទិន្នន័យស្នូល, Connection Pooling (LIFO) និង Atomic Transactions |
| **Auth & Cryptography** | `python-jose` (JWT HS256), `bcrypt`, `google-auth` | ផ្ទៀងផ្ទាត់ Email/Password, Google OAuth 2.0 និង JWT Session Versioning |
| **Media & Email** | `Cloudinary`, `Resend REST API`, `python-multipart` | Upload រូបភាព ≤ 5MB (JPEG/PNG/WEBP/GIF) និងផ្ញើវិក្កយបត្រ Order តាម Email |
| **Cloud Sync** | `gspread` (Google Sheets API) | ធ្វើសមកាលកម្មទ្វេទិស (Sync & Pull) រវាង Neon PostgreSQL និង Google Sheets |
| **Security & Telemetry** | `Telegram Bot API`, `requests`, `ip-api` / `ipwho.is`, `Nominatim` | ជូនដំណឹងសុវត្ថិភាពភ្លាមៗ, ចាប់ VPN/Proxy, IP Geolocation និង GPS Reverse Geocode |
| **Deployment** | `Docker`, `Render.com` (`render.yaml`) | កញ្ចប់ Container និង Auto-Deploy ពី GitHub `main` |

---

## 🏗️ ស្ថាបត្យកម្មប្រព័ន្ធ (System Architecture)

```mermaid
flowchart LR
    Clients["Clients (Flutter App / Web Storefront / Admin POS / Driver App)"] --> Edge["Render Edge (Cloudflare TLS + CF-Connecting-IP)"]
    Edge --> Guard["Security Guard Middleware (Zero-SQL RAM Ban / Honeypot / CLI / 404 & 405 Scan / Rate Limit)"]
    Guard --> API["FastAPI Routers (Auth / Catalog / Orders / Uploads / Storage / Security)"]
    API --> Cache["In-Memory Cache (Pre-Serialized JSON Bytes + ETag 304 + Auth TTL)"]
    API --> WS["Real-Time WebSocket Hub (Orders / KDS / Inventory / Driver GPS)"]
    API --> DB["PostgreSQL / Neon (LIFO Pool + 10 Indexes + Atomic Stock + Backup Vault)"]
    API --> Ext["External Integrations (Cloudinary / Google OAuth / Google Sheets / Resend / Telegram Bot)"]
```

---

## 👥 ប្រព័ន្ធតួនាទី និងសិទ្ធិប្រើប្រាស់ (RBAC — 4 Roles)

| តួនាទី (Role) | សិទ្ធិ និងមុខងារដែលអាចប្រើបាន |
| :--- | :--- |
| **`admin`** | គ្រប់គ្រងប្រព័ន្ធទាំងមូល៖ បង្កើត/កែ/លុបបុគ្គលិក និងកំណត់សិទ្ធិតាម Module (`permissions`), មើល Login Activity Logs, គ្រប់គ្រង Security Settings, Blocked IPs, Data Recovery Vault, Storage Sync និងលុបទិន្នន័យស្នូល (ការពារមិនឱ្យបិទ ឬដកសិទ្ធិ Admin ចុងក្រោយគេ)។ |
| **`cashier`** | ប្រើប្រាស់ POS, KDS, Dispatcher, គ្រប់គ្រងទំនិញ/ប្រភេទ/សាខា, កែស្ថានភាព Order, ចាត់តាំង Driver និង Upload រូបភាព (អាស្រ័យតាម Module Permissions ដែល Admin កំណត់ឱ្យម្នាក់ៗ)។ |
| **`driver`** | មើលបញ្ជី Order ដែលត្រូវបានចាត់តាំងឱ្យខ្លួនឯង (`/driver/assigned`), ចុចទទួល/បដិសេធ (`/accept`, `/decline`), ផ្ញើទីតាំង GPS ផ្ទាល់ (`/location`) និងបញ្ជាក់ការដឹកជញ្ជូនជោគជ័យ (`/deliver`)។ |
| **`customer`** | មើលម៉ឺនុយទំនិញ, ដាក់ Order, មើលប្រវត្តិ Order និងកាតបញ្ចុះតម្លៃផ្ទាល់ខ្លួន (`/discount-cards/me`), និងតាមដានការដឹកជញ្ជូន Live លើ Order របស់ខ្លួនឯងតែប៉ុណ្ណោះ។ |

---

## 🛡️ ប្រព័ន្ធការពារសុវត្ថិភាពទាំង ១២ ស្រទាប់

| # | ស្រទាប់ការពារ | របៀបដំណើរការជាក់ស្តែង |
| :-: | :--- | :--- |
| **1** | **1-Request Endpoint Scan Ban** | ហៅ Endpoint គ្មានក្នុងប្រព័ន្ធ (`404` unknown route) ឬ Method ខុសលើ API (`405`) តែ **១ ដង** (មិនថា Browser, `curl`, Python, Postman) → **Auto-Ban IP ២៤ ម៉ោងភ្លាមៗ** *(រក្សាសុវត្ថិភាពសម្រាប់ `/favicon.ico`, valid resource 404 និង Admin Token)*។ |
| **2** | **Honeypot & Exploit Trap** | អន្ទាក់ 35+ paths (`/.env`, `/.git`, `/wp-admin`, `/backup.sql`, `/id_rsa`, `/graphql`...) និង Exploit Signatures (`UNION SELECT`, `../`, `<script`, `${jndi:`) → **Auto-Ban IP ២៤ ម៉ោងភ្លាមៗ**។ |
| **3** | **Scanner & CLI Script Blocker** | ចាប់ Tool Hack (`sqlmap`, `nikto`, `nmap`, `ffuf`, `gobuster`, `burpsuite`, `nuclei`...) និង CLI Scripts (`curl/`, `wget/`, `python-requests/`, `httpx/`) លើ `/auth/*`, `/orders`, `/uploads`, `/security-settings`, `/storage-settings` → **Auto-Ban IP ២៤ ម៉ោងភ្លាមៗ** *(អនុញ្ញាត Mobile App `Dart/` / `okhttp/` និង Browser ធម្មតា)*។ |
| **4** | **Render Anti-IP-Spoofing** | អាន IP ពិតពី `CF-Connecting-IP` / `True-Client-IP` ដោយស្វ័យប្រវត្តិលើ Render, មិនទុកចិត្ត `X-Real-IP` ក្លែងក្លាយ និងរំលង Cloudflare Edge Proxy CIDRs ដើម្បីកុំឱ្យច្រឡំ Ban Proxy ឬច្រឡំភ្ញៀវធម្មតាថាប្រើ VPN។ |
| **5** | **VPN & Dummy Email Registration Block** | បិទការចុះឈ្មោះពី VPN / Proxy / Hosting IP (`403`, ដងទី 3 → Ban 24h), បិទ dummy email domains (`@example.com`, `@test.com`...), បង្ខំ `role = customer` និងកំណត់ Rate Limit 3 ដង/30 នាទី per IP។ |
| **6** | **Customer Privileged Probe Instant Ban** | Customer ព្យាយាមចូល Admin / Staff / Security / Storage / Driver → **ដងទី ១៖ Revoke JWT + Ban IP 24h ភ្លាម**, **ដងទី ២ (ទោះប្តូរ VPN IP)៖ Auto-Suspend គណនីភ្លាម**។ |
| **7** | **Brute-Force Login Lock** | វាយ Password ខុស 5 ដងក្នុង 5 នាទី → Block ទាំង **IP និង Email** 5 នាទី (`429`) + ផ្ញើ Telegram Alert។ |
| **8** | **JWT Security & Tamper Guard** | Password Hash ដោយ `bcrypt`, ប្រើ `token_version` សម្រាប់ Revoke Session ភ្លាមៗពេល Logout/ប្តូរ Password/ប្តូរសិទ្ធិ និងផ្ញើ Token ក្លែងក្លាយ 10+/នាទី → **Ban IP 24h**។ |
| **9** | **IDOR & Upload Protection** | ផ្ទៀងផ្ទាត់ Ownership លើ Order Tracking, Discount Cards, Driver Assignments និង WebSockets; Upload អនុញ្ញាតតែរូបភាព JPEG/PNG/WEBP/GIF ≤ 5 MB។ |
| **10** | **Anti-Delete & Mass-Delete Guard** | **Auto-Backup** មុនលុបគ្រប់ទិន្នន័យ + **Anti-Delete Auto-Reload** ការពារមិនឱ្យលុបទិន្នន័យទោះបែក Admin Token + **Mass-Delete Guard** (លុប 6+/នាទី → Revoke Token + Ban IP 1 ម៉ោង) + **Admin Recovery Unban**។ |
| **11** | **HTTP Flood, 403/404 Probe & Headers** | Global Rate Limit (`180/min` → 429, `300/min` → Ban 1h), ID Enumeration (`12+` 404/min → Ban 24h), 403 Probe (`6+`/5m → Ban 24h), បិទ `TRACE/TRACK`, លាក់ `/docs` ក្នុង production និងដាក់ `HSTS`, `X-Frame-Options: DENY`, `nosniff`, `Cache-Control: no-store`។ |
| **12** | **Telegram Security Bot & Anti-VPN Logs** | ជូនដំណឹងភ្លាមៗ (Pooled HTTPS + IPv4 + Prewarm TLS) គ្រប់ព្រឹត្តិការណ៍សុវត្ថិភាព រួមទាំងទីតាំង IP, Google Maps Link, GPS Device និង UTC-Offset VPN Check។ |

---

## ⚡ បច្ចេកទេសបង្កើនល្បឿន (Performance Architecture)

* **Zero-SQL Middleware Hot Path:** ការពិនិត្យ IP Ban ដំណើរការជា O(1) ក្នុង RAM (Sync ពី PostgreSQL តែម្តងរៀងរាល់ 60 វិនាទី) — **0 SQL Queries** លើ 99.9% នៃ requests។
* **Pre-Serialized JSON Bytes + ETag / `304 Not Modified`:** ទិន្នន័យ `/products`, `/products/bootstrap`, `/products/{id}`, `/products/categories`, `/categories`, និង `/branches` ត្រូវបាន serialize ជា compact UTF-8 bytes ទុកក្នុង RAM ម្តងគត់ (កម្រិតអតិបរមា 1,500 keys) និងគាំទ្រ `If-None-Match` → **`304` (0 bytes)** + `Cache-Control: stale-while-revalidate`។
* **Startup Background Pre-Warming:** ពេល Server ចាប់ផ្តើម វា pre-warm TLS connection ទៅ Telegram, `blocked_ips` cache និង `catalog:bootstrap:v1` ក្នុង background ភ្លាមៗ។
* **Database Optimization:** បើក `pool_use_lifo=True` (ប្រើ warm PostgreSQL connections), `selectinload` ការពារ N+1 queries, Bounded `limit` លើ Admin Orders និងបន្ថែម **Composite Indexes ១០ កន្លែង** លើ `orders`, `order_items`, `products`, `discount_cards` និង `login_activity_logs`។
* **GZip Compression:** បង្ហាប់ response ≥ 500 bytes ដោយស្វ័យប្រវត្តិដើម្បីសន្សំទិន្នន័យ 4G/5G លើទូរស័ព្ទ។

---

## 📁 រចនាសម្ព័ន្ធឯកសារកូដ (Project Structure)

```text
E-commerce-Backend/
├── app/
│   ├── main.py                              # FastAPI app, lifespan, startup indexes & Security Guard Middleware
│   ├── core/
│   │   ├── cache.py                         # Bounded TTL cache + Pre-serialized JSON bytes & weak ETag helpers
│   │   ├── config.py                        # Pydantic settings & production secret validation
│   │   ├── database.py                      # SQLAlchemy engine (LIFO pool) & session factory
│   │   └── security.py                      # bcrypt password hashing & JWT (HS256 + token_version)
│   ├── models/
│   │   ├── user.py                          # Users, roles (4 presets), permissions & token_version
│   │   ├── product.py                       # Products, barcode, price, cost_price & stock
│   │   ├── category.py                      # Product categories & display ordering
│   │   ├── branch.py                        # Multi-branch store locations & coordinates
│   │   ├── order.py                         # Orders, OrderItems, status workflow & driver GPS
│   │   ├── discount_card.py                 # Earned per-account secret discount cards
│   │   ├── activity_log.py                  # Login/App-open telemetry, IP/GPS location & VPN flags
│   │   ├── blocked_ip.py                    # Persistent active IP firewall bans
│   │   ├── deleted_backup.py                # Anti-delete snapshot archive & recovery vault
│   │   ├── security_setting.py              # Telegram bot config & Anti-Delete Guard toggle
│   │   └── storage_setting.py               # Neon / Google Sheets storage sync settings
│   ├── routers/
│   │   ├── auth.py                          # Login, Register, Google OAuth, Profile, Users, RBAC & Logs
│   │   ├── products.py                      # Public catalog, /bootstrap, Admin products & CRUD
│   │   ├── categories.py                    # Category management & cached listing
│   │   ├── branches.py                      # Store branches management & cached listing
│   │   ├── orders.py                        # Checkout, atomic stock, tracking, Driver API & WebSockets
│   │   ├── discount_cards.py                # Earned discount card wallet & tier deduplication
│   │   ├── uploads.py                       # Validated Cloudinary image upload
│   │   ├── storage.py                       # Admin storage settings & Google Sheets Sync/Pull
│   │   └── security.py                      # Admin Telegram alerts, Backups restore & IP Unban panel
│   ├── schemas/                             # Pydantic v2 request/response schemas
│   └── services/
│       ├── auth_service.py                  # Google ID Token & OAuth Access Token verification
│       ├── backup_restore_service.py        # Anti-Delete Guard, auto-archive & one-click restore
│       ├── cloudinary_service.py            # Cloudinary image upload integration
│       ├── email_service.py                 # Resend transactional order confirmation emails
│       ├── google_sheets_service.py         # 2-way Google Sheets sync & styled spreadsheet formatting
│       ├── location_service.py              # IP geolocation, VPN/Hosting detection & GPS reverse geocode
│       ├── realtime.py                      # In-memory WebSocket Pub/Sub event hub
│       ├── seed_data.py                     # Initial schema migrations & sample catalog seeding
│       └── telegram_security_service.py     # Active firewall, rate limiter, IP extraction & Telegram worker
├── tests/
│   ├── test_auth_roles.py                   # Role schema & last-admin protection tests
│   ├── test_security_hardening.py           # 15+ security hardening & anti-spoofing unit tests
│   └── test_order_workflow.py               # Order workflow & delivery tracking tests
├── Dockerfile                               # Production container image
├── render.yaml                              # Render.com deployment blueprint
├── requirements.txt                         # Python dependencies
├── .env.example                             # Environment variables template
└── run.py                                   # Local Uvicorn dev runner
```

---

## 🔌 សង្ខេប API & WebSocket Endpoints

### REST API (`/api/v1`)

| ក្រុម API | Prefix | សិទ្ធិចូលប្រើ | មុខងារសំខាន់ៗ |
| :--- | :--- | :--- | :--- |
| **Authentication** | `/api/v1/auth` | Public / JWT / Admin | `/login`, `/register`, `/admin-login`, `/google`, `/logout`, `/me`, `/profile`, `/session-open`, `/users`, `/activity-logs` |
| **Products** | `/api/v1/products` | Public / Staff / Admin | `GET ""`, `/bootstrap`, `/categories`, `/{id}` (Public + ETag), `/admin/all`, `POST/PUT`, `DELETE` |
| **Categories** | `/api/v1/categories` | Public / Staff / Admin | `GET ""` (Public + ETag), `/{id}`, `POST/PUT`, `DELETE` |
| **Branches** | `/api/v1/branches` | Public / Staff / Admin | `GET ""` (Public + ETag), `/{id}`, `POST/PUT`, `DELETE` |
| **Orders & Delivery** | `/api/v1/orders` | Customer / Driver / Staff | `POST ""`, `/my-orders`, `/my-orders/status-summary`, `/{id}/tracking`, `/drivers`, `/driver/assigned`, `/{id}/location`, `/driver/{accept,decline,deliver}`, `/admin/all`, `/{id}/status` |
| **Discount Cards** | `/api/v1/discount-cards` | Customer (JWT) | `GET /me` — កាតបញ្ចុះតម្លៃផ្ទាល់ខ្លួន (`FIXED`, `PERCENT`, `FREE_SHIPPING`) |
| **Uploads** | `/api/v1/uploads` | Staff (`products`) | `POST /image` — Upload រូបភាពទៅ Cloudinary (≤ 5MB) |
| **Storage Sync** | `/api/v1/storage-settings` | Admin Only | `GET/PUT ""`, `POST /sync`, `POST /pull` (Neon ↔ Google Sheets) |
| **Security Center** | `/api/v1/security-settings` | Admin Only | `GET/PUT ""`, `/detect-chat-id`, `/test`, `/backups`, `/backups/restore-all`, `/backups/{id}/restore`, `/blocked-ips`, `/blocked-ips/clear` |

### Real-Time WebSockets

* `WS /api/v1/orders/ws/admin` — Stream សម្រាប់ POS / KDS / Dispatcher (`order.created`, `order.updated`, `inventory.updated`, `product.updated`, `driver.location`)
* `WS /api/v1/orders/ws/my` — Stream សម្រាប់ភ្ញៀវមើលការផ្លាស់ប្តូរស្ថានភាព Order ផ្ទាល់ខ្លួន
* `WS /api/v1/orders/ws/{order_id}` — Stream តាមដាន Order ជាក់លាក់ និងទីតាំង GPS អ្នកដឹក (មាន IDOR Ownership Check)
* ក្រោយភ្ជាប់ WebSocket ត្រូវផ្ញើ `{"type": "auth", "token": "<JWT>"}` ក្នុងរយៈពេល 10 វិនាទី (និងអាចផ្ញើ `"ping"` → `"pong"` ដើម្បីរក្សាការតភ្ជាប់)។

---

## 💻 ការដំឡើងដើម្បីដំណើរការលើម៉ាស៊ីនផ្ទាល់ (Local Setup)

### ១. Clone គម្រោង និងបង្កើត Virtual Environment
```bash
git clone https://github.com/moeun-samet/E-commerce-Backend.git
cd E-commerce-Backend

python -m venv .venv
# Windows:
.venv\Scripts\activate
# Linux / macOS:
source .venv/bin/activate
```

### ២. ដំឡើង Dependencies និងកំណត់ `.env`
```bash
pip install -r requirements.txt
cp .env.example .env
```
*(បើក `.env` រួចបញ្ចូល `DATABASE_URL` និង `SECRET_KEY` របស់អ្នក)*

### ៣. ចាប់ផ្តើមដំណើរការ Server
```bash
python run.py
```
* **API URL:** `http://127.0.0.1:8000`
* **Swagger Docs (Dev Only):** `http://127.0.0.1:8000/docs`
* **ReDoc (Dev Only):** `http://127.0.0.1:8000/redoc`

### ៤. រត់តេស្តសុវត្ថិភាព និង Role Permissions
```bash
python -m unittest tests.test_auth_roles tests.test_security_hardening -v
```

---

## ☁️ ការដាក់ដំណើរការ Production (Render.com / Docker)

### Environment Variables សំខាន់ៗលើ Render Dashboard

| Variable | តម្រូវការ | ការពិពណ៌នា |
| :--- | :---: | :--- |
| `ENVIRONMENT` | ✅ ចាំបាច់ | កំណត់ជា **`production`** ដើម្បីបើកការការពារ Production ពេញលេញ និងលាក់ `/docs` |
| `DATABASE_URL` | ✅ ចាំបាច់ | PostgreSQL / Neon Connection URL (`?sslmode=require`) |
| `SECRET_KEY` | ✅ ចាំបាច់ | អក្សរចៃដន្យវែង **≥ 32–64 តួអក្សរ** (ឧ. `openssl rand -hex 32`) — ហាមប្រើ default ឬ commit ចូល Git |
| `CORS_ORIGINS` | ✅ ចាំបាច់ | លីង Frontend ដែលអនុញ្ញាត (បំបែកដោយ `,`) |
| `GOOGLE_CLIENT_ID` | ⭕ ស្រេចចិត្ត | Google OAuth 2.0 Web Client ID សម្រាប់ Sign in with Google |
| `CLOUDINARY_CLOUD_NAME` / `API_KEY` / `API_SECRET` | ⭕ ស្រេចចិត្ត | សម្រាប់ Upload រូបភាពទំនិញ និង Avatar លើ Cloudinary |
| `TELEGRAM_BOT_TOKEN` / `TELEGRAM_CHAT_ID` | ⭕ ស្រេចចិត្ត | សម្រាប់ទទួល Telegram Security Alerts (អាចកំណត់តាម Admin Security Panel ក៏បាន) |
| `RESEND_API_KEY` / `RESEND_FROM_EMAIL` | ⭕ ស្រេចចិត្ត | សម្រាប់ផ្ញើ Email បញ្ជាក់ Order |
| `GOOGLE_SERVICE_ACCOUNT_JSON` | ⭕ ស្រេចចិត្ត | JSON Credentials សម្រាប់ Google Sheets 2-Way Sync |
| `TRUST_CLOUDFLARE_HEADERS` | ⭕ ស្រេចចិត្ត | បើកស្វ័យប្រវត្តិលើ Render (`RENDER=true`); កំណត់ `true` បើដាក់ Cloudflare លើ Server ផ្សេង |
| `SEED_ADMIN_EMAIL` / `SEED_ADMIN_PASSWORD` | ⭕ ស្រេចចិត្ត | បង្កើតគណនី Admin ដំបូងតែម្តងគត់ (គួរលុបចេញក្រោយបង្កើតរួច) |

### រត់ដោយ Docker
```bash
docker build -t omni-pos-backend .
docker run -p 8000:8000 --env-file .env omni-pos-backend
```

> **ចំណាំសម្រាប់ការពង្រីកធំ (Scaling Note):** WebSocket Event Hub និង In-Memory Cache បច្ចុប្បន្នត្រូវបានរចនាសម្រាប់ Single API Worker (លឿន និងសន្សំសំចៃសម្រាប់ហាង ១ ដល់ច្រើនសាខា)។ ប្រសិនបើថ្ងៃក្រោយពង្រីកដល់ Multi-Instance Replicas សូមភ្ជាប់ **Redis** ជា Shared Cache & Pub/Sub Broker។

---

## 📄 អាជ្ញាបណ្ណ (License)

**MIT License** — អភិវឌ្ឍសម្រាប់ **Omni POS & Delivery Ecosystem** ដោយ **Moeun Samet**។
