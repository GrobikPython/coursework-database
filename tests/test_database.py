import os
from datetime import date
from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.database import SessionLocal
from app.models import Building, Payment

pytestmark = pytest.mark.skipif(not os.getenv("UK_TEST_URL"), reason="Requires PostgreSQL")


def test_payment_requires_existing_account():
    with SessionLocal() as db:
        db.add(Payment(account_id=-1, payment_date=date(2026, 1, 1),
                       amount=500, purpose="Проверка внешнего ключа"))
        with pytest.raises(IntegrityError) as error:
            db.flush()
        assert error.value.orig.sqlstate == "23503"
        db.rollback()


def test_rollback_removes_uncommitted_building():
    address = f"transaction-test-{uuid4()}"
    with SessionLocal() as db:
        db.add(Building(address=address, year_built=2020))
        db.flush()
        query = select(Building.id).where(Building.address == address)
        assert db.scalar(query)
        db.rollback()
        assert db.scalar(query) is None
