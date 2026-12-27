def test_project_metadata():
    from app.main import app
    assert app.title == "Управляющая компания"
    assert any(r.path == "/api/reports/debtors.csv" for r in app.routes)
