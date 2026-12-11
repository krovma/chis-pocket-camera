"""Extract the supplied EasyEDA Pro archive; no EDA/network dependencies.

Run from any directory with Python 3.10+:
    python resources/details/hardware/extract_board.py

Outputs are a PCB pad-net inventory, gbd.ve pin comparison and compact evidence.
This reads design net assignments, not geometric connectivity or ERC/DRC results.
"""
from __future__ import annotations

import csv
import hashlib
import json
import re
import zipfile
from collections import Counter
from pathlib import Path

OUT = Path(__file__).resolve().parent
ROOT = OUT.parents[2]
ARCHIVE = ROOT / "PCB/ProDoc_XTALv3_2026-12-08.epro2"


def parse_documents(text):
    docs = []
    for line in text.splitlines():
        if not line.strip():
            continue
        header, body = line.split("||", 1)
        header = json.loads(header)
        body = body.removesuffix("|")
        value = json.loads(body) if body else None
        if header["type"] == "DOCHEAD":
            doc = {"head": value, "records": {}, "empty_records": 0}
            docs.append(doc)
        else:
            key = (header["type"], header["id"])
            # Preserve the newest ticket if a future archive contains revisions.
            old = doc["records"].get(key)
            if old is None or header["ticket"] >= old[0]["ticket"]:
                doc["records"][key] = (header, value)
            doc["empty_records"] += value is None
    return docs


def rows(doc, kind):
    return [(h, b) for h, b in doc["records"].values()
            if h["type"] == kind and b is not None]


def attributes(doc):
    result = {}
    for _, body in rows(doc, "ATTR"):
        result.setdefault(body["parentId"], {})[body["key"]] = body["value"]
    return result


def components(doc):
    attrs = attributes(doc)
    return {h["id"]: {**b.get("attrs", {}), **attrs.get(h["id"], {})}
            for h, b in rows(doc, "COMPONENT")}


def expected_net(port):
    name = re.sub(r"\[(\d+)\]", r"\1", port.removeprefix("top_"))
    name = re.sub(r"(^|_)n([A-Z]+)", r"\1\2", name)
    # Net decorations '~' denote active-low labels in this project.
    return name


def write_csv(path, fieldnames, data):
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(data)


def extract():
    with zipfile.ZipFile(ARCHIVE) as archive:
        files = [p for p in archive.namelist() if p.endswith(".epru")]
        assert len(files) == 1, files
        docs = parse_documents(archive.read(files[0]).decode("utf-8-sig"))
    by_id = {d["head"]["uuid"]: d for d in docs}
    pcb, = [d for d in docs if d["head"]["docType"] == "PCB"]
    sch, = [d for d in docs if d["head"]["docType"] == "SCH_PAGE"]
    pcb_components = components(pcb)
    schematic = {a["Designator"]: a for a in components(sch).values()
                 if a.get("Designator")}
    devices = {d["head"]["uuid"]: rows(d, "META")[0][1]
               for d in docs if d["head"]["docType"] == "DEVICE"}
    comp_info = {}
    for cid, attrs in pcb_components.items():
        ref = attrs.get("Designator", cid)
        dev = devices.get(attrs.get("Device"), {})
        combined = {**dev.get("attributes", {}), **attrs,
                    **schematic.get(ref, {})}
        sid = combined.get("Symbol")
        pins = {}
        if sid in by_id:
            symbol_attrs = attributes(by_id[sid])
            for h, b in rows(by_id[sid], "PIN"):
                a = symbol_attrs.get(h["id"], {})
                pins[str(a.get("Pin Number", ""))] = a.get("Pin Name", "")
        comp_info[cid] = {
            "designator": ref,
            "part": combined.get("Manufacturer Part", dev.get("title", "")),
            "value": combined.get("Value", ""),
            "in_schematic": ref in schematic,
            "symbol_uuid": sid,
            "pins": pins,
        }

    pad_rows = []
    orphan_count = 0
    for h, b in rows(pcb, "PAD_NET"):
        _, cid, pin, pad_id = json.loads(h["id"])
        if cid not in comp_info:
            orphan_count += 1
            continue
        c = comp_info[cid]
        pad_rows.append({"designator": c["designator"], "part": c["part"],
                         "value": c["value"], "pin": str(pin),
                         "symbol_pin_name": c["pins"].get(str(pin), ""),
                         "net": b.get("padNet", "") or ""})
    pad_rows.sort(key=lambda r: (r["designator"], int(r["pin"]) if r["pin"].isdigit() else 1000, r["pin"]))
    write_csv(OUT / "pcb-pad-nets.csv", list(pad_rows[0]), pad_rows)
    u2 = {r["pin"]: r for r in pad_rows if r["designator"] == "U2"}
    checks = []
    for line in (ROOT / "gbd.ve").read_text(encoding="utf-8-sig").splitlines():
        match = re.match(r"\s*(top_\S+)\s+PIN_(\d+)\s*:(\w+)", line)
        if not match:
            continue
        port, pin, direction = match.groups()
        net = u2.get(pin, {}).get("net", "")
        expected = expected_net(port)
        checks.append({"rtl_port": port, "package_pin": pin,
                       "direction": direction, "pcb_net": net,
                       "expected_normalized_net": expected,
                       "match": net.replace("~", "") == expected})
    write_csv(OUT / "gbd-pin-check.csv", list(checks[0]), checks)
    layers = [{k: b[k] for k in ["layerId", "layerType", "layerName"]}
              for _, b in rows(pcb, "LAYER")
              if b.get("use") and b["layerType"] in ["TOP", "BOTTOM", "SIGNAL"]]
    report = {
        "source": str(ARCHIVE.relative_to(ROOT)).replace("\\", "/"),
        "sha256": hashlib.sha256(ARCHIVE.read_bytes()).hexdigest(),
        "method": "PCB PAD_NET + current COMPONENT/ATTR; schematic instance symbol overrides device defaults. Empty records excluded; orphan PAD_NET excluded. No geometric connectivity or ERC/DRC check.",
        "document_types": dict(Counter(d["head"]["docType"] for d in docs)),
        "pcb_components": len(pcb_components),
        "exported_pad_net_records": len(pad_rows),
        "excluded_orphan_pad_net_records": orphan_count,
        "empty_pcb_records": pcb["empty_records"],
        "top_port_checks": len(checks),
        "top_port_matches": sum(r["match"] for r in checks),
        "mismatches": [r for r in checks if not r["match"]],
        "pcb_only_components": [{k: v for k, v in c.items() if k != "pins"}
                                for c in comp_info.values() if not c["in_schematic"]],
        "copper_layers": layers,
        "pours": [{k: b[k] for k in ["name", "layerId", "netName"]}
                  for _, b in rows(pcb, "POUR")],
        "layer_physical_records": [b for _, b in rows(pcb, "LAYER_PHYS")],
    }
    (OUT / "board-evidence.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: report[k] for k in ["pcb_components", "exported_pad_net_records", "excluded_orphan_pad_net_records", "top_port_checks", "top_port_matches", "mismatches", "pcb_only_components"]}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    extract()
