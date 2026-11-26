"""CLI de scielo_pybot.
  python main.py init-db
  python main.py probe [--collection per] [--pid S...]      # PRIMERA PRUEBA con artículo real
  python main.py check-equation "<ecuación>" "<texto>"
  python main.py parse-xml archivo.xml
  python main.py search --config config.json [--equation ... --year-from ... ]
  python main.py export --fmt csv|xlsx|json
"""
from __future__ import annotations
import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from config.settings import Settings
from core.boolean_engine import compile_query, BooleanSyntaxError
from core.jats_parser import parse_jats
from core.validator import validate_xml
from database.repository import Repository


def cmd_init_db(a, s):
    Repository(s.db_path).close()
    print(f"Base de datos inicializada: {s.db_path}")


def cmd_check(a, s):
    try:
        print(compile_query(a.equation).matches(a.text))
    except BooleanSyntaxError as e:
        print(f"Error de sintaxis: {e}")
        return 2


def cmd_parse(a, s):
    content = Path(a.file).read_bytes()
    v = validate_xml(content, 200, "application/xml")
    print("Validación:", v)
    if v.ok:
        p = parse_jats(content)
        print(json.dumps({k: p[k] for k in ("title", "doi", "year", "journal_title", "has_body")}, ensure_ascii=False, indent=2))
        for sec in p["sections"]:
            print(f"- [{sec['category']}] {sec['title']!r}: {len(sec['text'])} caracteres")
        print("Referencias:", len(p["references"]))


def cmd_export(a, s):
    repo = Repository(s.db_path)
    print("Exportado:", repo.export(a.fmt, s.exports_dir))


def cmd_search(a, s):
    from core.pipeline import run_search
    if a.equation:
        s.equation = a.equation
    if a.year_from:
        s.year_from = a.year_from
    if a.year_to:
        s.year_to = a.year_to
    if a.collections:
        s.collections = a.collections.split(",")
    if a.max_results:
        s.max_results = a.max_results
    matches, diag, repo = run_search(s)
    print(f"{len(matches)} artículo(s) coinciden.")
    for r in matches:
        print(f"  [{r.collection}] {r.pid} ({r.year}) {r.title}")
    print(diag.format())
    for fmt in ("csv", "xlsx", "json"):
        print("Exportado:", repo.export(fmt, s.exports_dir))


def cmd_probe(a, s):
    """Primera prueba obligatoria. Cada paso se informa con lo REALMENTE recibido."""
    from core.client import HttpClient
    from core.articlemeta import ArticleMetaClient, parse_article_json
    from core.diagnostics import Diagnostics
    diag = Diagnostics()
    http = HttpClient(s, diag)
    am = ArticleMetaClient(http, s)
    out = Path(s.exports_dir) / "probe"
    out.mkdir(parents=True, exist_ok=True)
    steps, ok_all = [], True

    def step(name, ok, detail):
        nonlocal ok_all
        ok_all &= bool(ok)
        steps.append((name, bool(ok), detail))
        print(f"[{'OK ' if ok else 'FALLA'}] {name}: {detail}")

    r = am.collections()
    (out / "collections.raw").write_bytes(r.content or (r.error or "").encode())
    prev = r.content[:200].decode("utf-8", "replace").replace("\n", " ") if r.content else ""
    step("1. Colecciones (ArticleMeta)", r.ok,
         f"HTTP {r.status} {r.content_type} {r.error or ''} | {len(am._domains)} colecciones reconocidas | inicio={prev!r}".strip())
    pid, col = a.pid, a.collection
    if not pid:
        ids = am.identifiers_page(col, 0, 5)
        (out / "identifiers.raw").write_bytes(ids.content or (ids.error or "").encode())
        objs = []
        if ids.ok:
            try:
                from core.articlemeta import extract_objects
                objs = extract_objects(ids.json())
            except ValueError:
                pass
        iprev = ids.content[:200].decode("utf-8", "replace") if ids.content else ids.error
        step("2. Identificadores", bool(objs), f"HTTP {ids.status}; {len(objs)} objetos; inicio={iprev!r}")
        pid = (objs[0].get("code") or objs[0].get("pid")) if objs else None
    if not pid:
        step("3. Metadatos", False, "sin PID: no se puede continuar")
    else:
        rj = am.article_json(col, pid)
        (out / f"{pid}.json").write_bytes(rj.content or b"")
        rec = None
        if rj.ok:
            try:
                rec = parse_article_json(rj.json(), col, rj.url, am.domain(col))
            except ValueError:
                pass
        step("3. Metadatos JSON", rec is not None and rec.metadata_complete,
             f"PID={pid} DOI={getattr(rec,'doi',None)} título={getattr(rec,'title',None)!r} año={getattr(rec,'year',None)} "
             f"revista={getattr(rec,'journal_title',None)!r} (si faltan campos, revise exports/probe/{pid}.json)")
        for fmt in s.xml_formats:
            rx = am.article_xml(col, pid, fmt)
            (out / f"{pid}.{fmt}.xml").write_bytes(rx.content or b"")
            v = validate_xml(rx.content, rx.status, rx.content_type) if rx.error is None else None
            step(f"4. XML-JATS ({fmt})", bool(v and v.ok), f"HTTP {rx.status} {rx.content_type} {len(rx.content)} bytes; "
                 f"validación={v.reasons if v else rx.error}; raíz={getattr(v,'root_tag',None)}")
            if v and v.ok:
                p = parse_jats(rx.content)
                secs = [(x["category"], x["title"], len(x["text"])) for x in p["sections"]]
                step("5. Extracción", p["has_body"] or bool(p["abstracts"]),
                     f"título={p['title']!r} autores={len(p['authors'])} resúmenes={len(p['abstracts'])} "
                     f"secciones={secs} referencias={len(p['references'])}")
                break
    rep = out.parent / "informe_primer_articulo.md"
    lines = [f"# Informe de recuperación de un artículo real", f"Generado: {datetime.now(timezone.utc).isoformat()}Z",
             f"Colección: {col}  PID: {pid}", "", "| Paso | Resultado | Detalle |", "|---|---|---|"]
    lines += [f"| {n} | {'OK' if o else 'FALLA'} | {str(d).replace('|','/')} |" for n, o, d in steps]
    lines += ["", "Resultado global: " + ("APROBADO" if ok_all else "NO APROBADO"), "", diag.format()]
    rep.write_text("\n".join(lines), encoding="utf-8")
    print(f"\nInforme: {rep}\nResultado global: {'APROBADO' if ok_all else 'NO APROBADO'}")
    return 0 if ok_all else 1


def main(argv=None):
    ap = argparse.ArgumentParser(prog="scielo_pybot")
    ap.add_argument("--config", default="config.json")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("init-db")
    p = sub.add_parser("probe"); p.add_argument("--collection", default="per"); p.add_argument("--pid")
    p = sub.add_parser("check-equation"); p.add_argument("equation"); p.add_argument("text")
    p = sub.add_parser("parse-xml"); p.add_argument("file")
    p = sub.add_parser("export"); p.add_argument("--fmt", default="csv", choices=["csv", "xlsx", "json"])
    p = sub.add_parser("search"); p.add_argument("--equation"); p.add_argument("--year-from", type=int)
    p.add_argument("--year-to", type=int); p.add_argument("--collections"); p.add_argument("--max-results", type=int)
    a = ap.parse_args(argv)
    s = Settings.load(a.config)
    fn = {"init-db": cmd_init_db, "probe": cmd_probe, "check-equation": cmd_check, "parse-xml": cmd_parse,
          "export": cmd_export, "search": cmd_search}[a.cmd]
    return fn(a, s) or 0


if __name__ == "__main__":
    sys.exit(main())
