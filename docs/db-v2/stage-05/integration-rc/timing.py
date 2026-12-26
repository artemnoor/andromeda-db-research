"""Read the running isolated API. Hash every response, check version and provenance."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path
import time

import httpx

from andromeda_db2.sandbox import need
from andromeda_db2.sandbox.runtime import origin


def stats(times):
    ordered = sorted(times)
    return dict(n=len(times), first_ms=round(times[0],3), **{
        f"p{q}_ms":round(ordered[math.ceil(q*len(times)/100)-1],3)
        for q, minimum in ((50,2),(95,20),(99,100)) if len(times)>=minimum
    })


def measure(port, count):
    need(1024<=port<=65535 and count>=1, "Invalid sampling parameters")
    catalog = "/api/v2/programs"
    current = catalog+"/nn-rpis-2025"
    earlier = catalog+"/nn-rpis-2024"
    report = {"samples_per_operation":count, "operations":{}, "errors":0}
    samples = {}
    hashes = {}
    pinned = {}
    seen = set()
    with httpx.Client(base_url=origin(port), trust_env=False, timeout=30) as client:
        for index in range(count):
            def task(key, *requests):
                bodies = []
                started = time.perf_counter()
                for path, body in requests:
                    response = client.get(path) if body is None else client.post(path,json=body)
                    response.raise_for_status()
                    bodies.append(response.content)
                    mode = path.split("/")[2]
                    h = response.headers
                    req = h["x-request-id"]
                    need(req not in seen and h["x-db-mode"]=="db2" and h["x-source-id"] and
                         "no-store" in h["cache-control"],"Missing response trace")
                    seen.add(req)
                    release = h["x-release-id"]
                    need(pinned.setdefault(mode,release)==release, "Mixed response releases")
                samples.setdefault(key,[]).append((time.perf_counter()-started)*1000)
                fingerprint = hashlib.sha256(b"\n".join(bodies)).hexdigest()
                need(hashes.setdefault(key,fingerprint)==fingerprint,"Different content for a pinned version")
                return [json.loads(body) for body in bodies]

            card, = task("card",(current,None))
            need(card["cohort"]==2025 and card["release_id"]==pinned["v2"], "Expected NN 2025")
            result, = task("search",(catalog+"?q=09.03.04&organization=nn&year=2025",None))
            need(card["id"] in [v["id"] for v in result["items"]], "Missing search result")
            pair = task("compare",(earlier,None),(current,None))
            need([c["cohort"] for c in pair]==[2024,2025],"Mixed cohorts")
            choices={g["key"]:[g["options"][0]] for g in card["plan"]["choice_groups"]}
            route, = task("route",(current+"/evaluate",dict(choices=choices,release_id=pinned["v2"])))
            need(any(g["state"]=="reasoned" for it in route["career"] for g in it["grounds"]),
                 "Expected a supported elective")
            release,=task("v1_release",("/api/v1/release",None))
            need(bool(release), "Missing v1 publication")
            programs,=task("v1_search",("/api/v1/programs?limit=20",None))
            need(len(programs["items"])==20, "Wrong v1 public page")
    for key, times in samples.items():
        report["operations"][key]={**stats(times),"sha256":hashes[key]}
    report.update(releases=pinned, unique_requests=len(seen))
    return report


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api-port",type=int,default=8181)
    parser.add_argument("--count",type=int,default=100)
    parser.add_argument("--out",type=Path,required=True)
    opt=parser.parse_args()
    result=measure(opt.api_port,opt.count)
    opt.out.write_text(json.dumps(result,indent=2)+"\n", encoding="utf-8",newline="\n")
    for key, data in result["operations"].items():
        print(key, {k:v for k,v in data.items() if k.endswith("_ms")})
