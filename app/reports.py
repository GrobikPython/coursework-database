import csv
import io
from datetime import date, datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from sqlalchemy import text
from sqlalchemy.orm import Session

from .database import get_db

REPORTS = {
    "debts": ("Задолженность по лицевым счетам", """
        SELECT a.account_number, b.address, p.number AS apartment,
               sum(c.amount-c.paid) AS debt
        FROM charges c JOIN accounts a ON a.id=c.account_id
        JOIN apartments p ON p.id=a.apartment_id JOIN buildings b ON b.id=p.building_id
        WHERE c.period BETWEEN :start AND :end
        GROUP BY a.account_number,b.address,p.number
        HAVING sum(c.amount-c.paid)>0 ORDER BY debt DESC, a.account_number
    """),
    "billing": ("Начисления по домам и услугам", """
        SELECT b.address, s.name AS service, sum(c.amount) AS charged, sum(c.paid) AS paid
        FROM charges c JOIN accounts a ON a.id=c.account_id
        JOIN apartments p ON p.id=a.apartment_id JOIN buildings b ON b.id=p.building_id
        JOIN services s ON s.id=c.service_id WHERE c.period BETWEEN :start AND :end
        GROUP BY b.address,s.name ORDER BY b.address,s.name
    """),
    "payments": ("Платежи по домам", """
        SELECT b.address, count(*) AS payments, sum(t.amount) AS total
        FROM payments t JOIN accounts a ON a.id=t.account_id
        JOIN apartments p ON p.id=a.apartment_id JOIN buildings b ON b.id=p.building_id
        WHERE t.payment_date BETWEEN :start AND :end GROUP BY b.address ORDER BY b.address
    """),
    "readings": ("Приём показаний по домам и услугам", """
        SELECT b.address, s.name AS service, count(*) AS readings,
               count(DISTINCT m.id) AS meters
        FROM meter_readings r JOIN meters m ON m.id=r.meter_id
        JOIN apartments p ON p.id=m.apartment_id JOIN buildings b ON b.id=p.building_id
        JOIN services s ON s.id=m.service_id WHERE r.reading_date BETWEEN :start AND :end
        GROUP BY b.address,s.name ORDER BY b.address,s.name
    """),
    "requests": ("Заявки по категориям и статусам", """
        SELECT b.address, r.category, r.status, count(*) AS requests,
               round(avg(extract(epoch FROM r.closed_at-r.created_at)/3600)::numeric,2)
                   AS average_hours
        FROM resident_requests r JOIN apartments p ON p.id=r.apartment_id
        JOIN buildings b ON b.id=p.building_id
        WHERE r.created_at >= :start AND r.created_at < CAST(:end AS date)+1
        GROUP BY b.address,r.category,r.status ORDER BY b.address,r.category,r.status
    """),
}

LABELS = dict(account_number="Лицевой счёт", address="Адрес", apartment="Помещение",
    debt="Долг, руб.", service="Услуга", charged="Начислено, руб.", paid="Оплачено, руб.",
    payments="Платежей", total="Сумма, руб.", readings="Показаний", meters="Приборов",
    category="Категория", status="Статус", requests="Заявок", average_hours="Среднее время, ч")


def report_routes(templates, require_user):
    router = APIRouter()

    @router.get("/reports")
    def report(request: Request, kind: str = "debts", start: date = date(2026, 1, 1),
               end: date = date(2026, 12, 31), export: str = "",
               user=Depends(require_user), db: Session = Depends(get_db)):
        if kind not in REPORTS or start > end or export not in {"", "csv", "json"}:
            raise HTTPException(422, "Проверьте вид отчёта, период и формат выгрузки")
        title, query = REPORTS[kind]
        result = db.execute(text(query), {"start": start, "end": end})
        columns = list(result.keys())
        rows = [dict(row) for row in result.mappings()]
        metadata = {"Отчёт": title, "Начало периода": str(start), "Конец периода": str(end),
                    "Сформирован (UTC)": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                    "Пользователь": user.login}
        if export:
            headers = {"Content-Disposition": f'attachment; filename="{kind}.{export}"'}
            if export == "json":
                import json
                return Response(json.dumps({"metadata": metadata, "rows": rows},
                                           ensure_ascii=False, default=str),
                                media_type="application/json", headers=headers)
            output = io.StringIO()
            writer = csv.writer(output)
            writer.writerows(metadata.items())
            writer.writerow([])
            writer.writerow([LABELS[col] for col in columns])
            def csv_cell(value):
                if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
                    return "'" + value
                return value
            writer.writerows([csv_cell(row[col]) for col in columns] for row in rows)
            return Response(output.getvalue().encode("utf-8-sig"), media_type="text/csv", headers=headers)
        return templates.TemplateResponse(request, "reports.html", {
            "reports": REPORTS, "kind": kind, "start": start, "end": end,
            "title": title, "columns": columns, "labels": LABELS, "rows": rows,
        })

    return router
