"""Launch this extracted copy, regardless of the terminal working directory."""

import os
import sys
from pathlib import Path

if __name__ == "__main__":
    root = Path(__file__).resolve().parent
    os.chdir(root)
    sys.path.insert(0, str(root))
    from app.release import RELEASE
    import uvicorn

    print(f"La Bep {RELEASE} | Source: {root}", flush=True)
    print(
        "Open http://127.0.0.1:8000 - check the release badge in the page.", flush=True
    )
    uvicorn.run(
        "mainsever:app", host="127.0.0.1", port=8000, reload=False, app_dir=str(root)
    )
