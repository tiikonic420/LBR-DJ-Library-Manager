"""Audit provenance and known vulnerabilities of the exact candidate dependency inventory.

No packages are executed by this script. An unavailable service is a failed check,
not evidence of safety. PyPI metadata agreement does not prove upstream safety.
"""
import hashlib
import json
import re
import sys
import urllib.parse
import urllib.request
from pathlib import Path

root = Path(sys.argv[1])
out = Path(sys.argv[2])
out.mkdir(parents=True, exist_ok=True)
report = {"pypi": [], "vendor": [], "vulnerabilities": [], "status": "incomplete"}


def load(name):
    return json.loads((root / name).read_text(encoding="utf-8-sig"))


def request(url, data=None):
    req = urllib.request.Request(url, data=data,
        headers={"User-Agent": "LBR-build-security-audit/1.0", "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=40) as response:
        return json.load(response)


def norm(name):
    return re.sub(r"[-_.]+", "-", name).lower()


def package(row):
    return norm(row["metadata"]["name"]), row["metadata"]["version"]


try:
    expected = {}
    for line in Path("Build/requirements-windows.txt").read_text().splitlines():
        if line.strip() and not line.startswith("#"):
            name, version = line.strip().split("==")
            expected[norm(name)] = version
    pypi = load("pypi-install-report.json")["install"]
    vendor = load("vendor-install-report.json")["install"]
    installed = load("installed-packages.json")["installed"]
    actual = dict(package(row) for row in installed)
    if {k: actual.get(k) for k in expected} != expected:
        raise RuntimeError("Pinned package version mismatch")
    if len(pypi) != len(expected) or dict(package(row) for row in pypi) != expected:
        raise RuntimeError("Unexpected or missing package in fresh PyPI install report")
    for row in pypi:
        name, version = package(row)
        download = row["download_info"]
        url = urllib.parse.urlsplit(download["url"])
        h = download["archive_info"]["hashes"]["sha256"]
        if url.scheme != "https" or url.hostname != "files.pythonhosted.org":
            raise RuntimeError("Unexpected package download origin: " + name)
        meta = request("https://pypi.org/pypi/" + urllib.parse.quote(name) + "/" +
                       urllib.parse.quote(version) + "/json")
        if not any(f["digests"]["sha256"] == h and f["url"] == download["url"]
                   and not f.get("yanked", False) for f in meta["urls"]):
            raise RuntimeError("Package hash not confirmed by PyPI metadata: " + name)
        report["pypi"].append({"name": name, "version": version, "sha256": h, "url": download["url"]})
    if len(vendor) != 1 or package(vendor[0]) != ("rekordbox-playlist-sync", "0.2.0"):
        raise RuntimeError("Unexpected vendored engine")
    h = hashlib.sha256(Path("Licences/rbsync-source.zip").read_bytes()).hexdigest()
    if vendor[0]["download_info"]["archive_info"]["hashes"]["sha256"] != h:
        raise RuntimeError("Vendored source hash mismatch")
    report["vendor"].append({"name": "rekordbox-playlist-sync", "version": "0.2.0", "sha256": h})
    extras = set(actual) - set(expected) - {"rekordbox-playlist-sync", "pip", "setuptools", "wheel"}
    if extras:
        raise RuntimeError("Unreviewed installed packages: " + repr(sorted(extras)))
    # Include build tooling if it is copied into the runtime.
    queries = [{"package": {"ecosystem": "PyPI", "name": name}, "version": version}
               for name, version in sorted(actual.items())]
    response = request("https://api.osv.dev/v1/querybatch", json.dumps({"queries": queries}).encode())
    results = response["results"]
    if len(results) != len(queries):
        raise RuntimeError("Incomplete OSV response")
    for q, result in zip(queries, results):
        if result.get("next_page_token"):
            raise RuntimeError("Paginated OSV response requires further review")
        for vuln in result.get("vulns", []):
            report["vulnerabilities"].append({"package": q["package"]["name"],
                "version": q["version"], "id": vuln["id"]})
    report["installed"] = actual
    if report["vulnerabilities"]:
        raise RuntimeError("Known vulnerabilities require review before distributing")
    report["status"] = "passed"
except Exception as exc:
    report["error"] = str(exc)
    raise
finally:
    (out / "dependency-security.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
