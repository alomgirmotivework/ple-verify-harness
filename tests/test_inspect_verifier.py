import sys, zipfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from engtools.inspect import inspect_file
from engtools.verifier import VerifyLoop, parse_verdict

def test_pdf(tmp_path):
    p = tmp_path / "a.pdf"
    p.write_bytes(b"%PDF-1.7\n1 0 obj<</Type /Page>>endobj\n(BT (x) Tj ET)\n")
    r = inspect_file(p); assert r["ok"] and r["pages"] == 1 and r["has_text_layer_hint"]

def test_dxf(tmp_path):
    p = tmp_path / "a.dxf"
    p.write_text("0\nSECTION\n2\nENTITIES\n0\nLINE\n8\nWALLS\n0\nCIRCLE\n8\nWALLS\n0\nENDSEC\n0\nEOF\n")
    r = inspect_file(p); assert r["ok"] and r["entity_total"] == 2 and r["layers"] == ["WALLS"]

def test_ifc(tmp_path):
    p = tmp_path / "a.ifc"
    p.write_text("FILE_SCHEMA(('IFC4'));\n#1=IFCWALL('x');\n#2=IFCDOOR('y');\n#3=IFCWALL('z');\n")
    r = inspect_file(p); assert r["ok"] and r["schema"] == "IFC4" and r["top_types"]["IFCWALL"] == 2

def test_xlsx(tmp_path):
    p = tmp_path / "a.xlsx"
    with zipfile.ZipFile(p, "w") as z:
        z.writestr("xl/workbook.xml", '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheets><sheet name="Calc"/></sheets></workbook>')
        z.writestr("xl/worksheets/sheet1.xml", "<worksheet><sheetData><row><c><f>A1+B1</f><v>3</v></c></row></sheetData></worksheet>")
    r = inspect_file(p); assert r["ok"] and r["sheets"] == ["Calc"] and r["formula_cells"] == 1

def test_csv_and_unknown(tmp_path):
    p = tmp_path / "a.csv"; p.write_text("name,load\nbeam,12.5\ncol,3\n")
    r = inspect_file(p); assert r["ok"] and r["rows"] == 2 and r["numeric_columns"] == 1
    q = tmp_path / "a.bin"; q.write_bytes(b"\x00\x01")
    assert inspect_file(q)["ok"] and not inspect_file(tmp_path / "nope.pdf")["ok"]

def test_verdict_and_loop():
    assert parse_verdict("VERDICT: PASS").passed
    v = parse_verdict("VERDICT: FAIL\n- FAIL: span 6.2 > 6.0 limit")
    assert not v.passed and "span" in v.failures[0]
    assert not parse_verdict("looks fine").passed  # unparseable = FAIL
    loop = VerifyLoop(token_cap=100)
    assert loop.record(v, 10) == "fix"
    assert loop.record(v, 10) == "fix"
    assert loop.record(v, 10) == "stop_rounds"
    loop2 = VerifyLoop(token_cap=15)
    assert loop2.record(v, 20) == "stop_budget"
    assert "span" in loop.fix_instruction()
