"""Trusted local demo helper; run from the project root, never expose as an API."""
import argparse
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.services.auth import issue_token

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Cấp token demo cho user CUSTOMER có sẵn trong DB")
    parser.add_argument("user_id", type=int)
    parser.add_argument("--ttl", type=int, default=3600)
    args = parser.parse_args()
    print(issue_token(args.user_id, args.ttl))
