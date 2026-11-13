# 🚀 E-Commerce & POS Delivery Backend API

An enterprise-grade, high-performance REST API built with **FastAPI**, **Neon Cloud PostgreSQL (Serverless)**, **SQLAlchemy 2.0**, and **Cloudinary CDN Media Storage**. Fully compatible with web dashboards, mobile apps, and microservices.

---

## 🌟 Key Features

- **⚡ Fast & Modern:** Built on FastAPI with asynchronous performance and Python 3.12 support.
- **🐘 Cloud Database:** Integrated with Neon Cloud Serverless PostgreSQL with auto-migration and auto-seeding.
- **🔐 Multi-Role JWT Security:**
  - `admin`: Full system control (inventory, users, branches, orders).
  - `cashier`: Point of Sale order entry and receipt management.
  - `driver`: Real-time order status updates and delivery tracking.
  - `customer`: Product browsing, cart checkout, and live order tracking.
- **☁️ Cloudinary Storage:** Direct cloud media uploads for product photos and user avatars.
- **📡 Real-Time Order Tracking:** Real-time delivery timeline steps and status updates.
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

---

## ☁️ Deploying to Render (Render.com)

### Method A: One-Click Blueprint (Recommended)
1. Push this repository to your GitHub: `https://github.com/samet168/E-commerce-Backend.git`.
2. Go to [Render Dashboard](https://dashboard.render.com).
3. Click **New +** → **Blueprint**.
4. Connect the `E-commerce-Backend` repository.
5. Render will automatically read `render.yaml`.
6. Fill in the required environment variables:
   - `DATABASE_URL`: Your Neon PostgreSQL connection string.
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
4. Under **Environment Variables**, add:
   | Key | Value |
   |---|---|
   | `PYTHON_VERSION` | `3.12.0` |
   | `DATABASE_URL` | `postgresql://neondb_owner:npg_WQKMfo37jbAG@ep-solitary-recipe-b5pn7utj-pooler.c-7.us-east-2.aws.neon.tech/neondb?sslmode=require` |
   | `SECRET_KEY` | `SUPER_SECRET_KEY_FOR_JWT_AUTHENTICATION_OMNI_POS_2026_SECURE` |
   | `ALGORITHM` | `HS256` |
   | `ACCESS_TOKEN_EXPIRE_MINUTES` | `10080` |
   | `CLOUDINARY_CLOUD_NAME` | `dedbijrpm` |
   | `CLOUDINARY_API_KEY` | `214689579787225` |
   | `CLOUDINARY_API_SECRET` | `iSMOjoiGU7zjAjCskUXELQHGU8o` |
   | `CLOUDINARY_URL` | `cloudinary://214689579787225:iSMOjoiGU7zjAjCskUXELQHGU8o@dedbijrpm` |
   | `GOOGLE_CLIENT_ID` | `643600505402-qfbt52mg2j51v9jmnam1cso3mslpnhhi.apps.googleusercontent.com` |
5. Click **Create Web Service**. Render will build and deploy your API live!

---

## 🔑 Default Accounts (Pre-Seeded)

- **Admin Account:**
  - Email: `admin@omni.com`
  - Password: `admin123`
  - Role: `admin`

- **Cashier Account:**
  - Email: `cashier@omni.com`
  - Password: `cashier123`
  - Role: `cashier`

---

## 📄 License
MIT License. Developed for Omni POS & Delivery Ecosystem.
