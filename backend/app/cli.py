"""명령줄 도구: python -m app.cli import|report|backup|serve

  reset-password    로그인 암호를 지운다(다음 접속 때 새로 정함)
  import <엑셀...>   대상자→자원→배부 순으로 가져오고 이관 리포트를 출력
  report            현재 DB 의 이관 리포트
  backup            즉시 백업
  serve [--lan] [--open]  웹 서비스 실행 (기본 127.0.0.1:8000, --lan 이면 0.0.0.0, --open 이면 준비된 뒤 브라우저 열기)
"""
from __future__ import annotations

import argparse
import json
import socket
import sys
import threading
import time
import urllib.request
import webbrowser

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


def port_in_use(port: int, host: str = "127.0.0.1") -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.5)
        return s.connect_ex((host, port)) == 0


def is_happiness_service(port: int, host: str = "127.0.0.1", timeout: float = 2.0) -> bool:
    """해당 포트의 서버가 이 서비스인지(/api/health 응답으로) 확인."""
    try:
        with urllib.request.urlopen(f"http://{host}:{port}/api/health", timeout=timeout) as r:
            data = json.loads(r.read().decode("utf-8"))
        return bool(data.get("ok")) and "version" in data
    except Exception:  # noqa: BLE001
        return False


def open_browser_when_ready(port: int, timeout: float = 90.0, opener=webbrowser.open) -> threading.Thread:
    """서버가 실제로 응답할 때까지 기다린 뒤 브라우저를 연다.
    (서버 기동에 수 초가 걸리는데 그 전에 브라우저를 열면 '연결할 수 없음'/빈 화면이 된다)"""
    def run() -> None:
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if is_happiness_service(port, timeout=1.0):
                opener(f"http://127.0.0.1:{port}")
                return
            time.sleep(0.4)
    th = threading.Thread(target=run, name="open-browser", daemon=True)
    th.start()
    return th


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="app.cli")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p_imp = sub.add_parser("import"); p_imp.add_argument("files", nargs="+"); p_imp.add_argument("--json", action="store_true")
    sub.add_parser("report"); sub.add_parser("backup"); sub.add_parser("reset-password")
    p_srv = sub.add_parser("serve"); p_srv.add_argument("--lan", action="store_true"); p_srv.add_argument("--port", type=int, default=8000); p_srv.add_argument("--open", action="store_true")
    a = ap.parse_args(argv)

    if a.cmd == "serve":
        import uvicorn
        host = "0.0.0.0" if a.lan else "127.0.0.1"
        url = f"http://127.0.0.1:{a.port}"
        if port_in_use(a.port):
            if is_happiness_service(a.port):
                print(f"이미 실행 중입니다: {url}")
                print("※ 코드를 업데이트했다면 기존 서버 창을 닫고 다시 실행해야 새 버전이 적용됩니다.")
                if a.open:
                    webbrowser.open(url)
                return 0
            print(f"[오류] 포트 {a.port} 를 다른 프로그램이 사용 중입니다. 그 프로그램을 종료하거나 --port 로 다른 번호를 지정하세요.")
            return 2
        if not (config.FRONTEND_DIST / "index.html").exists():
            print(f"[경고] 화면 파일이 없습니다: {config.FRONTEND_DIST}  (setup.bat 을 실행하세요)")
        if a.lan:
            print("[주의] LAN 공유 모드: 같은 네트워크에서 암호를 아는 사람은 접속할 수 있고, 통신은 암호화되지 않습니다(HTTP). 신뢰할 수 있는 망에서만 사용하세요.")
        print(f"서버를 시작합니다… 준비되면 {url} 이 열립니다 (보통 3~10초).")
        if a.open:
            open_browser_when_ready(a.port)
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
        if a.cmd == "reset-password":
            from .services import auth
            auth.reset(s)
            print("암호를 지웠습니다. 이 PC에서 화면을 열면 새 암호를 정하게 됩니다.")
            return 0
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
