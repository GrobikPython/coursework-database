from datetime import date, timedelta
import random
from faker import Faker
from passlib.context import CryptContext
from sqlalchemy import select
from app.database import Base, SessionLocal, engine
from app.models import (Account, Apartment, Building, Charge, Contractor, Employee,
    Entrance, Meter, MeterReading, Owner, OwnershipShare, Payment, ResidentRequest,
    Service, Tariff, User)

fake = Faker("ru_RU")
pwd = CryptContext(schemes=["bcrypt"], deprecated="auto")

def seed():
    Base.metadata.create_all(engine)
    db = SessionLocal()
    try:
        if db.scalar(select(User).where(User.login == "admin")):
            return
        db.add_all([User(login="admin", password_hash=pwd.hash("admin123"), role="admin"), User(login="operator", password_hash=pwd.hash("operator123"), role="operator"), User(login="viewer", password_hash=pwd.hash("viewer123"), role="viewer")])
        services = [Service(name=n, unit=u) for n, u in [("Холодное водоснабжение", "м3"), ("Горячее водоснабжение", "м3"), ("Содержание жилья", "м2"), ("Электроэнергия", "кВт·ч")]]
        db.add_all(services); db.flush()
        db.add_all([Tariff(service_id=s.id, valid_from=date(2026,1,1), amount=random.uniform(4, 15)) for s in services])
        db.add_all([Contractor(name=fake.company(), phone=fake.phone_number()) for _ in range(12)])
        db.add_all([Employee(full_name=fake.name(), position=random.choice(["Диспетчер", "Инженер", "Мастер"])) for _ in range(20)])
        db.flush()
        for bno in range(1, 6):
            b = Building(address=f"г. Белгород, ул. Примерная, д. {bno}", year_built=random.randint(1975, 2022)); db.add(b); db.flush()
            for eno in range(1, 4):
                e = Entrance(building_id=b.id, number=eno); db.add(e); db.flush()
                for ano in range(1, 21):
                    a = Apartment(building_id=b.id, entrance_id=e.id, number=(eno-1)*20+ano, area=random.uniform(35, 95)); db.add(a); db.flush()
                    owner = Owner(full_name=fake.name(), phone=fake.unique.phone_number(), email=fake.unique.email()); db.add(owner); db.flush()
                    db.add(OwnershipShare(apartment_id=a.id, owner_id=owner.id, share=1))
                    acc = Account(apartment_id=a.id, account_number=f"2026{bno:02d}{a.id:06d}"); db.add(acc); db.flush()
                    for s in services:
                        meter = Meter(apartment_id=a.id, service_id=s.id, serial_number=f"M-{a.id}-{s.id}", installed_at=date(2021,1,1)); db.add(meter); db.flush()
                        for month in range(1, 13):
                            rd = date(2026, month, 28); db.add(MeterReading(meter_id=meter.id, reading_date=rd, value=random.uniform(10, 500)))
                        amount = round(float(a.area) * random.uniform(4, 12), 2)
                        paid = round(amount * random.uniform(0, .9), 2) if a.number % 10 == 0 else amount
                        db.add(Charge(account_id=acc.id, service_id=s.id, period=date(2026, 1, 1), amount=amount, paid=paid))
                    for month in range(2, 6):
                        db.add(Payment(account_id=acc.id, payment_date=date(2026, month, 10),
                                       amount=random.uniform(300, 5000), purpose="Оплата ЖКУ"))
                    for category, description in [
                        ("Сантехника", "Протекает кран в ванной комнате."),
                        ("Электрика", "Не работает освещение в подъезде."),
                        ("Уборка", "Требуется уборка лестничной площадки."),
                        ("Отопление", "Радиатор отопления не нагревается."),
                    ]:
                        db.add(ResidentRequest(apartment_id=a.id, category=category, description=description))
        db.commit()
    finally:
        db.close()

if __name__ == "__main__":
    seed()
