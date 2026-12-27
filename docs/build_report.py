"""Assemble the report source using the deployed PostgreSQL data dictionary."""
import html
import json
from pathlib import Path
import subprocess
import sys

root = Path(__file__).resolve().parent


def catalog(query):
    output = subprocess.check_output(
        ["docker", "compose", "exec", "-T", "db", "psql", "-XAt", "-v",
         "ON_ERROR_STOP=1", "-U", "uk_user", "-d", "uk_manager", "-c", query],
        cwd=root.parent, text=True,
    )
    return json.loads(output)


def table(headers, rows):
    head = "".join(f"<th>{html.escape(str(value))}</th>" for value in headers)
    body = "".join("<tr>" + "".join(f"<td>{html.escape(str(value))}</td>" for value in row)
                   + "</tr>" for row in rows)
    return f'<table class="table"><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>'


groups = [
    ("Жилищный фонд", "Адрес определяет дом, номер подъезда уникален в пределах дома. Номер помещения также уникален в пределах дома. Составной внешний ключ исключает запись подъезда из другого дома.",
     ["buildings", "entrances", "apartments"]),
    ("Собственники и лицевые счета", "Доли связывают помещения с собственниками. Пара ключей исключает повтор одного собственника в том же помещении. Уникальность ссылки на помещение в лицевом счёте реализует связь один к одному со стороны счёта.",
     ["owners", "ownership_shares", "accounts"]),
    ("Услуги и приборы учёта", "Тариф относится к услуге и начинает действовать с заданной даты. Серийный номер идентифицирует прибор. Для одного прибора допускается одно показание на дату.",
     ["services", "tariffs", "meters", "meter_readings"]),
    ("Финансовые операции", "Начисление уникально по счёту, услуге и периоду. Реестр должников использует остаток начислений. Платёж хранит факт поступления и используется отдельным отчётом по домам.",
     ["charges", "payments"]),
    ("Обращения жителей", "Заявка относится к помещению. Исполнитель и подрядчик могут оставаться незаполненными. При удалении исполнителя заявка сохраняется, а ссылка становится пустой.",
     ["resident_requests", "employees", "contractors"]),
    ("Доступ и ограничения", "Учётная запись приложения содержит логин, роль, признак блокировки и пароль в виде хеша. Сами значения хешей в документацию не выгружаются. Веб-приложение использует отдельную роль PostgreSQL с ограниченными привилегиями.",
     ["users"]),
]
fields = catalog("""SELECT json_agg(json_build_array(table_name,column_name,data_type,
    is_nullable, coalesce(character_maximum_length::text,numeric_precision::text,'—'))
    ORDER BY table_name,ordinal_position) FROM information_schema.columns WHERE table_schema='public'""")
constraints = catalog("""SELECT json_agg(json_build_array(conrelid::regclass::text,
    conname,pg_get_constraintdef(oid)) ORDER BY conrelid::regclass::text,conname)
    FROM pg_constraint WHERE connamespace='public'::regnamespace""")
indexes = catalog("""SELECT json_agg(json_build_array(tablename,indexname,indexdef)
    ORDER BY tablename,indexname) FROM pg_indexes WHERE schemaname='public'""")

parts = ["<h2>2.6 Физический словарь данных</h2>",
         "<p>Состав полей, ключей и индексов приведён по каталогу развёрнутого экземпляра PostgreSQL. В колонке размера для строк указана максимальная длина, а для числовых типов — точность из системного каталога.</p>"]
for number, (title, text, names) in enumerate(groups, 1):
    parts.append(f"<h3>2.6.{number} {title}</h3><p>{text}</p>")
    for name in names:
        parts.append(f"<p><b>Таблица {name}</b></p>")
        rows = [(col, kind, "Да" if nullable == "YES" else "Нет", size)
                for tbl, col, kind, nullable, size in fields if tbl == name]
        parts.append(table(("Поле", "Тип", "NULL", "Размер"), rows))
        parts.append(table(("Ограничение", "Определение"),
                           [(key, definition) for tbl, key, definition in constraints if tbl == name]))

parts.append("<h3>2.6.7 Индексы по предметным запросам</h3>")
parts.append("<p>Индексы первичных ключей и уникальных ограничений создаются PostgreSQL. Ниже приведены дополнительные индексы, используемые при фильтрации, соединении и полнотекстовом поиске.</p>")
parts.append(table(("Таблица", "Индекс", "Определение"),
                   [row for row in indexes if "CREATE UNIQUE INDEX" not in row[2]]))

source = (root / "coursework.html").read_text()
source = source.replace("<h1>3 ПРОЕКТИРОВАНИЕ", "".join(parts) + "<h1>3 ПРОЕКТИРОВАНИЕ", 1)
for name in ("er.png", "screen-login.png", "screen-admin.png", "screen-reports.png", "screen-backups.png"):
    source = source.replace(f'src="{name}"', f'src="{(root / name).as_uri()}"')
Path(sys.argv[1]).write_text(source)
