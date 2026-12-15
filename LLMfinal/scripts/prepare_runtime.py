"""Prepare only the project-local cache path; never calls a model or API."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from eyes.runtime import cache_runtime_root

if __name__=='__main__':
    print('OCR cache path ready:',cache_runtime_root())
