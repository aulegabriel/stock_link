"""Load realistic demo data so the system can be shown and tested.

    python manage.py seed_demo           # add demo data
    python manage.py seed_demo --reset   # delete the demo businesses first, then reload
"""
import random
from datetime import timedelta
from decimal import Decimal

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from accounts.models import User
from businesses.models import Business, Service
from inventory.models import Category, Product, StockTransaction
from inventory.services import record_transaction
from payments.gateways import VerifyResult
from payments.models import Payment
from payments.services import apply_verification

PASSWORD = "Demo@12345"

# (name, category, cost, price, unit, reorder_level, opening, daily_sales_range)
PROVISIONS = {
    "Beverages": [
        ("Evaporated milk (tin)", 450, 550, "piece", 24, 72, (2, 6)),
        ("Chocolate drink powder 400g", 2600, 3000, "piece", 8, 20, (0, 2)),
        ("Bottled water (pack of 12)", 1500, 1900, "pack", 10, 40, (1, 3)),
        ("Soft drink 50cl (crate)", 4200, 4800, "crate", 4, 12, (0, 1)),
        ("Malt drink 33cl", 380, 450, "piece", 24, 60, (2, 5)),
    ],
    "Groceries": [
        ("Instant noodles (carton of 40)", 9800, 11000, "carton", 5, 14, (0, 1)),
        ("Rice 5kg bag", 6800, 7800, "bag", 6, 18, (0, 2)),
        ("Semolina 1kg", 1400, 1650, "pack", 10, 30, (0, 3)),
        ("Granulated sugar 500g", 900, 1100, "pack", 12, 30, (1, 3)),
        ("Vegetable oil 1 litre", 2500, 2900, "litre", 8, 20, (0, 2)),
        ("Spaghetti 500g", 800, 950, "pack", 20, 50, (1, 4)),
    ],
    "Toiletries": [
        ("Bathing soap", 450, 600, "piece", 12, 36, (0, 3)),
        ("Toothpaste 140g", 900, 1150, "piece", 10, 24, (0, 2)),
    ],
    "Household": [
        ("Washing detergent 900g", 1800, 2200, "pack", 8, 20, (0, 2)),
        ("Tissue paper (pack of 4)", 1100, 1400, "pack", 10, 18, (0, 2)),
        ("Candles (pack of 6)", 600, 800, "pack", 6, 10, (0, 1)),
    ],
}

OTHER_BUSINESSES = [
    {
        "name": "Terkula Electricals & Services",
        "owner": ("Terkula Ayua", "terkula@demo.ng"),
        "business_type": "both", "category": "electrical",
        "description": "Electrical materials and certified electricians for house wiring, fault finding, "
                       "fan and light installation. Fast response within Makurdi.",
        "address": "12 Gboko Road, High Level", "city": "Makurdi", "state": "Benue",
        "whatsapp": "08031234501", "hours": "Mon–Sat, 8am – 6pm",
        "products": {"Cables": [("2.5mm single-core cable (roll)", 26000, 31000, "roll", 3, 8),
                                ("1.5mm single-core cable (roll)", 18000, 21500, "roll", 3, 6)],
                     "Fittings": [("13A wall socket", 1200, 1600, "piece", 10, 40),
                                  ("1-gang light switch", 700, 1000, "piece", 10, 35),
                                  ("15W LED bulb", 900, 1300, "piece", 20, 15),
                                  ("Extension box (4-way)", 3500, 4500, "piece", 5, 12)]},
        "services": [("Fault finding and repair", "Diagnose and fix power faults, tripping breakers and dead sockets.", 5000, "per visit"),
                     ("Ceiling fan installation", "Mount and wire one ceiling fan, including regulator.", 7000, "per fan"),
                     ("House wiring", "Complete wiring for new buildings. Quote after site inspection.", None, "")],
    },
    {
        "name": "Mngohol Fashion House",
        "owner": ("Mngohol Tyav", "mngohol@demo.ng"),
        "business_type": "both", "category": "tailoring",
        "description": "Native and English wear for men and women: kaftans, agbada, gowns and Tiv A'nger styles. "
                       "We also sell fabrics and sewing materials.",
        "address": "Shop 21, Modern Market", "city": "Makurdi", "state": "Benue",
        "whatsapp": "08031234502", "hours": "Mon–Sat, 9am – 7pm",
        "products": {"Fabrics": [("Ankara fabric (yard)", 1800, 2500, "yard", 20, 60),
                                 ("A'nger fabric (yard)", 3500, 4500, "yard", 10, 25),
                                 ("Lace fabric (yard)", 5000, 6500, "yard", 10, 8)],
                     "Materials": [("Polyester thread spool", 250, 400, "piece", 15, 40),
                                   ("Buttons (pack of 12)", 300, 500, "pack", 10, 25)]},
        "services": [("Sew native attire", "Kaftan, senator or gown. You bring the fabric or buy from us.", 15000, "starting from"),
                     ("Clothing adjustment", "Take in, let out, shorten or repair.", 2000, "per item"),
                     ("Wedding / group outfits", "Bulk orders for weddings and events.", None, "")],
    },
    {
        "name": "Aondona Plumbing Works",
        "owner": ("Aondona Iyorkyaa", "aondona@demo.ng"),
        "business_type": "both", "category": "plumbing",
        "description": "Leaking pipes, blocked drains, water heaters, overhead tanks and pump installation. "
                       "We carry common parts so most jobs are done on the first visit.",
        "address": "North Bank", "city": "Makurdi", "state": "Benue",
        "whatsapp": "08031234503", "hours": "Every day, 7am – 7pm",
        "products": {"Pipes & fittings": [("PVC pipe ¾ inch (length)", 1800, 2400, "piece", 10, 30),
                                          ("PVC elbow ¾ inch", 150, 250, "piece", 30, 80),
                                          ("Pipe gum (tin)", 1200, 1600, "piece", 5, 10)],
                     "Taps": [("Kitchen sink tap", 4500, 6000, "piece", 3, 6)]},
        "services": [("Fix leaking pipe or tap", "Locate and repair leaks. Parts charged separately.", 5000, "per visit"),
                     ("Water heater installation", "Install and connect a wall-mounted water heater.", 15000, ""),
                     ("Pump and tank plumbing", "Surface pump, overhead tank and borehole connections.", None, "")],
    },
    {
        "name": "Cool Breeze AC Services",
        "owner": ("Msughter Gbaden", "msughter@demo.ng"),
        "business_type": "services", "category": "ac_repair",
        "description": "Air-conditioner servicing, gas refill, repair and installation for homes and offices.",
        "address": "Wadata", "city": "Makurdi", "state": "Benue",
        "whatsapp": "08031234504", "hours": "Mon–Sat, 8am – 6pm",
        "products": {},
        "services": [("AC servicing", "Clean filters, coils and drain for one split unit.", 8000, "per unit"),
                     ("Gas refill", "Leak test and refrigerant top-up.", 18000, "starting from"),
                     ("AC installation", "Install a new split unit, including bracket and piping up to 3m.", 25000, "")],
    },
    {
        "name": "Iorhemba Auto Mechanic",
        "owner": ("Iorhemba Shima", "iorhemba@demo.ng"),
        "business_type": "services", "category": "mechanic",
        "description": "Engine, gearbox, brake and suspension repairs for cars and buses. Call or WhatsApp for a quote.",
        "address": "Kanshio", "city": "Makurdi", "state": "Benue",
        "whatsapp": "08031234505", "hours": "Mon–Sat, 8am – 6pm",
        "products": {}, "accept_payments": False,
        "services": [("Car diagnosis", "Computer diagnosis and inspection.", None, ""),
                     ("Brake pad replacement", "Front or rear, labour only.", None, "")],
    },
]


class Command(BaseCommand):
    help = "Create demo businesses, products, stock transactions and payments."

    def add_arguments(self, parser):
        parser.add_argument("--reset", action="store_true", help="Delete existing demo data first.")

    @transaction.atomic
    def handle(self, *args, **opts):
        random.seed(2026)
        demo_emails = ["admin@demo.ng", "staff@demo.ng"] + [b["owner"][1] for b in OTHER_BUSINESSES]
        if opts["reset"]:
            business_ids = set(User.objects.filter(email__in=demo_emails).values_list("business_id", flat=True))
            Payment.objects.filter(business_id__in=business_ids).delete()
            Business.objects.filter(pk__in=business_ids).delete()
            User.objects.filter(email__in=demo_emails).delete()
        elif User.objects.filter(email="admin@demo.ng").exists():
            self.stdout.write(self.style.WARNING("Demo data already exists. Use --reset to reload it."))
            return

        now = timezone.now()
        # Day 0 = midnight 30 days ago; the loop runs up to yesterday so no entry is in the future.
        start = timezone.localtime(now).replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=30)
        keep_low = {"Rice 5kg bag", "Instant noodles (carton of 40)", "Granulated sugar 500g", "Candles (pack of 6)",
                    "Vegetable oil 1 litre"}

        # ---- Main demo business: a provisions store with daily sales history
        shop = Business.objects.create(
            name="Wurukum Provisions Store", business_type="products", category="retail",
            description="Groceries, beverages, toiletries and household items at fair prices. "
                        "Order on WhatsApp or pay online and pick up at the shop.",
            address="7 Wurukum Market Road", city="Makurdi", state="Benue",
            phone="08031234500", whatsapp="08031234500", email="wurukumstore@demo.ng",
            opening_hours="Mon–Sat, 7am – 9pm; Sun, 1pm – 8pm",
        )
        admin = self._user(shop, "Doosuur Iorliam", "admin@demo.ng", User.Role.ADMIN)
        staff = self._user(shop, "Terver Aondoakaa", "staff@demo.ng", User.Role.STAFF)

        shop_products = []
        for cat_name, items in PROVISIONS.items():
            cat = Category.objects.create(business=shop, name=cat_name)
            for name, cost, price, unit, reorder, opening, sales_range in items:
                p = Product.objects.create(
                    business=shop, category=cat, name=name, unit=unit, cost_price=Decimal(cost),
                    price=Decimal(price), reorder_level=reorder, sku=f"WPS-{len(shop_products) + 101}",
                )
                record_transaction(product=p, transaction_type="stock_in", quantity=opening, user=admin,
                                   note="Opening stock", date=start + timedelta(hours=8))
                shop_products.append((p, reorder, sales_range))

        # 30 days of activity: sales most days, restocks when low, a few other movements.
        for day in range(1, 30):  # day 29 = yesterday
            day_time = start + timedelta(days=day)
            for p, reorder, (lo, hi) in shop_products:
                p.refresh_from_db()
                qty = random.randint(lo, hi)
                if qty and p.quantity >= qty:
                    record_transaction(product=p, transaction_type="sale", quantity=qty,
                                       user=random.choice([admin, staff, staff]),
                                       date=day_time + timedelta(hours=random.randint(8, 18), minutes=random.randint(0, 59)))
                p.refresh_from_db()
                # Restock items when they run low, but leave a few low so the warnings show.
                if p.quantity <= reorder and (p.name not in keep_low or day < 18) and random.random() < 0.75:
                    record_transaction(product=p, transaction_type="stock_in", quantity=reorder * 3, user=admin,
                                       reference=f"INV-{random.randint(1000, 9999)}", note="Supplier delivery",
                                       date=day_time + timedelta(hours=20, minutes=30))
            # Customers paying online from the public page (recorded as sales automatically)
            online = {26: ("Malt drink", 6, "Ene Ochai", "ene@example.com", "08061112233"),
                      28: ("Bottled water", 3, "Sesugh Kpev", "sesugh@example.com", "08061112244")}
            if day in online:
                prefix, qty, cname, cemail, cphone = online[day]
                self._payment(shop, Product.objects.get(business=shop, name__startswith=prefix), qty,
                              cname, cemail, cphone, "success", day_time + timedelta(hours=20))
            if day % 9 == 0:
                p = random.choice(shop_products)[0]
                p.refresh_from_db()
                if p.quantity > 2:
                    record_transaction(product=p, transaction_type="damage", quantity=1, user=staff,
                                       note="Damaged packaging", date=day_time + timedelta(hours=19, minutes=30))

        # Low items that ran out get a small part-delivery, so the demo shows "low" as well as "out".
        yesterday_close = start + timedelta(days=29, hours=20, minutes=45)
        for p, reorder, _ in shop_products:
            p.refresh_from_db()
            if p.name in keep_low and p.quantity > reorder:
                record_transaction(product=p, transaction_type="sale", quantity=p.quantity - random.randint(1, reorder - 1),
                                   user=admin, note="Bulk order (caterer)", date=start + timedelta(days=29, hours=19, minutes=5))
                p.refresh_from_db()
            if p.name in keep_low and p.name != "Candles (pack of 6)" and p.quantity < 2:
                record_transaction(product=p, transaction_type="stock_in", quantity=random.randint(2, max(reorder - 1, 2)),
                                   user=admin, note="Part delivery", date=yesterday_close)

        # A few sales earlier today (only if the shop has been open a while).
        today_open = start + timedelta(days=30, hours=8)
        open_minutes = int((now - today_open).total_seconds() // 60) - 60
        if open_minutes > 30:
            for p, _, _ in random.sample(shop_products, 6):
                p.refresh_from_db()
                if p.quantity > 1 and p.name not in keep_low:
                    record_transaction(product=p, transaction_type="sale", quantity=1, user=staff,
                                       date=today_open + timedelta(minutes=random.randint(0, open_minutes)))

        # Make sure the demo shows one item out of stock and some low.
        candles = Product.objects.get(business=shop, name__startswith="Candles")
        if candles.quantity:
            record_transaction(product=candles, transaction_type="sale", quantity=candles.quantity, user=staff,
                               note="Bulk purchase", date=now - timedelta(minutes=50))

        # Online payments for the shop
        self._payment(shop, Product.objects.get(business=shop, name__startswith="Evaporated"), 12, "Blessing Ode", "blessing@example.com", "08061112255", "fail", now - timedelta(days=2))
        self._payment(shop, Product.objects.get(business=shop, name__startswith="Malt"), 6, "Paul Agbo", "paul@example.com", "08061112266", None, now - timedelta(hours=2))

        # ---- Other businesses (artisans and service providers)
        for spec in OTHER_BUSINESSES:
            b = Business.objects.create(
                name=spec["name"], business_type=spec["business_type"], category=spec["category"],
                description=spec["description"], address=spec["address"], city=spec["city"], state=spec["state"],
                phone=spec["whatsapp"], whatsapp=spec["whatsapp"], opening_hours=spec["hours"],
                accept_online_payments=spec.get("accept_payments", True),
            )
            owner = self._user(b, spec["owner"][0], spec["owner"][1], User.Role.ADMIN)
            for cat_name, items in spec["products"].items():
                cat = Category.objects.create(business=b, name=cat_name)
                for name, cost, price, unit, reorder, opening in items:
                    p = Product.objects.create(business=b, category=cat, name=name, unit=unit,
                                               cost_price=Decimal(cost), price=Decimal(price), reorder_level=reorder)
                    record_transaction(product=p, transaction_type="stock_in", quantity=opening, user=owner,
                                       note="Opening stock", date=start + timedelta(days=random.randint(0, 5)))
                    used = random.randint(0, max(opening // 3, 1))
                    if used:
                        record_transaction(product=p, transaction_type=random.choice(["sale", "issue"]), quantity=used,
                                           user=owner, note="Used on customer job" if random.random() < .5 else "",
                                           date=now - timedelta(days=random.randint(1, 20)))
            for name, desc, price, note in spec["services"]:
                s = Service.objects.create(business=b, name=name, description=desc,
                                           price=Decimal(price) if price else None, price_note=note)
                if price and random.random() < 0.7:
                    self._payment(b, s, 1, "Kator Ugbede", "kator@example.com", "08061112277", "success",
                                  now - timedelta(days=random.randint(1, 10)))

        self.stdout.write(self.style.SUCCESS("Demo data created."))
        self.stdout.write(f"  Administrator: admin@demo.ng / {PASSWORD}")
        self.stdout.write(f"  Staff:         staff@demo.ng / {PASSWORD}")
        self.stdout.write(f"  Other owners:  terkula@demo.ng, mngohol@demo.ng, aondona@demo.ng, msughter@demo.ng, iorhemba@demo.ng (same password)")

    def _user(self, business, full_name, email, role):
        user = User(username=email.split("@")[0], email=email, full_name=full_name, role=role, business=business)
        user.set_password(PASSWORD)
        user.save()
        return user

    def _payment(self, business, item, qty, name, email, phone, outcome, when):
        is_product = isinstance(item, Product)
        payment = Payment.objects.create(
            business=business, gateway="demo",
            item_type=Payment.ItemType.PRODUCT if is_product else Payment.ItemType.SERVICE,
            product=item if is_product else None, service=None if is_product else item,
            description=item.name, quantity=qty, unit_price=item.price, amount=item.price * qty,
            customer_name=name, customer_email=email, customer_phone=phone,
        )
        Payment.objects.filter(pk=payment.pk).update(created_at=when)
        if outcome:
            status = {"success": Payment.Status.SUCCESSFUL, "fail": Payment.Status.FAILED}[outcome]
            apply_verification(payment, VerifyResult(status=status, amount=payment.amount, raw={"demo_outcome": outcome}))
            Payment.objects.filter(pk=payment.pk, paid_at__isnull=False).update(paid_at=when + timedelta(minutes=3))
            StockTransaction.objects.filter(payments=payment).update(date=when + timedelta(minutes=3))
        return payment
