"""Offline second pass for the frozen India BRSR baseline. No writes to inputs."""
from __future__ import annotations

import argparse
import csv
import hashlib
import html
import json
import re
import sqlite3
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory

import pyarrow as pa
import pyarrow.parquet as pq

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from detectors import (denom_scale, energy_arith, ghg_physics, scale_unit,
                       vintage_drift, waste_mass, water_mass)
from detectors.base import rel_diff
from xbrl_parser import parse_xbrl_file

RUN = "g2_full_001"
VERSION = "review_v2"
SINGLE = (energy_arith, water_mass, waste_mass, ghg_physics, scale_unit, denom_scale)
DRIFT = "SILENT_RESTATEMENT"
PPP = "PPP_FACTOR_OUT_OF_RANGE"
CROSS = "PPP_CROSS_TABLE_DISAGREEMENT"
DENOM = "UNIFORM_TURNOVER_DENOMINATOR_MISMATCH"
POWERS = [x for x in range(-9, 10) if x]
CURRENCY = [x for x in POWERS if abs(x) in (3, 5, 6, 7, 9)]
GROUP = {
    "UNIT_RECONCILED": "context",
    "DISCLOSED_RESTATEMENT": "context",
    "ROUNDING_EXPLAINED": "context",
    "LIKELY_SCALE_MISMATCH": "scale",
    "CONFIRMED_MISMATCH": "arithmetic",
    "POSSIBLE_BOUNDARY_CHANGE": "other",
    "PHYSICAL_OUTLIER": "other",
    "NEEDS_REVIEW": "other",
}
FIELDS = ("doc_key", "file_sha256", "detector_id", "detector_version", "rule_code",
          "context_id", "xml_line", "tag", "threshold", "severity", "reported_value",
          "expected_value", "rel_diff", "source_url", "evidence_snippet")
METRICS = dict(zip((t for t, _ in vintage_drift.TRACKED_METRICS),
                   [(1, r'energy'), (3, r'water'), (9, r'waste'),
                    (7, r'ghg|greenhouse|emissions?|scope\s*1'),
                    (7, r'ghg|greenhouse|emissions?|scope\s*2'), (0, r'turnover')]))
MARK = re.compile(r'\b(?:essential\s+indicator|(?:p\s*6\s*)?e|q(?:n|uestion)?\.?\s*(?:no\.?)?)\s*[-.:#]*\s*(\d{1,2})\b', re.I)
YEAR = re.compile(r'\b(?:(?:previous|prior|preceding|earlier)\s+(?:financial\s+|reporting\s+|fiscal\s+)?(?:year|period|fy)|(?:fy\s*)?(?:20)?24\s*[-–—/]\s*(?:20)?25)\b', re.I)
CHANGE = re.compile(r'\b(?:re[- ]?(?:stated|calculated|cast|computed|classified|grouped|aligned|vised)|adjusted|corrected|revised)\b', re.I)
NEG = re.compile(r'\b(?:no|not|never|without|unchanged|neither|hasn.t|haven.t|wasn.t|weren.t)\b', re.I)
BOUNDARY = re.compile(r'acquisition|acquired|merger|amalgamat|boundary change|change in (?:the )?reporting boundary', re.I)


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def scale(v, ppp=False):
    for power in CURRENCY if ppp else POWERS:
        adjusted = v / 10.0**power
        if (15 <= adjusted <= 30) if ppp else (0.95 <= adjusted <= 1.05):
            return power
    return 0


def cross(ratios):
    powers = {k: scale(v, True) for k, v in ratios.items()}
    adjusted = [v / 10.0**powers[k] for k, v in ratios.items()]
    return (any(powers.values()) and min(adjusted) >= 15 and max(adjusted) <= 30
            and rel_diff(max(adjusted), min(adjusted)) <= .10), powers


def precision(fact, expected):
    if fact.decimals and re.fullmatch(r'-?\d+', fact.decimals):
        if abs(fact.numeric_value - expected) <= .5 * 10.0**(-int(fact.decimals)):
            return "declared"
    if re.fullmatch(r'0\.\d+', fact.raw_text):
        places = len(fact.raw_text.split('.')[1])
        if abs(fact.numeric_value - expected) <= .5 * 10.0**(-places):
            return "display"
    return None


def find_note(text, tag):
    """Only a scoped, affirmative change tied to prior data can leave the queue."""
    num, topic = METRICS[tag]
    text = ' '.join(re.sub(r'<[^>]*>', ' ', html.unescape(text)).split())
    sections = MARK.split(text)
    hits = []
    for i in range(0, len(sections), 2):
        section = int(sections[i-1]) if i else None
        if section is not None and section != num:
            continue
        for sentence in re.split(r'(?<=[.!?;])\s+|[•\n]', sections[i]):
            for m in CHANGE.finditer(sentence):
                before, after = sentence[max(0,m.start()-130):m.start()], sentence[m.end():m.end()+100]
                local = before + m.group() + after
                if not YEAR.search(local):
                    continue
                if not re.search(r'\b(?:'+topic+r')\b', local, re.I):
                    if section != num or not re.search(r'\b(data|figures?|values?|numbers?|information|disclosures?)\b', local, re.I):
                        continue
                if re.search(r'\b(ppp|purchasing power|revenue|turnover|intensit\w*|physical output)\b', local, re.I):
                    continue
                if num == 3 and re.search('discharge|withdrawal', local, re.I) and not re.search('consumption', local, re.I):
                    continue
                if num == 7 and re.search(r'scope\s*[123]',local,re.I) and not re.search(r'scope\s*'+tag[10]+r'\b',local,re.I):
                    continue
                if NEG.search(before[-55:]) or NEG.search(after[:25]):
                    return "negative", local
                if not re.search(r'\b(?:has|have|had|was|were|is|are|been|we|company|data|figures?|values?|numbers?)\b', before, re.I):
                    continue
                hits.append(local)
    return ("affirmative", hits[0]) if hits else ("unknown", "")


def field(pf, tag):
    return next((f.raw_text.strip() for f in pf.facts if f.tag == tag and f.context_id == pf.cy_context_id), '')


# The MtCO2e treatment is specific to the project’s BRSR convention.
ENERGY_GJ = {"J":1e-9, "kJ":1e-6, "MJ":1e-3, "GJ":1., "TJ":1e3}
CO2_T = {"tCO2e":1., "MtCO2e":1., "ktCO2e":1e3}


def measure(f):
    return f.unit_measures[0].split(':')[-1] if len(f.unit_measures)==1 else ''


def emission_review(get):
    s1, s2, nr = [get(t) for t in ('TotalScope1Emissions','TotalScope2Emissions',
                                     'TotalEnergyConsumedFromNonRenewableSources')]
    a,b,c = map(measure, (s1,s2,nr))
    ev = dict(energy_unit=c, scope_units=[a,b], mt_convention='MtCO2e' in (a,b))
    if a not in CO2_T or b not in CO2_T or c not in ENERGY_GJ:
        return "NEEDS_REVIEW", "unit_check_ef", ev
    gj = nr.numeric_value*ENERGY_GJ[c]
    ef = (s1.numeric_value*CO2_T[a]+s2.numeric_value*CO2_T[b])/gj
    ev.update(nonrenewable_gj=gj, factor=ef)
    if gj <= 100:
        return "UNIT_RECONCILED", "energy_below_minimum", ev
    if .002 <= ef <= 2.5:
        return "UNIT_RECONCILED", "factor_in_range", ev
    return "PHYSICAL_OUTLIER", "emissions_energy", ev


def compare(pf, prior, r, evidence):
    tag = r["tag"]
    a, b = pf.main_num(tag, "PY"), prior.main_num(tag, "CY")
    ids = [field(p, 'CorporateIdentityNumber').upper() for p in (pf, prior)]
    boundaries = [field(p, 'ReportingBoundary').lower() for p in (pf, prior)]
    notes = [f for f in pf.facts if f.tag == 'NotesPrinciple6ExplanatoryTextBlock']
    decision, excerpt = find_note(' '.join(f.raw_text for f in notes), tag)
    evidence.update(note_lines=[f.xml_line for f in notes], note_match=decision, excerpt=excerpt,
                    change="from_zero" if not b.numeric_value else "to_zero" if not a.numeric_value else
                    "tenfold" if a.numeric_value/b.numeric_value >= 10 or 0 < a.numeric_value/b.numeric_value <= .1 else "other")
    if not ids[0] or ids[0] != ids[1]:
        return "NEEDS_REVIEW", "identity_check"
    if not a.period_start or not a.period_end or (a.period_start,a.period_end)!=(b.period_start,b.period_end):
        return "NEEDS_REVIEW", "period_check"
    x, y = measure(a), measure(b)
    evidence.update(current_unit=x, prior_unit=y)
    if not x or not y:
        return "NEEDS_REVIEW", "unit_check"
    if x != y:
        units = ENERGY_GJ if tag.startswith("TotalEnergy") else CO2_T if tag.startswith("TotalScope") else {}
        if x not in units or y not in units:
            return "NEEDS_REVIEW", "unit_check"
        gap = rel_diff(a.numeric_value*units[x], b.numeric_value*units[y])
        evidence.update(normalized_gap=gap, mt_convention="MtCO2e" in (x,y))
        if gap <= .05:
            return "UNIT_RECONCILED", "same_after_conversion"
    if decision == "negative":
        return "NEEDS_REVIEW", "note_denies_change"
    if boundaries[0] != boundaries[1] or not boundaries[0]:
        return "POSSIBLE_BOUNDARY_CHANGE", "boundary_check"
    if decision == "affirmative":
        return "DISCLOSED_RESTATEMENT", "adjustment_acknowledged"
    if any(BOUNDARY.search(f.raw_text) for f in notes):
        return "POSSIBLE_BOUNDARY_CHANGE", "boundary_hint_in_note"
    return "NEEDS_REVIEW", "change_without_scoped_note"


def classify(pf, prior, r):
    code = r['rule_code']
    period = 'CY' if r['context_id'] == pf.cy_context_id else 'PY'
    get = lambda tag: pf.main_num(tag, period)
    ev = {}
    if code == DRIFT:
        return (*compare(pf, prior, r, ev), ev)
    if code in (PPP, CROSS):
        ratios = {}
        for name, base, adjusted in ghg_physics.PPP_PAIRS:
            a, b = get(base), get(adjusted)
            if a and b and a.numeric_value > 0 and b.numeric_value > 0:
                ratios[name] = b.numeric_value / a.numeric_value
        if code == PPP:
            name = r['details']['table']
            ratio = ratios[name]
            power = scale(ratio, True)
            ev.update(table=name, ratio=ratio, power=power, adjusted=ratio / 10.0**power)
            if power:
                return "LIKELY_SCALE_MISMATCH", "ppp_scale_fit", ev
            return "NEEDS_REVIEW", "ppp_factor", ev
        fit, powers = cross(ratios)
        ev.update(ratios=ratios, powers=powers)
        if fit:
            return "LIKELY_SCALE_MISMATCH", "cross_table_scale_fit", ev
        return "NEEDS_REVIEW", "ppp_spread", ev
    if code == DENOM:
        ratios = {}
        for label, parts, intensity in denom_scale.INTENSITY_SPECS:
            if label in r['details']['tables']:
                numerator = sum(get(part[0]).numeric_value for part in parts)
                ratios[label] = get(intensity).numeric_value / (numerator/get('Turnover').numeric_value)
        med = statistics.median(ratios.values())
        require(round(med, 6) == r['reported_value'], "Median mismatch")
        ev.update(ratios=ratios, median=med, power=scale(med))
        if ev['power']:
            return "LIKELY_SCALE_MISMATCH", "uniform_scale_fit", ev
        return "NEEDS_REVIEW", "shared_denominator", ev
    if code.endswith('_INTENSITY_MISMATCH'):
        fact = get(r['tag'])
        ratio = fact.numeric_value / r['expected_value']
        fit = precision(fact, r['expected_value'])
        ev.update(ratio=ratio, power=scale(ratio), decimals=fact.decimals, precision=fit)
        if fit == "declared":
            return "ROUNDING_EXPLAINED", "declared_precision", ev
        if fit == "display":
            return "NEEDS_REVIEW", "possible_rounding", ev
        if ev['power']:
            return "LIKELY_SCALE_MISMATCH", "intensity_scale_fit", ev
        return "CONFIRMED_MISMATCH", "intensity_under_tagged_turnover", ev
    if code == 'WASTE_DISPOSED_SUM_MISMATCH':
        if all(get(tag) for tag in waste_mass.DISPOSED_SUB_TAGS):
            return "CONFIRMED_MISMATCH", "disposal_sum", ev
        return "NEEDS_REVIEW", "missing_components", ev
    if code == 'GHG_ENERGY_EF_IMPOSSIBLE':
        return emission_review(get)
    if code in ('WATER_CONSUMPTION_EXCEEDS_WITHDRAWAL', 'WATER_DISCHARGE_EXCEEDS_WITHDRAWAL', 'WASTE_MASS_BALANCE_VIOLATION'):
        return "PHYSICAL_OUTLIER", "water_balance" if code.startswith("WATER_") else "waste_balance", ev
    require(code == "PURE_UNIT_SCALE_CONTRADICTION", "Unexpected rule")
    return "NEEDS_REVIEW", "percentage_convention", ev


def signature(r):
    return tuple(r[k] for k in FIELDS) + (json.dumps(r["details"], sort_keys=True),)


def replay(root):
    db = root / "esg_screen.sqlite"
    require(not Path(str(db)+"-wal").exists(), "Use a closed, checkpointed baseline")
    con = sqlite3.connect(db.as_uri()+"?mode=ro&immutable=1", uri=True)
    con.row_factory = sqlite3.Row
    stored = defaultdict(list)
    for row in con.execute("SELECT * FROM findings WHERE run_id=? ORDER BY id", (RUN,)):
        record = dict(row)
        record["details"] = json.loads(record.pop("details_json"))
        stored[row["doc_key"]].append(record)
    files = list(con.execute("SELECT * FROM filings WHERE fiscal_year_end IN ('2025','2026') AND state IN ('CANDIDATE','NO_SIGNAL') ORDER BY doc_key"))
    con.close()
    cy = [f for f in files if f["fiscal_year_end"] == "2026"]
    py = {f["entity_id"]:f for f in files if f["fiscal_year_end"] == "2025"}
    require((len(files),len(cy),len(py)) == (2395,1245,1150), "Unexpected coverage")

    def read(f):
        path = root/'cache'/'nse_brsr_in'/(f['source_doc_id']+'.xml.gz')
        pf = parse_xbrl_file(path, doc_key=f['doc_key'], source_url=f['source_url'])
        require(pf.file_sha256 == f['file_sha256'], "Cache digest mismatch")
        return pf

    results, pairs = [], 0
    for i, f in enumerate(cy, 1):
        pf = read(f)
        old = py.get(f['entity_id'])
        prior = read(old) if old else None
        generated = [v for det in SINGLE for v in det.run(pf)]
        if prior:
            pairs += 1
            generated.extend(vintage_drift.run_pair(pf, prior))
        baseline = stored.pop(f['doc_key'], [])
        require(Counter(signature(v.to_dict()) for v in generated) == Counter(map(signature, baseline)),
                f"Replay difference at filing number {i}")
        for r in baseline:
            status, reason, ev = classify(pf, prior, r)
            results.append(dict(finding_id=r['id'], **{k:r[k] for k in FIELDS},
                                details_json=json.dumps(r['details'], sort_keys=True),
                                status=status, reason=reason, bucket=GROUP[status],
                                follow_up=GROUP[status]!='context',
                                evidence=json.dumps(ev, sort_keys=True, allow_nan=False)))
        if i%250 == 0:
            print(f"Replayed {i} current reports · {pairs} pairs", flush=True)
    require(not stored and pairs==1150 and len(results)==len({v['finding_id'] for v in results})==7334,
            "Incomplete replay")
    return sorted(results, key=lambda v:v['finding_id'])


def aggregate(rows):
    def counts(items):
        return dict(total=len(items), filings=len({x['doc_key'] for x in items}),
                    **{k:sum(x['bucket']==k for x in items) for k in sorted(set(GROUP.values()))})
    def by(field):
        return {key:counts([x for x in rows if x[field]==key]) for key in sorted({v[field] for v in rows})}

    def ev(r):
        return json.loads(r['evidence'])
    ratios = [ev(r)['ratio'] for r in rows if r['rule_code']==PPP and r['context_id']=='DCYMain'
              and ev(r)['table']=='energy' and ev(r)['ratio']>=1e4]
    scaled = {str(n):sum(15<=x/10**n<=30 for x in ratios) for n in [5,6,7]}
    drift = [r for r in rows if r['rule_code']==DRIFT]
    unresolved = [r for r in rows if r['follow_up']]
    ef = [r for r in rows if r['rule_code']=="GHG_ENERGY_EF_IMPOSSIBLE"]
    return dict(unit_summary=dict(
                    ef_non_gj=sum(ev(r)['energy_unit']!='GJ' for r in ef),
                    ef_reconciled_mt=sum(ev(r)['mt_convention'] and not r['follow_up'] for r in ef),
                    ef_reconciled_other=sum(not ev(r)['mt_convention'] and not r['follow_up'] for r in ef),
                    ef_open_filings=len({r['doc_key'] for r in ef if r['follow_up']}),
                    drift_units_differ=sum(ev(r).get('current_unit')!=ev(r).get('prior_unit') for r in drift),
                    drift_open_filings=len({r['doc_key'] for r in drift if r['follow_up']}),
                    drift_after_units=len({r['doc_key'] for r in drift if r['status']!='UNIT_RECONCILED'})),
                version=VERSION, baseline=RUN, screened=1245, pairs=1150,
                before=counts(rows), follow_up=counts(unresolved),
                without_scale=counts([r for r in unresolved if r['bucket']!='scale']),
                single_before=counts([r for r in rows if r['rule_code']!=DRIFT]),
                single_after=counts([r for r in unresolved if r['rule_code']!=DRIFT]),
                status=by('status'), reasons=by('reason'), rules=by('rule_code'),
                changes=dict(Counter(ev(v)['change'] for v in drift)),
                energy_extreme=len(ratios), energy_scales=scaled,
                precise_medians=sum(r['rule_code']==DENOM and r['reported_value']==0 and ev(r)['median']>0 for r in rows))


def write(out, rows, summary):
    (out/'summary.json').write_text(json.dumps(summary, indent=2, sort_keys=True)+'\n')
    for level in ('rules','reasons','status'):
        with (out/(level+'.csv')).open('w', newline='') as fp:
            w = csv.writer(fp)
            fields = ['total','filings','context','scale','arithmetic','other']
            w.writerow([level,*fields])
            for key, values in summary[level].items():
                w.writerow([key,*[values[k] for k in fields]])
    table = pa.Table.from_pylist(rows)
    pq.write_table(table, out/'review.parquet')
    require(pq.read_table(out/'review.parquet').to_pylist()==rows, "Parquet round trip")
    with sqlite3.connect(out/'review.sqlite') as con:
        cols = ','.join(f'{k} '+('INTEGER PRIMARY KEY' if k=='finding_id' else
            'INTEGER' if k in ('xml_line','follow_up') else 'REAL' if k in ('reported_value','expected_value','rel_diff') else 'TEXT') for k in rows[0])
        con.execute(f'CREATE TABLE review ({cols})')
        con.executemany('INSERT INTO review VALUES ('+','.join('?' for _ in rows[0])+')',
                        (tuple(row.values()) for row in rows))
        con.execute('CREATE INDEX by_reason ON review(reason)')
        con.execute('CREATE VIEW open_items AS SELECT * FROM review WHERE follow_up=1')
        require(con.execute('SELECT count(*) FROM open_items').fetchone()[0]==summary['follow_up']['total'], "Queue count")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--root', type=Path, required=True)
    args = p.parse_args()
    root = args.root.resolve()
    inputs = [root/'esg_screen.sqlite', *(root/'exports').glob(RUN+'*.parquet'),
              Path(__file__).resolve().parents[2]/'preregistration/PREREG_V1.md']
    before = {v.name:sha(v) for v in inputs}
    rows = replay(root)
    require(before=={v.name:sha(v) for v in inputs}, "Baseline changed during run")
    summary = aggregate(rows)
    manifest = dict(inputs=before, code=sha(Path(__file__)), data=sha_rows(rows))
    dest = root/'reviews'/VERSION/(manifest['data'][:12] + '-' + manifest['code'][:8])
    dest.parent.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(dir=dest.parent) as tmp:
        out = Path(tmp)/'result'
        out.mkdir(mode=0o700)
        write(out, rows, summary)
        (out/'manifest.json').write_text(json.dumps(manifest, indent=2, sort_keys=True)+'\n')
        if dest.exists():
            require(all(sha(f)==sha(dest/f.name) for f in out.iterdir()), "Existing result differs")
        else:
            out.rename(dest)
    print(dest)
    print(summary['before'],summary['follow_up'])
    print({k:v['total'] for k,v in summary['reasons'].items()})


def sha_rows(rows):
    return hashlib.sha256(json.dumps(rows,sort_keys=True,ensure_ascii=True).encode()).hexdigest()


if __name__ == '__main__':
    main()
