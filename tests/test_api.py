import json

from conftest import SAMPLE


def setup_client(api):
    cid = api.post("/api/clients", json={"name": "Pat & Lee Morgan"}).json()["id"]
    api.put(f"/api/clients/{cid}/criteria", json=json.loads((SAMPLE / "morgan_criteria.json").read_text()))
    with open(SAMPLE / "collection_listings.csv", "rb") as f:
        r = api.post(f"/api/clients/{cid}/listings/upload", files={"file": ("c.csv", f, "text/csv")}).json()
    assert r["mapping"]["List Price"] == "price" and r["mapping"]["Public Remarks"] == "remarks"
    assert api.post(f"/api/clients/{cid}/analyze?evaluator=rules").json()["analyzed"] == 11
    return cid


def test_end_to_end(api):
    cid = setup_client(api)
    res = api.get(f"/api/clients/{cid}/results").json()["results"]
    assert res[0]["listing"]["mls_number"] == "A100" and res[0]["comment"]
    assert all(r["comment"] is None for r in res if r["score"]["category"] == "disqualified")
    csv_text = api.get(f"/api/clients/{cid}/comments.csv").text
    assert "A100" in csv_text and "E500" not in csv_text
    assert "rank,category" in api.get(f"/api/clients/{cid}/export.csv").text


def test_report_excludes_agent_remarks(api):
    cid = setup_client(api)
    html = api.get(f"/api/clients/{cid}/report").text
    assert "12 Heron Ct" in html and "Seller prefers 30-day close" not in html


def test_override_persists_through_reanalysis(api):
    cid = setup_client(api)
    lid = next(r["listing"]["id"] for r in api.get(f"/api/clients/{cid}/results").json()["results"]
               if r["listing"]["mls_number"] == "D400")
    api.put(f"/api/clients/{cid}/evaluations/{lid}/mainprimary", json={"status": "confirmed_match"})
    api.post(f"/api/clients/{cid}/analyze?evaluator=rules")
    row = next(r for r in api.get(f"/api/clients/{cid}/results").json()["results"] if r["listing"]["id"] == lid)
    assert row["evaluations"]["mainprimary"]["status"] == "confirmed_match"


def test_whatif_budget_unlocks_without_saving(api):
    cid = setup_client(api)
    crit = api.get(f"/api/clients/{cid}").json()["criteria"]
    for c in crit:
        if c["id"] == "budget":
            c["rules"] = [{"field": "price", "op": "lte", "value": 850000}]
    alt = api.post(f"/api/clients/{cid}/whatif", json={"criteria": crit}).json()["results"]
    e = next(r for r in alt if r["listing"]["mls_number"] == "E500")
    assert e["score"]["category"] == "qualified" and e["delta"]["category_before"] == "disqualified"
    base = api.get(f"/api/clients/{cid}/results").json()["results"]
    assert next(r for r in base if r["listing"]["mls_number"] == "E500")["score"]["category"] == "disqualified"


def test_delete_client_removes_data(api):
    cid = setup_client(api)
    api.delete(f"/api/clients/{cid}")
    assert api.get(f"/api/clients/{cid}").status_code == 404
