import csv
import json
import re
import sys
from pathlib import Path

import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from analysis import review_v3 as v3


def sample():
    rows,items=[],[]
    for selection, decisions in v3.EXPECTED.items():
        priority=selection=='Priority'
        for label,n in decisions.items():
            for _ in range(n):
                i=len(rows)+1
                reason='identity_check' if priority else v3.NOTES
                rows.append(dict(finding_id=i,reason=reason,status='old',bucket='other' if priority else 'context',
                                 follow_up=int(priority),xml_line=11,details_json='{"prior_xml_line":12}',
                                 expected_value=20,reported_value=70))
                items.append({'Finding ID':str(i),'Decision':label,'Original reason':reason,
                              'Selection':selection,'Original XML line':'12','Current XML line':'11',
                              'Reference value':'20','Compared value':'70','Recommended action':'test','Evidence':'test'})
    return rows,items


def test_overlay():
    rows,items=sample()
    revised=v3.apply(rows,items)
    assert sum(r['follow_up'] for r in revised)==16
    assert sum(r['follow_up'] for r in rows)==18
    assert all(r['v2_status']=='old' for r in revised)
    assert sum(r['bucket']=='conflict' for r in revised)==9
    for bad in [items[:-1],items+[items[0]], [dict(items[0],**{'Reference value':'21'})]+items[1:]]:
        with pytest.raises(ValueError):
            v3.apply(rows,bad)


def test_release():
    web=ROOT/('web' if (ROOT/'web').is_dir() else 'site')
    d=web/'data'
    data=json.loads((d/'review_v3.json').read_text())
    b=data['before']
    assert b['open']==data['previous_open']-data['newly_closed']+data['reopened']==6945
    assert b['total']==7334 and b['open_filings']==1010 and data['reviewed_open']==16
    assert b['open']+b['context']==b['total']
    assert data['rules'][v3.DRIFT]['open']==637
    assert sum(data['decisions'].values())==90
    for table,file in [('rules','review_v3.csv'),('reasons','review_v3_reasons.csv')]:
        with (d/file).open() as fp:
            rows=list(csv.DictReader(fp))
        assert {r[table]:{k:int(r[k]) for k in b} for r in rows}==data[table]
        for k in ('context','scale','arithmetic','conflict','other','total','open'):
            assert sum(int(r[k]) for r in rows)==b[k]
    html=(web/'index.html').read_text()
    assert 'Review v3' in html and '6,945' in html
    assert 'review_v3.json' in html
    assert all('review_v3' in p.name for p in d.glob('*v3*'))
    for path in d.glob('review_v3*'):
        assert not re.search(r'IN_NSE_BRSR:|finding_id|doc_key|source_url|file_sha256|entity_name|review_note|https?://',path.read_text())
