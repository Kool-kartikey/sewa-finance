"""Shared Firebase Admin SDK initialization helper."""

from __future__ import annotations

import json
import os
from typing import Any


def ensure_firebase_app() -> Any:
    """Initialize the default Firebase Admin app once if not already initialized.

    Supports ``FIREBASE_SERVICE_ACCOUNT_JSON`` (raw JSON string, e.g. from
    Hugging Face Space Secrets) in addition to standard
    ``GOOGLE_APPLICATION_CREDENTIALS`` / Application Default Credentials.
    """
    import firebase_admin  # type: ignore[import-untyped]

    if firebase_admin._apps:
        return firebase_admin.get_app()

    sa_json = os.environ.get("FIREBASE_SERVICE_ACCOUNT_JSON", "").strip()
    if sa_json:
        try:
            info = json.loads(sa_json)
        except json.JSONDecodeError as exc:
            raise RuntimeError("Invalid FIREBASE_SERVICE_ACCOUNT_JSON: malformed JSON.") from exc
        if not isinstance(info, dict):
            raise RuntimeError("Invalid FIREBASE_SERVICE_ACCOUNT_JSON: expected a JSON object.")
        from firebase_admin import credentials  # type: ignore[import-untyped]

        cred = credentials.Certificate(info)
        return firebase_admin.initialize_app(cred)

    return firebase_admin.initialize_app()
