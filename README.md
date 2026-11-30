# 🚀 E-Commerce & POS Delivery Backend API

An API built with **FastAPI**, **PostgreSQL**, **SQLAlchemy 2.0**, and optional **Cloudinary** media storage. It serves the admin web and Flutter clients.

---

## 🌟 Key Features

- **⚡ Fast & Modern:** Built on FastAPI with asynchronous performance and Python 3.12 support.
- **🐘 Database:** PostgreSQL, with a local Docker Compose service for development.
- **🔐 Multi-Role JWT Security:**
  - `admin`: Full system control (inventory, users, branches, orders).
  - `cashier`: Point of Sale order entry and receipt management.
  - `driver`: View assigned deliveries and send foreground GPS updates.
  - `customer`: Product browsing, cart checkout, and live order tracking.
- **☁️ Cloudinary Storage:** Direct cloud media uploads for product photos and user avatars.
- **📡 Real-Time Events:** Authenticated WebSocket notifications for order and inventory changes.
- **🛵 Driver Tracking:** Driver-owned location updates are broadcast to authorized order and staff clients.
- **🌐 100% CORS & Khmer UTF-8 Ready:** Seamless integration with React/Next.js and Flutter clients.

---

## 📁 Project Architecture

```
backend/
├── app/
│   ├── core/
│   │   ├── config.py         # Environment variables & Pydantic settings
│   │   ├── database.py       # SQLAlchemy engine & session management
│   │   └── security.py       # Password hashing (bcrypt) & JWT issuance
│   ├── models/
│   │   ├── branch.py         # Store branches
│   │   ├── category.py       # Product categories
│   │   ├── order.py          # Orders, items & tracking
│   │   ├── product.py        # Product catalog & stock
│   │   └── user.py           # Users & role permissions
│   ├── routers/
│   │   ├── auth.py           # Login, Register, Google OAuth, Profile, Users
│   │   ├── branches.py       # Multi-branch outlets management
│   │   ├── categories.py     # Product category taxonomy
│   │   ├── orders.py         # Order dispatch, live tracking, order history
│   │   ├── products.py       # Product CRUD & stock management
│   │   └── uploads.py        # Cloudinary image upload endpoint
│   ├── schemas/              # Pydantic input/output schemas
│   └── services/             # Seeding & business logic
├── .env.example              # Sample environment template
├── .gitignore                # Git ignore rules for Python & environments
├── Dockerfile                # Docker container build definition
├── render.yaml               # Render.com Blueprint deployment configuration
├── requirements.txt          # Production Python dependencies
└── run.py                    # Local development runner
```

---

## 🛠️ Local Development Setup

### 1. Clone & Navigate to Backend
```bash
git clone https://github.com/samet168/E-commerce-Backend.git
cd E-commerce-Backend
```

### 2. Create Virtual Environment
```bash
python -m venv .venv
# On Windows:
.venv\Scripts\activate
# On Linux / macOS:
source .venv/bin/activate
```

### 3. Install Dependencies
```bash
pip install -r requirements.txt
```

### 4. Configure Environment Variables
Copy `.env.example` to `.env` and fill in your credentials:
```bash
cp .env.example .env
```

### 5. Run the Server
```bash
python run.py
```
The server will start at:
- **API URL:** `http://127.0.0.1:8000`
- **Interactive Swagger Docs:** `http://127.0.0.1:8000/docs`
- **ReDoc Documentation:** `http://127.0.0.1:8000/redoc`

### Backend Workflow Tests
```bash
python -m unittest discover -s tests -v
```

## Real-Time Event Contract

- `GET /api/v1/orders/ws/admin`: Admin/cashier order and inventory event stream.
- `GET /api/v1/orders/ws/{order_id}`: Order-owner tracking event stream.
- Send `{"type":"auth","token":"<JWT>"}` immediately after connecting.
- Events include `order.created`, `order.updated`, `product.updated`,
  `product.deleted`, `inventory.updated`, and `driver.location`.
- `GET /api/v1/orders/drivers`: Staff-only active driver list for dispatch.
- `GET /api/v1/orders/driver/assigned`: Driver-only list of active assigned orders.
- `POST /api/v1/orders/{order_id}/location`: Driver-only GPS update for an order
  assigned to that driver and currently `OUT_FOR_DELIVERY`.

The current event hub is process-local and intended for one API worker. Add a
shared pub/sub broker before scaling to multiple backend replicas. Driver
location updates are stored as the latest point on each order; historical route
recording and background location collection are not enabled.

## Database backups and recovery

The root Docker Compose stack includes `db_backup`. It creates a separate
read-only `omni_backup` role, takes a PostgreSQL custom-format snapshot
immediately and every 24 hours by default, validates each archive and SHA-256
checksum, and retains 14 days. Tune `BACKUP_INTERVAL_SECONDS` and
`BACKUP_RETENTION_DAYS` in the root `.env`; keep the backup password different
from the application database password. The default schedule can lose up to
24 hours of recent writes.

Backups are written to `backups/postgres` on the host. To validate and restore
one, run from the project root:

```powershell
.\scripts\restore_postgres_backup.ps1 -BackupFile "omni_pos_YYYYMMDDTHHMMSSZ.dump"
```

Recovery first restores to a separate database. Promoting it requires typing
`RESTORE`; the current database is preserved with a timestamped name. These
local snapshots cannot protect against host or disk compromise. Replicate them
to independent, access-restricted or immutable off-site storage and test
restores regularly.

---

## ☁️ Deploying to Render (Render.com)

### Method A: One-Click Blueprint (Recommended)
1. Push this repository to your GitHub: `https://github.com/samet168/E-commerce-Backend.git`.
2. Go to [Render Dashboard](https://dashboard.render.com).
3. Click **New +** → **Blueprint**.
4. Connect the `E-commerce-Backend` repository.
5. Render will automatically read `render.yaml`.
6. Fill in the required environment variables:
   - `DATABASE_URL`: Your PostgreSQL connection string.
   - `SECRET_KEY`: A strong random string for JWT.
   - `CLOUDINARY_CLOUD_NAME`: Your Cloudinary cloud name.
   - `CLOUDINARY_API_KEY`: Your Cloudinary API key.
   - `CLOUDINARY_API_SECRET`: Your Cloudinary API secret.
7. Click **Apply** to deploy!

### Method B: Manual Web Service Setup
1. On Render, click **New +** → **Web Service**.
2. Select your repository: `samet168/E-commerce-Backend`.
3. Configure the settings:
   - **Name:** `ecommerce-backend`
   - **Region:** Singapore (or nearest)
   - **Branch:** `main`
   - **Runtime:** `Python 3`
   - **Build Command:** `pip install -r requirements.txt`
   - **Start Command:** `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
4. Configure `DATABASE_URL`, a unique `SECRET_KEY` (at least 32 characters),
   `ENVIRONMENT=production`, `CORS_ORIGINS`, and any optional OAuth/media values
   in the provider's private environment settings. Never copy credentials from
   source files or commit them to the repository.
5. Provision the first administrator through a secure one-time process; do not
   enable demo or default accounts in production.

The in-memory WebSocket event hub is intended for a single API process. Use a
shared broker such as Redis before running multiple API replicas.

---

## 📄 License
MIT License. Developed for Omni POS & Delivery Ecosystem.
