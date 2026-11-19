"""명령줄 도구: python -m app.cli import|report|backup|serve

  import <엑셀...>   대상자→자원→배부 순으로 가져오고 이관 리포트를 출력
  report            현재 DB 의 이관 리포트
  backup            즉시 백업
  serve [--lan]     웹 서비스 실행 (기본 127.0.0.1:8000, --lan 이면 0.0.0.0)
"""
from __future__ import annotations

import argparse
import json
import sys

from . import config


def _print_report(rep: dict) -> None:
    t = rep["totals"]
    print(f"사람 {t['persons']} · 요청 {t['requests']} · 자원 {t['resources']} · 기탁자 {t['donors']} · 배부 {t['allocations']}")
    print("요청 상태:", rep["request_status"])
    link = rep["allocation_link"]
    rate = "-" if link["resource_link_rate"] is None else f"{link['resource_link_rate']:.0%}"
    print(f"배부→자원 연결률 {rate} ({link['resource_linked']}/{link['imported']}), 요청 연결 {link['request_linked']}건")
    print(f"동명이인 후보 {len(rep['same_name_candidates'])}쌍 (병합하지 않음), 이력 전용 사람 {rep['history_only_persons']}명")
    print(f"재고 초과 배부 {len(rep['over_allocated_resources'])}건, 분류/내용 불일치 의심 {len(rep['category_description_mismatch'])}건")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="app.cli")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p_imp = sub.add_parser("import"); p_imp.add_argument("files", nargs="+"); p_imp.add_argument("--json", action="store_true")
    sub.add_parser("report"); sub.add_parser("backup")
    p_srv = sub.add_parser("serve"); p_srv.add_argument("--lan", action="store_true"); p_srv.add_argument("--port", type=int, default=8000)
    a = ap.parse_args(argv)

    if a.cmd == "serve":
        import uvicorn
        host = "0.0.0.0" if a.lan else "127.0.0.1"
        if a.lan:
            print("⚠ LAN 공유 모드: 같은 네트워크의 누구나 접속할 수 있고 로그인이 없습니다. 신뢰할 수 있는 망에서만 사용하세요.")
        uvicorn.run("app.main:app", host=host, port=a.port, log_level="info")
        return 0

    from .db import session as dbs
    from .io import excel_import
    from .services import backup
    dbs.init_db(dbs.engine)
    if a.cmd == "backup":
        p = backup.make_backup(reason="cli")
        print(p or "백업할 DB 파일이 없습니다")
        return 0
    with dbs.SessionLocal() as s:
        if a.cmd == "report":
            _print_report(excel_import.build_report(s))
            return 0
        backup.make_backup(reason="before-import")
        kinds = {}
        for f in a.files:
            headers, _ = excel_import.read_sheet(f)
            kind = excel_import.detect_kind(headers)
            if kind is None:
                print(f"건너뜀(종류 판별 불가): {f}", file=sys.stderr)
                continue
            kinds[kind] = f
        out = excel_import.import_all(s, kinds)
        s.commit()
        for k, r in out["results"].items():
            print(f"[{k}] " + ", ".join(f"{x}={y}" for x, y in r.items() if x != "kind"))
        if a.json:
            print(json.dumps(out["report"], ensure_ascii=False, indent=1))
        else:
            _print_report(out["report"])
        print(f"DB: {config.DB_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
