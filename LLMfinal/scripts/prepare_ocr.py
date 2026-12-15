"""Explicitly prepare both required free Korean CPU OCR models.

This installation command never runs automatically at app startup.
No Gemini or HACCP key is needed and no paid API is called.
"""
from pathlib import Path
import importlib.util
import json
import os
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))


def main():
    os.environ.pop('EYES_OFFLINE_DEMO',None)
    os.environ.pop('HF_HUB_OFFLINE',None)
    os.environ.pop('TRANSFORMERS_OFFLINE',None)
    from eyes.config import LOCAL
    from eyes.runtime import missing_ocr_assets
    if any(importlib.util.find_spec(name) is None for name in ['paddleocr','paddle']):
        print('Install optional CPU OCR first: python -m pip install -r requirements-ocr.txt')
        return 1
    if missing_ocr_assets(LOCAL):
        from eyes.ocr import _load_engine
        _load_engine()
    missing=missing_ocr_assets(LOCAL)
    print(json.dumps({'ocr_ready':not missing,'required_models':['PP-OCRv5_mobile_det','korean_PP-OCRv5_mobile_rec'],'missing_models':missing,'model_preparation_requested':True,'gemini_calls':0},ensure_ascii=False))
    return 0 if not missing else 1


if __name__=='__main__':raise SystemExit(main())
