#!/usr/bin/env python3
"""Deploy this folder straight to Vercel production (no Node, no GitHub link needed).

Run:  python3 -I deploy.py
The Vercel token is read from the macOS Keychain item "portfolio-vercel-token".
It is never printed, logged or committed.
"""
import hashlib, json, os, subprocess, sys, time, urllib.error, urllib.parse, urllib.request

PROJECT = "deploy-path"          # Vercel project that serves dennisjoseph.vercel.app
SKIP_DIRS = {".git"}
SKIP_FILES = {"deploy.py", ".DS_Store"}
API = "https://api.vercel.com"
ROOT = os.path.dirname(os.path.abspath(__file__))


def token():
    try:
        return subprocess.run(
            ["security", "find-generic-password", "-a", "vercel", "-s", "portfolio-vercel-token", "-w"],
            capture_output=True, text=True, check=True).stdout.strip()
    except subprocess.CalledProcessError:
        sys.exit("No Vercel token in the Keychain (item 'portfolio-vercel-token').")


TOKEN = token()


def call(method, path, body=None, headers=None, raw=None):
    data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
    h = {"Authorization": f"Bearer {TOKEN}"}
    if body is not None:
        h["Content-Type"] = "application/json"
    h.update(headers or {})
    req = urllib.request.Request(API + path, data=data, method=method, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            txt = r.read().decode()
            return json.loads(txt) if txt else {}
    except urllib.error.HTTPError as e:
        try:
            err = json.loads(e.read().decode()).get("error", {})
        except Exception:
            err = {}
        sys.exit(f"Vercel API {method} {path.split('?')[0]} failed: {e.code} {err.get('code', '')} {err.get('message', '')}")


def find_team():
    """Return the ?teamId=… query for the account that owns PROJECT ('' for a personal scope)."""
    scopes = [""] + ["teamId=" + urllib.parse.quote(t["id"]) for t in call("GET", "/v2/teams").get("teams", [])]
    for q in scopes:
        req = urllib.request.Request(f"{API}/v9/projects/{PROJECT}?{q}", headers={"Authorization": f"Bearer {TOKEN}"})
        try:
            urllib.request.urlopen(req, timeout=60)
            return q
        except urllib.error.HTTPError:
            continue
    sys.exit(f"Could not find the Vercel project '{PROJECT}' with this token.")


def files():
    out = []
    for d, dirs, names in os.walk(ROOT):
        dirs[:] = [x for x in dirs if x not in SKIP_DIRS]
        for n in names:
            if n in SKIP_FILES:
                continue
            p = os.path.join(d, n)
            b = open(p, "rb").read()
            out.append((os.path.relpath(p, ROOT).replace(os.sep, "/"), hashlib.sha1(b).hexdigest(), b))
    return sorted(out)


def main():
    q = find_team()
    fs = files()
    for rel, sha, b in fs:
        call("POST", f"/v2/files?{q}", raw=b,
             headers={"Content-Type": "application/octet-stream", "x-vercel-digest": sha,
                      "Content-Length": str(len(b))})
    dep = call("POST", f"/v13/deployments?{q}", {
        "name": PROJECT, "project": PROJECT, "target": "production",
        "files": [{"file": rel, "sha": sha, "size": len(b)} for rel, sha, b in fs],
        "projectSettings": {"framework": None, "buildCommand": None, "outputDirectory": None,
                            "installCommand": None, "devCommand": None},
    })
    did = dep["id"]
    print(f"Uploaded {len(fs)} files; deployment {did} started")
    for _ in range(60):
        st = call("GET", f"/v13/deployments/{did}?{q}").get("readyState")
        if st in ("READY", "ERROR", "CANCELED"):
            print("Deployment", st)
            sys.exit(0 if st == "READY" else 1)
        time.sleep(5)
    sys.exit("Timed out waiting for the deployment")


if __name__ == "__main__":
    main()
