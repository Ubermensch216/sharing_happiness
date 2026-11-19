@echo off
setlocal
cd /d "%~dp0\backend"
echo 테스트 데이터(대상자 120 / 자원 40 / 배부 80)를 현재 DB 에 가져옵니다.
echo 이미 데이터가 있어도 같은 행은 중복되지 않습니다. 가져오기 전 자동 백업됩니다.
.venv\Scripts\python.exe -m app.cli import ..\data\beneficiaries_test_data.xlsx ..\data\resources_test_data.xlsx ..\data\allocations_test_data.xlsx
pause
