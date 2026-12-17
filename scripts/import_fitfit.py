"""僅供容器停止時或獨立開發資料庫使用。"""
import argparse
import os
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
p = argparse.ArgumentParser(description=__doc__)
p.add_argument('--db', required=True, help='資料庫路徑（檔名必須 training.db）')
p.add_argument('csv')
args = p.parse_args()
path = Path(args.db).resolve()
if path.name != 'training.db':
    p.error('資料庫檔名必須是 training.db')
os.environ['DATA_DIR'] = str(path.parent)
from app.db import init_db, get_engine
from app.services.importer import import_csv
from sqlmodel import Session
init_db()
with Session(get_engine()) as session:
    print(import_csv(session, Path(args.csv).read_bytes()))
