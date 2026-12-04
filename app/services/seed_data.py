from sqlalchemy.orm import Session
from sqlalchemy import DateTime, Float, Integer, String, inspect, text
from app.models.product import Product
from app.models.category import Category
from app.models.branch import Branch
from app.models.user import User, UserRole
from app.core.security import get_password_hash
from app.core.config import settings

SAMPLE_CATEGORIES = [
    {
        "name": "Coffee & Drinks",
        "slug": "coffee-drinks",
        "description": "កាហ្វេស្រស់ តែបៃតង ភេសជ្ជៈត្រជាក់ និងទឹកផ្លែឈើ",
        "icon_name": "Coffee",
        "image_url": "https://images.unsplash.com/photo-1517701550927-30cf4ba1dba5?auto=format&fit=crop&w=400&q=80",
        "display_order": 1,
        "is_active": True,
    },
    {
        "name": "Burgers & Fast Food",
        "slug": "burgers",
        "description": "ប៊ឺហ្គឺរសាច់គោអូស្ត្រាលី ដំឡូងបារាំងបំពង នំសាំងវិច",
        "icon_name": "Utensils",
        "image_url": "https://images.unsplash.com/photo-1568901346375-23c9450c58cd?auto=format&fit=crop&w=400&q=80",
        "display_order": 2,
        "is_active": True,
    },
    {
        "name": "Pizza Supreme",
        "slug": "pizza",
        "description": "ភីហ្សាគែមស្រួយ ឈីស Mozzarella យ៉ាងជោកជាំ",
        "icon_name": "Pizza",
        "image_url": "https://images.unsplash.com/photo-1628840042765-356cda07504e?auto=format&fit=crop&w=400&q=80",
        "display_order": 3,
        "is_active": True,
    },
    {
        "name": "Asian Delights",
        "slug": "asian-food",
        "description": "បាយឆាឡុកឡាក់ គុយទាវ ស៊ូស៊ី និងម្ហូបខ្មែរឆ្ងាញ់ៗ",
        "icon_name": "Soup",
        "image_url": "https://images.unsplash.com/photo-1546069901-ba9599a7e63c?auto=format&fit=crop&w=400&q=80",
        "display_order": 4,
        "is_active": True,
    },
    {
        "name": "Desserts & Bakery",
        "slug": "desserts",
        "description": "នំបុ័ង ដុតថ្មីៗ ខេកសូកូឡា និងការ៉េម",
        "icon_name": "Cake",
        "image_url": "https://images.unsplash.com/photo-1606313564200-e75d5e30476c?auto=format&fit=crop&w=400&q=80",
        "display_order": 5,
        "is_active": True,
    },
]

SAMPLE_BRANCHES = [
    {
        "name": "Toul Kork Flagship Store",
        "code": "TK-01",
        "address": "Street 315, Sangkat Boeng Kak 1, Khan Toul Kork, Phnom Penh",
        "phone": "+855 23 888 101",
        "latitude": 11.5732,
        "longitude": 104.8967,
        "opening_hours": "07:00 AM - 10:00 PM",
        "is_active": True,
    },
    {
        "name": "BKK1 Royal Branch",
        "code": "BKK-01",
        "address": "Street 51, Sangkat Boeung Keng Kang 1, Khan Boeung Keng Kang, Phnom Penh",
        "phone": "+855 23 888 102",
        "latitude": 11.5516,
        "longitude": 104.9272,
        "opening_hours": "06:30 AM - 11:00 PM",
        "is_active": True,
    },
    {
        "name": "Sen Sok Mega Branch",
        "code": "SS-01",
        "address": "Street 1003, Sangkat Phnom Penh Thmey, Khan Sen Sok, Phnom Penh",
        "phone": "+855 23 888 103",
        "latitude": 11.5855,
        "longitude": 104.8821,
        "opening_hours": "08:00 AM - 10:00 PM",
        "is_active": True,
    },
]

SAMPLE_PRODUCTS = [
    {
        "barcode": "89350012001",
        "name": "Classic Cheeseburger Deluxe",
        "description": "សាច់គោអូស្ត្រាលីបន្ទះធំ ឈីស Cheddar រលាយ ប៉េងប៉ោះស្រស់ និងទឹកជ្រលក់ពិសេស",
        "price": 4.50,
        "cost_price": 2.20,
        "original_price": 5.50,
        "category": "Burgers & Fast Food",
        "image_url": "https://images.unsplash.com/photo-1568901346375-23c9450c58cd?auto=format&fit=crop&w=600&q=80",
        "rating": 4.9,
        "delivery_time_mins": 20,
        "is_featured": True,
        "stock": 50,
    },
    {
        "barcode": "89350012002",
        "name": "Pepperoni Supreme Pizza",
        "description": "ភីហ្សាស្រួយគែម ឈីស Mozzarella យ៉ាងជោកជាំ បន្ទះសាច់ក្រក Pepperoni ឈ្ងុយឆ្ងាញ់",
        "price": 8.99,
        "cost_price": 4.50,
        "original_price": 11.00,
        "category": "Pizza Supreme",
        "image_url": "https://images.unsplash.com/photo-1628840042765-356cda07504e?auto=format&fit=crop&w=600&q=80",
        "rating": 4.8,
        "delivery_time_mins": 25,
        "is_featured": True,
        "stock": 35,
    },
    {
        "barcode": "89350012003",
        "name": "បាយឆាឡុកឡាក់សាច់គោ (Lok Lak)",
        "description": "សាច់គោផុយឆាម្រេចកំពតពិតៗ ជាមួយបាយឆាពងមាន់ ប៉េងប៉ោះ និងទឹកត្រីកោះកុង",
        "price": 3.75,
        "cost_price": 1.90,
        "original_price": 4.25,
        "category": "Asian Delights",
        "image_url": "https://images.unsplash.com/photo-1546069901-ba9599a7e63c?auto=format&fit=crop&w=600&q=80",
        "rating": 5.0,
        "delivery_time_mins": 15,
        "is_featured": True,
        "stock": 40,
    },
    {
        "barcode": "89350012004",
        "name": "Iced Caramel Macchiato",
        "description": "កាហ្វេ Espresso ឈ្ងុយដិតស្រស់ៗ ជាមួយទឹកដោះគោ និងស៊ីរ៉ូ Caramel ផ្អែមស្រទន់",
        "price": 2.25,
        "cost_price": 0.80,
        "original_price": 2.75,
        "category": "Coffee & Drinks",
        "image_url": "https://images.unsplash.com/photo-1517701550927-30cf4ba1dba5?auto=format&fit=crop&w=600&q=80",
        "rating": 4.7,
        "delivery_time_mins": 15,
        "is_featured": False,
        "stock": 100,
    },
    {
        "barcode": "89350012005",
        "name": "Matcha Green Tea Latte",
        "description": "តែបៃតងជប៉ុន Uji Matcha សុទ្ធ ១០០% លាយទឹកដោះគោស្រស់ រសជាតិស្រទន់",
        "price": 2.50,
        "cost_price": 1.00,
        "original_price": 3.00,
        "category": "Coffee & Drinks",
        "image_url": "https://images.unsplash.com/photo-1536256263959-770b48d82b0a?auto=format&fit=crop&w=600&q=80",
        "rating": 4.9,
        "delivery_time_mins": 15,
        "is_featured": True,
        "stock": 80,
    },
    {
        "barcode": "89350012006",
        "name": "Crispy Golden French Fries",
        "description": "ដំឡូងបារាំងបំពងស្រួយពណ៌មាស ប្រឡាក់អំបិលម៉ត់ និងម្សៅឈីស",
        "price": 1.75,
        "cost_price": 0.60,
        "original_price": 2.20,
        "category": "Burgers & Fast Food",
        "image_url": "https://images.unsplash.com/photo-1576107232684-1279f3908594?auto=format&fit=crop&w=600&q=80",
        "rating": 4.6,
        "delivery_time_mins": 15,
        "is_featured": False,
        "stock": 60,
    },
    {
        "barcode": "89350012007",
        "name": "Japanese Salmon Sushi Roll",
        "description": "ស៊ូស៊ីត្រីសាម៉ុនស្រស់ពីន័រវែស រុំសារ៉ាយ និងផ្លែប័រ (Avocado)",
        "price": 6.50,
        "cost_price": 3.50,
        "original_price": 7.50,
        "category": "Asian Delights",
        "image_url": "https://images.unsplash.com/photo-1579871494447-9811cf80d66c?auto=format&fit=crop&w=600&q=80",
        "rating": 4.9,
        "delivery_time_mins": 25,
        "is_featured": False,
        "stock": 25,
    },
    {
        "barcode": "89350012008",
        "name": "Chocolate Lava Cake",
        "description": "នំខេកសូកូឡាក្តៅហូរស្រក់ទឹកសូកូឡាអមដោយស្ករគ្រាប់ និងផ្លែស្រ្តប៊ែរី",
        "price": 3.20,
        "cost_price": 1.20,
        "original_price": 3.80,
        "category": "Desserts & Bakery",
        "image_url": "https://images.unsplash.com/photo-1606313564200-e75d5e30476c?auto=format&fit=crop&w=600&q=80",
        "rating": 4.8,
        "delivery_time_mins": 20,
        "is_featured": True,
        "stock": 30,
    }
]

def migrate_and_seed(db: Session):
    """Ensure database schema is aligned and pre-populated."""
    inspector = inspect(db.get_bind())
    if "users" in inspector.get_table_names():
        existing_columns = {column["name"] for column in inspector.get_columns("users")}
        for column_name in ("hashed_password", "phone"):
            if column_name not in existing_columns:
                db.execute(text(f"ALTER TABLE users ADD COLUMN {column_name} VARCHAR"))
        db.commit()

    if "orders" in inspector.get_table_names():
        existing_columns = {column["name"] for column in inspector.get_columns("orders")}
        new_columns = {
            "driver_user_id": Integer(),
            "driver_latitude": Float(),
            "driver_longitude": Float(),
            "driver_location_updated_at": DateTime(timezone=True),
            "driver_accept_status": String(),
            "delivery_latitude": Float(),
            "delivery_longitude": Float(),
        }
        for column_name, column_type in new_columns.items():
            if column_name not in existing_columns:
                sql_type = column_type.compile(dialect=db.get_bind().dialect)
                db.execute(
                    text(f"ALTER TABLE orders ADD COLUMN {column_name} {sql_type}")
                )
        db.execute(
            text(
                "CREATE INDEX IF NOT EXISTS ix_orders_driver_user_id "
                "ON orders (driver_user_id)"
            )
        )
        db.commit()

    if settings.SEED_ADMIN_EMAIL and settings.SEED_ADMIN_PASSWORD:
        admin_email = settings.SEED_ADMIN_EMAIL.strip().lower()
        admin = db.query(User).filter(User.email == admin_email).first()
        if not admin:
            db.add(
                User(
                    email=admin_email,
                    full_name="Omni Administrator",
                    role=UserRole.ADMIN.value,
                    hashed_password=get_password_hash(settings.SEED_ADMIN_PASSWORD),
                    is_active=True,
                )
            )
            db.commit()

    # 3. Seed Categories
    if db.query(Category).count() == 0:
        for cat in SAMPLE_CATEGORIES:
            db.add(Category(**cat))
        db.commit()
        print(f"[OK] Seeded {len(SAMPLE_CATEGORIES)} categories.")

    # 4. Seed Branches
    if db.query(Branch).count() == 0:
        for br in SAMPLE_BRANCHES:
            db.add(Branch(**br))
        db.commit()
        print(f"[OK] Seeded {len(SAMPLE_BRANCHES)} store branches.")

    # 5. Seed Products
    if db.query(Product).count() == 0:
        for p_data in SAMPLE_PRODUCTS:
            db.add(Product(**p_data))
        db.commit()
        print(f"[OK] Seeded {len(SAMPLE_PRODUCTS)} products.")
