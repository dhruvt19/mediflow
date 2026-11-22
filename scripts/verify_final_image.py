"""Read-only smoke probes for the final pinned disposable application images."""

from __future__ import annotations

import json
import urllib.error
import urllib.request

from stage4_ops import ROOT, compose, probe


def main() -> None:
    probe()
    code = (
        "import os,importlib.metadata as m; "
        "from app.core.config import Settings,get_settings; s=get_settings(); "
        "Settings(_env_file=None,database_url=s.database_url+'?sslmode=verify-full'); "
        "assert os.geteuid()==10001; assert m.version('torch')=='2.15.0+cpu'; "
        "assert not any(d.metadata['Name'].lower().startswith(('nvidia','cuda','triton')) "
        "for d in m.distributions()); print('verified')"
    )
    result = compose("exec", "-T", "api", "python", "-c", code, capture=True)
    assert result.stdout.strip() == "verified"
    with urllib.request.urlopen("http://127.0.0.1:3006/login", timeout=10) as response:
        assert response.status == 200
    request = urllib.request.Request(
        "http://127.0.0.1:3006/api/auth/login",
        data=json.dumps(
            {"email": "stage4-smoke@example.com", "password": "SyntheticInvalidPasswordOnly"}
        ).encode(),
        headers={"Content-Type": "application/json"},
    )
    try:
        urllib.request.urlopen(request, timeout=10)
    except urllib.error.HTTPError as error:
        assert error.code == 401
        assert json.load(error)["error_code"] == "invalid_credentials"
    else:
        raise AssertionError("Invalid synthetic login was accepted")
    evidence = (
        "PASS: final API ready; TLS settings; UID 10001; CPU torch; frontend 200; proxy 401\n"
    )
    (ROOT / "audit/2026-11-18/stage4-current/final-smoke.txt").write_text(evidence)
    print(evidence.strip())


if __name__ == "__main__":
    main()
