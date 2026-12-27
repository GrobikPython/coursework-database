import csv
import io
import os
from pathlib import Path
from secrets import compare_digest, token_urlsafe
from decimal import Decimal
from datetime import date, datetime
from fastapi import Depends, FastAPI, Form, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse, StreamingResponse
from fastapi.templating import Jinja2Templates
from passlib.context import CryptContext
from sqlalchemy import and_, cast, func, literal_column, or_, select, String, text
from sqlalchemy.exc import DataError, IntegrityError
from sqlalchemy.orm import Session
from starlette.middleware.sessions import SessionMiddleware
from .database import Base, engine, get_db
from .models import Apartment, Building, Charge, Payment, ResidentRequest, User
from .reports import report_routes

TABLES = {
    "buildings": "Дома", "entrances": "Подъезды", "apartments": "Помещения",
    "owners": "Собственники", "ownership_shares": "Доли собственности",
    "accounts": "Лицевые счета", "services": "Услуги", "tariffs": "Тарифы",
    "meters": "Приборы учёта", "meter_readings": "Показания",
    "charges": "Начисления", "payments": "Платежи", "resident_requests": "Заявки",
    "employees": "Сотрудники", "contractors": "Подрядчики",
}

COLUMNS = dict(id="ID", address="Адрес", year_built="Год постройки", number="Номер",
    building_id="ID дома", entrance_id="ID подъезда", apartment_id="ID помещения",
    owner_id="ID собственника", full_name="ФИО", area="Площадь, м²", phone="Телефон",
    email="Почта", share="Доля", account_number="Номер счёта", opened_at="Дата открытия",
    name="Название", unit="Единица измерения", service_id="ID услуги",
    valid_from="Действует с", amount="Сумма", serial_number="Серийный номер",
    installed_at="Дата установки", meter_id="ID прибора", reading_date="Дата показания",
    value="Значение", account_id="ID счёта", period="Период", paid="Оплачено",
    payment_date="Дата платежа", purpose="Назначение", contractor_id="ID подрядчика",
    employee_id="ID сотрудника", created_at="Создана", closed_at="Закрыта",
    category="Категория", status="Статус", description="Описание", position="Должность",
    debt="Задолженность")

app = FastAPI(title="Управляющая компания")
app.add_middleware(SessionMiddleware, secret_key=os.getenv("SECRET_KEY", "dev-secret"), max_age=3600)
templates = Jinja2Templates(directory="templates")
pwd = CryptContext(schemes=["bcrypt"], deprecated="auto")

@app.on_event("startup")
def startup():
    with engine.connect() as connection:
        connection.execute(select(1))

def current_user(request: Request, db: Session = Depends(get_db)):
    login = request.session.get("login")
    if not login:
        return None
    return db.scalar(select(User).where(User.login == login, User.is_blocked.is_(False)))

def require_user(user: User | None = Depends(current_user)):
    if user is None:
        raise HTTPException(401, "Войдите в систему")
    return user

app.include_router(report_routes(templates, require_user))

@app.get("/backups")
def backup_status(request: Request, user: User = Depends(require_user)):
    if user.role != "admin":
        raise HTTPException(403, "Требуется роль администратора")
    request.session.setdefault("csrf", token_urlsafe(32))
    log = Path("/backups/status.log")
    return templates.TemplateResponse(request, "backups.html", {
        "entries": log.read_text().splitlines()[-20:][::-1] if log.exists() else [],
        "csrf": request.session["csrf"], "pending": Path("/backups/request").exists(),
    })


@app.post("/backups")
def queue_backup(request: Request, csrf: str = Form(...), user: User = Depends(require_user)):
    if user.role != "admin" or not compare_digest(csrf.encode(), request.session.get("csrf", "").encode()):
        raise HTTPException(403, "Операция недоступна")
    Path("/backups/request").touch()
    return RedirectResponse("/backups", status_code=303)

@app.get("/", response_class=HTMLResponse)
def dashboard(request: Request, section: str = "buildings", page: int = Query(1, ge=1),
              q: str = Query("", max_length=150), sort: str = "id", direction: str = "asc",
              db: Session = Depends(get_db)):
    user = current_user(request, db)
    if not user:
        return templates.TemplateResponse(request, "workspace.html")
    can_edit = user.role == "operator" and section in TABLES
    table = None
    if section == "debtors":
        rows = debtors(db)
        total = len(rows)
        rows = rows[(page - 1) * 25:page * 25]
        columns = ["account_id", "debt"]
    elif section == "users":
        if user.role != "admin":
            raise HTTPException(403, "Требуется роль администратора")
        fields = (User.id, User.login, User.role, User.is_blocked)
        total = db.scalar(select(func.count(User.id)))
        rows = db.execute(select(*fields).order_by(User.id)
                          .limit(25).offset((page - 1) * 25)).mappings().all()
        columns = ["id", "login", "role", "is_blocked"]
    else:
        if section not in TABLES:
            raise HTTPException(404, "Раздел не найден")
        table = Base.metadata.tables[section]
        query = select(table)
        order = []
        if q.strip() and section == "resident_requests":
            russian = literal_column("'russian'")
            document = func.to_tsvector(russian, table.c.category + " " + table.c.description)
            terms = func.plainto_tsquery(russian, q.strip())
            query = query.where(document.bool_op("@@")(terms))
            order.append(func.ts_rank(document, terms).desc())
        elif q.strip():
            query = query.where(or_(*(cast(col, String).icontains(q.strip(), autoescape=True)
                                     for col in table.columns)))
        if sort in table.c and not order:
            order.append(table.c[sort].desc() if direction == "desc" else table.c[sort].asc())
        total = db.scalar(select(func.count()).select_from(query.subquery()))
        rows = db.execute(query.order_by(*order, *table.primary_key.columns)
                          .limit(25).offset((page - 1) * 25)).mappings().all()
        columns = list(table.columns.keys())
    return templates.TemplateResponse(request, "workspace.html", {
        "user": user, "tables": TABLES, "section": section, "page": page,
        "pages": max(1, (total + 24) // 25), "total": total, "rows": rows,
        "columns": columns, "labels": COLUMNS,
        "title": TABLES.get(section, "Пользователи" if section == "users" else "Реестр должников"),
        "can_edit": can_edit or section == "users",
        "can_delete": user.role == "admin" and section in TABLES,
        "csrf": request.session.setdefault("csrf", token_urlsafe(32)),
        "keys": list(table.primary_key.columns.keys()) if table is not None else ["id"],
        "q": q, "sort": sort, "direction": direction, "searchable": table is not None,
    }, headers={"Cache-Control": "no-store"})

@app.post("/login")
def login(request: Request, login: str = Form(...), password: str = Form(...), db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.login == login))
    if not user or user.is_blocked or not pwd.verify(password, user.password_hash):
        return templates.TemplateResponse(request, "workspace.html",
            {"error": "Неверный логин или пароль. Проверьте данные и повторите вход."},
            status_code=401)
    request.session.clear()
    request.session["login"] = user.login
    request.session["csrf"] = token_urlsafe(32)
    return RedirectResponse("/", status_code=303)

@app.post("/logout")
def logout(request: Request):
    request.session.clear()
    return RedirectResponse("/", status_code=303)

@app.get("/password")
def password_form(request: Request, user: User = Depends(require_user)):
    request.session.setdefault("csrf", token_urlsafe(32))
    return templates.TemplateResponse(request, "password.html", {"csrf": request.session["csrf"]})


@app.post("/password")
def change_password(request: Request, csrf: str = Form(...), old: str = Form(...),
                    new: str = Form(...), user: User = Depends(require_user),
                    db: Session = Depends(get_db)):
    token = request.session.get("csrf", "")
    if not token or not compare_digest(csrf.encode(), token.encode()):
        raise HTTPException(403, "Обновите форму и повторите действие")
    if len(old.encode()) > 72 or not pwd.verify(old, user.password_hash):
        error = "Текущий пароль указан неверно."
    elif len(new) < 8 or len(new.encode()) > 72:
        error = "Новый пароль должен содержать минимум 8 символов и не более 72 байт."
    else:
        user.password_hash = pwd.hash(new)
        db.commit()
        request.session.clear()
        return RedirectResponse("/", status_code=303)
    return templates.TemplateResponse(request, "password.html",
                                      {"csrf": token, "error": error}, status_code=422)

def editable_table(section, user):
    if section == "users" and user.role == "admin":
        return User.__table__
    if section in TABLES and user.role == "operator":
        return Base.metadata.tables[section]
    raise HTTPException(403, "У вашей роли нет прав на изменение этого раздела")


def row_filter(table, key):
    columns = list(table.primary_key.columns)
    parts = key.split(",")
    if len(parts) != len(columns):
        raise HTTPException(404, "Запись не найдена")
    try:
        return and_(*(col == int(part) for col, part in zip(columns, parts)))
    except ValueError:
        raise HTTPException(404, "Запись не найдена")


@app.post("/records/{section}/delete")
def delete_record(request: Request, section: str, key: str = Form(...),
                  csrf: str = Form(...), user: User = Depends(require_user),
                  db: Session = Depends(get_db)):
    token = request.session.get("csrf", "")
    if user.role != "admin" or section not in TABLES or not token or not compare_digest(csrf.encode(), token.encode()):
        raise HTTPException(403, "Удаление доступно только администратору")
    table = Base.metadata.tables[section]
    try:
        result = db.execute(table.delete().where(row_filter(table, key)))
        if not result.rowcount:
            raise HTTPException(404, "Запись не найдена")
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Запись связана с другими данными. Удаление невозможно.")
    return RedirectResponse(f"/?section={section}", status_code=303)


def record_form(request, table, section, key, values, error=None):
    if "csrf" not in request.session:
        request.session["csrf"] = token_urlsafe(32)
    return templates.TemplateResponse(request, "record.html", {
        "section": section, "title": TABLES.get(section, "Пользователи"),
        "key": key, "values": values, "error": error, "labels": COLUMNS,
        "fields": [c for c in table.columns if c.name not in {"id", "password_hash"}
                   and not (key and c.primary_key)],
        "csrf": request.session["csrf"],
    }, status_code=422 if error else 200)


@app.get("/records/{section}")
def edit_form(request: Request, section: str, key: str = "",
              user: User = Depends(require_user), db: Session = Depends(get_db)):
    table = editable_table(section, user)
    values = {}
    if key:
        row = db.execute(select(table).where(row_filter(table, key))).mappings().one_or_none()
        if row is None:
            raise HTTPException(404, "Запись не найдена")
        values = row
    return record_form(request, table, section, key, values)


@app.post("/records/{section}")
async def save_form(request: Request, section: str, key: str = "",
                    user: User = Depends(require_user), db: Session = Depends(get_db)):
    table = editable_table(section, user)
    form = await request.form()
    token = request.session.get("csrf")
    if not token or not compare_digest(str(form.get("csrf", "")).encode(), token.encode()):
        raise HTTPException(403, "Обновите форму и повторите действие")
    target = row_filter(table, key) if key else None
    converters = {int: int, Decimal: Decimal, date: date.fromisoformat,
                  datetime: datetime.fromisoformat, str: str, bool: lambda value: value == "true"}
    values = {}
    try:
        for col in table.columns:
            if col.name in {"id", "password_hash"} or (key and col.primary_key):
                continue
            raw = str(form.get(col.name, "")).strip()
            if raw:
                values[col.name] = converters[col.type.python_type](raw)
                if isinstance(values[col.name], Decimal) and not values[col.name].is_finite():
                    raise ValueError
            elif col.nullable:
                values[col.name] = None
            elif key or col.default is None:
                raise ValueError
        if section == "users":
            if values["role"] not in {"admin", "operator", "viewer"}:
                raise ValueError
            if key and int(key) == user.id and (values["role"] != "admin" or values["is_blocked"]):
                return record_form(request, table, section, key, form,
                                   "Нельзя заблокировать свою учётную запись или снять с неё роль администратора.")
            password = str(form.get("password", ""))
            if password or not key:
                if len(password) < 8 or len(password.encode()) > 72:
                    return record_form(request, table, section, key, form,
                                       "Пароль должен содержать минимум 8 символов и не более 72 байт.")
                values["password_hash"] = pwd.hash(password)
        if key:
            result = db.execute(table.update().where(target).values(**values))
            if not result.rowcount:
                raise HTTPException(404, "Запись не найдена")
        else:
            db.execute(table.insert().values(**values))
        db.commit()
    except (ValueError, ArithmeticError, IntegrityError, DataError):
        db.rollback()
        return record_form(request, table, section, key, form,
                           "Запись не сохранена. Проверьте обязательные поля, формат, уникальность и ID связанных записей.")
    return RedirectResponse(f"/?section={section}", status_code=303)

@app.get("/api/buildings", dependencies=[Depends(require_user)])
def buildings(db: Session = Depends(get_db)):
    return [{"id": b.id, "address": b.address, "year_built": b.year_built, "apartments": len(b.apartments)} for b in db.scalars(select(Building).order_by(Building.address)).all()]

@app.get("/api/apartments", dependencies=[Depends(require_user)])
def apartments(limit: int = 100, offset: int = 0, db: Session = Depends(get_db)):
    rows = db.execute(select(Apartment, Building.address).join(Building).order_by(Building.address, Apartment.number).limit(min(limit, 500)).offset(max(offset, 0))).all()
    return [{"id": a.id, "address": address, "number": a.number, "area": float(a.area)} for a, address in rows]

@app.get("/api/charges", dependencies=[Depends(require_user)])
def charges(limit: int = 100, offset: int = 0, db: Session = Depends(get_db)):
    rows = db.scalars(select(Charge).order_by(Charge.period.desc(), Charge.id.desc()).limit(min(limit, 500)).offset(max(offset, 0))).all()
    return [{"id": c.id, "account_id": c.account_id, "service_id": c.service_id, "period": c.period.isoformat(), "amount": float(c.amount), "paid": float(c.paid), "debt": round(float(c.amount - c.paid), 2)} for c in rows]

@app.get("/api/payments", dependencies=[Depends(require_user)])
def payments(limit: int = 100, offset: int = 0, db: Session = Depends(get_db)):
    rows = db.scalars(select(Payment).order_by(Payment.payment_date.desc(), Payment.id.desc()).limit(min(limit, 500)).offset(max(offset, 0))).all()
    return [{"id": p.id, "account_id": p.account_id, "date": p.payment_date.isoformat(), "amount": float(p.amount), "purpose": p.purpose} for p in rows]

@app.get("/api/requests", dependencies=[Depends(require_user)])
def requests_report(status: str | None = None, db: Session = Depends(get_db)):
    q = select(ResidentRequest).order_by(ResidentRequest.created_at.desc())
    if status:
        q = q.where(ResidentRequest.status == status)
    return [{"id": r.id, "category": r.category, "status": r.status, "description": r.description, "created_at": r.created_at.isoformat()} for r in db.scalars(q).all()]

@app.get("/api/reports/debtors", dependencies=[Depends(require_user)])
def debtors(db: Session = Depends(get_db)):
    rows = db.execute(select(Charge.account_id, func.sum(Charge.amount - Charge.paid).label("debt")).group_by(Charge.account_id).having(func.sum(Charge.amount - Charge.paid) > 0)).all()
    return [{"account_id": account_id, "debt": float(debt)} for account_id, debt in rows]

@app.get("/api/reports/debtors.csv", dependencies=[Depends(require_user)])
def debtors_csv(db: Session = Depends(get_db)):
    data = debtors(db)
    out = io.StringIO(); writer = csv.DictWriter(out, fieldnames=["account_id", "debt"]); writer.writeheader(); writer.writerows(data); out.seek(0)
    return StreamingResponse(iter([out.getvalue()]), media_type="text/csv", headers={"Content-Disposition": "attachment; filename=debtors.csv"})

@app.get("/health")
def health():
    return {"status": "ok"}
