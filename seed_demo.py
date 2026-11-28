"""Create a demo user with sample invoices so the dashboard and chatbot have data.
Usage:  python seed_demo.py     ->  login: demo@example.com / Demo@12345
"""
import random
from datetime import date, timedelta
from app import create_app, db
from app.models import User, Invoice, LineItem

app = create_app()
with app.app_context():
    u = User.query.filter_by(email="demo@example.com").first()
    if u:
        print("Demo user already exists.")
        raise SystemExit
    u = User(name="Demo User", email="demo@example.com")
    u.set_password("Demo@12345")
    db.session.add(u)
    db.session.flush()
    random.seed(7)
    customers = ["ABC Company", "Sunrise Electronics", "Kaveri Traders", "Madurai Textiles", "Chola Foods"]
    products = [("Laptop", 52000), ("Office Chair", 6500), ("Printer", 14000), ("Software License", 9000), ("Consulting (hours)", 1500)]
    today = date.today()
    n = 0
    for m in range(6):
        month_start = (today.replace(day=1) - timedelta(days=30 * m)).replace(day=1)
        for k in range(random.randint(2, 4)):
            n += 1
            p, rate = random.choice(products)
            qty = random.randint(1, 5)
            sub = qty * rate
            gst = round(sub * 0.18, 2)
            d = month_start + timedelta(days=random.randint(0, 25))
            inv = Invoice(user_id=u.id, invoice_number=f"INV-{n:03d}", invoice_type="sales", invoice_date=d,
                          due_date=d + timedelta(days=30), customer_name=random.choice(customers),
                          customer_gstin="33ABCDE1234F1Z5", subtotal=sub, gst_amount=gst, total=sub + gst,
                          status=random.choice(["paid", "paid", "pending"]))
            inv.items = [LineItem(description=p, quantity=qty, rate=rate, gst_rate=18, amount=sub)]
            db.session.add(inv)
        n += 1
        sub = random.randint(5, 40) * 1000
        gst = round(sub * 0.18, 2)
        d = month_start + timedelta(days=random.randint(0, 25))
        e = Invoice(user_id=u.id, invoice_number=f"BILL-{n:03d}", invoice_type="expense", invoice_date=d,
                    due_date=d + timedelta(days=15), customer_name="Vendor Supplies Ltd", subtotal=sub, gst_amount=gst,
                    total=sub + gst, status="paid")
        e.items = [LineItem(description="Office supplies", quantity=1, rate=sub, gst_rate=18, amount=sub)]
        db.session.add(e)
    db.session.commit()
    print("Demo data created. Login: demo@example.com / Demo@12345")
