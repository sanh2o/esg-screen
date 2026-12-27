"""Apply the accepted 90-case review as a new, private, append-only snapshot."""
import argparse
import csv
import hashlib
import json
import shutil
import sqlite3
import tempfile
from collections import Counter
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

INPUT = "a002fd267fa9-d5e6ae2e"
LEDGER = "5563867049554afc1efb348b70a12f7c8890bbfd1e8858191301daf74385eb6c"
SOURCE = "9edbe0779de05e3e05a409009e647a21cc7f1fd267e8d8e9bfbfd59d25362231"
DRIFT = "SILENT_RESTATEMENT"
PRIORITY = {"identity_check", "period_check", "disposal_sum", "note_denies_change"}
NOTES = "adjustment_acknowledged"
# Approved disposition, stored reason, mutually exclusive reporting bucket.
MAP = {
    "Confirmed conflict": ("REPORTING_CONFLICT", "verified_conflict", "conflict"),
    "Equivalent units": ("UNIT_RECONCILED", "same_after_conversion", "context"),
    "Explained revision": ("EXPLAINED_CHANGE", "explained_change", "context"),
    "Inconclusive": ("NEEDS_REVIEW", "comparison_unresolved", "other"),
    "Disclosed revision": ("DISCLOSED_RESTATEMENT", NOTES, "context"),
    "Partially explained": ("NEEDS_REVIEW", "partial_explanation", "other"),
}
EXPECTED = {"Priority": {"Confirmed conflict":9, "Equivalent units":1, "Explained revision":3, "Inconclusive":5},
            "Note match": {"Disclosed revision":70, "Partially explained":2}}
GROUP_SQL = """SELECT doc_key, rule_code, count(*) AS flags,
 group_concat(DISTINCT context_id) AS periods, group_concat(DISTINCT reason) AS reasons,
 group_concat(finding_id) AS finding_ids,
 min(CASE WHEN bucket='conflict' THEN 1 WHEN decision IS NOT NULL THEN 2
     WHEN bucket='arithmetic' THEN 3 WHEN bucket='scale' THEN 4 ELSE 5 END) AS review_order
 FROM (SELECT * FROM open_items ORDER BY finding_id)
 GROUP BY doc_key,rule_code ORDER BY review_order,flags DESC,doc_key,rule_code"""


def check(ok, why):
    if not ok:
        raise ValueError(why)


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def read_db(db):
    check(not Path(str(db)+'-wal').exists(), "Expected checkpointed snapshot")
    conn = sqlite3.connect(db.resolve().as_uri()+"?mode=ro&immutable=1",uri=True)
    conn.row_factory = sqlite3.Row
    try:
        check(conn.execute('PRAGMA integrity_check').fetchone()[0]=='ok','Source integrity')
        return [dict(x) for x in conn.execute("SELECT * FROM review ORDER BY finding_id")]
    finally:
        conn.close()


def apply(rows, records):
    index = {r['finding_id']:r for r in rows if r['reason'] in PRIORITY | {NOTES}}
    decisions = {}
    counts = {g:Counter() for g in EXPECTED}
    for item in records:
        i = int(item['Finding ID'])
        check(i not in decisions and i in index, 'Unexpected or repeated decision')
        r = index[i]
        group = 'Priority' if r['reason'] in PRIORITY else 'Note match'
        label = item['Decision']
        check(item['Selection']==group and label in EXPECTED[group], 'Selection conflict')
        check(r['reason']==item['Original reason'] and r['follow_up']==int(group=='Priority'), 'Wrong initial state')
        check(r['xml_line']==int(item['Current XML line']) and
              json.loads(r['details_json']).get('prior_xml_line')==(int(item['Original XML line']) if item['Original XML line'] else None),
              'Location mismatch')
        ref = float(item['Reference value'])
        check((round(ref,4) if r['reason']=='disposal_sum' else ref)==r['expected_value']
              and float(item['Compared value'])==r['reported_value'], 'Original values differ')
        decisions[i] = item
        counts[group][label] += 1
    check(set(decisions)==set(index) and counts==EXPECTED, 'Incomplete review or wrong mix')
    result = []
    for original in rows:
        r = original.copy()
        for k in ['reason','status','bucket','follow_up']:
            r['v2_'+k]=original[k]
        item = decisions.get(r['finding_id'])
        r.update(decision=None, review_note=None, action=None)
        if item:
            r.update(decision=item['Decision'], review_note=item['Evidence'], action=item['Recommended action'])
            r['status'],r['reason'],r['bucket'] = MAP[r['decision']]
            r['follow_up'] = int(r['bucket']!='context')
        result.append(r)
    return result


def counts(rows):
    return dict(total=len(rows), filings=len({r['doc_key'] for r in rows}),
                open_filings=len({r['doc_key'] for r in rows if r['follow_up']}),
                open=sum(r['follow_up'] for r in rows),
                **{k:sum(r['bucket']==k for r in rows) for k in ('context','conflict','scale','arithmetic','other')})


def summarize(rows):
    out = dict(version='review_v3', baseline='g2_full_001', before=counts(rows),
               previous_open=sum(r['v2_follow_up'] for r in rows),
               previous_filings=len({r['doc_key'] for r in rows if r['v2_follow_up']}),
               newly_closed=sum(r['v2_follow_up'] and not r['follow_up'] for r in rows),
               reopened=sum(r['follow_up'] and not r['v2_follow_up'] for r in rows),
               reviewed_open=sum(r['follow_up'] for r in rows if r['decision']),
               groups=len({(r['doc_key'],r['rule_code']) for r in rows if r['follow_up']}),
               reviewed_filings=len({r['doc_key'] for r in rows if r['decision']}),
               single=counts([r for r in rows if r['rule_code']!=DRIFT]),
               without_scale=counts([r for r in rows if r['follow_up'] and r['bucket']!='scale']),
               decisions=dict(Counter(r['decision'] for r in rows if r['decision'])))
    for key,attr in [('rules','rule_code'),('reasons','reason'),('statuses','status')]:
        out[key]={name:counts([r for r in rows if r[attr]==name]) for name in sorted({r[attr] for r in rows})}
    check((out['before']['total'],out['previous_open'],out['newly_closed'],out['reopened'],
           out['reviewed_open'],out['before']['open'])==(7334,6947,4,2,16,6945),'Reconciliation failed')
    return out


def export(folder, rows, summary):
    (folder/'summary.json').write_text(json.dumps(summary,sort_keys=True,indent=2)+'\n')
    for key in ('rules','reasons'):
        with (folder/(key+'.csv')).open('w',newline='') as stream:
            w=csv.writer(stream,lineterminator='\n')
            w.writerow([key,*summary['before'].keys()])
            for k,v in summary[key].items():
                w.writerow([k,*v.values()])
    target=folder/'review.sqlite'
    db=sqlite3.connect(target)
    try:
        columns=[]
        for k in rows[0]:
            kind='TEXT'
            if k=='finding_id':
                kind='INTEGER PRIMARY KEY'
            elif k in ('xml_line','follow_up','v2_follow_up'):
                kind='INTEGER'
            elif k in ('reported_value','expected_value','rel_diff'):
                kind='REAL'
            columns.append(f'{k} {kind}')
        db.execute('CREATE TABLE review ('+','.join(columns)+')')
        db.executemany('INSERT INTO review VALUES ('+','.join('?' for _ in columns)+')',
                       (tuple(r.values()) for r in rows))
        db.execute('CREATE VIEW open_items AS SELECT * FROM review WHERE follow_up=1')
        db.execute('CREATE VIEW decisions AS SELECT * FROM review WHERE decision IS NOT NULL')
        db.execute('CREATE INDEX by_reason ON review(reason)')
        q=db.execute(GROUP_SQL)
        groups=q.fetchall()
        check(len(groups)==summary['groups'] and sum(r[2] for r in groups)==6945,'Group count')
        with (folder/'grouped_queue.csv').open('w',newline='') as stream:
            w=csv.writer(stream)
            w.writerow([k[0] for k in q.description])
            w.writerows(groups)
        (folder/'grouped_queue.sql').write_text(GROUP_SQL+';\n')
        db.commit()
    finally:
        db.close()
    pq.write_table(pa.Table.from_pylist(rows),folder/'review.parquet')
    check(read_db(target)==rows==pq.read_table(folder/'review.parquet').to_pylist(),'Export verification')


def run(root, ledger, project):
    source=root/'reviews'/'review_v2'/INPUT
    db=source/'review.sqlite'
    old=json.loads((source/'manifest.json').read_text())['inputs']
    baseline=[root/'esg_screen.sqlite',project/'preregistration/PREREG_V1.md',
              *sorted((root/'exports').glob('g2_full_001*.parquet'))]
    check({p.name:sha(p) for p in baseline}==old, 'Frozen input changed')
    check(sha(ledger)==LEDGER and sha(db)==SOURCE,'Unexpected decision ledger or v2 source')
    files=baseline+[p for p in source.iterdir() if p.is_file()]
    inputs={p.name:sha(p) for p in files}
    rows=read_db(db)
    with ledger.open(encoding='utf-8-sig',newline='') as f:
        revised=apply(rows,list(csv.DictReader(f)))
    summary=summarize(revised)
    manifest=dict(inputs=inputs, decisions=LEDGER, code=sha(Path(__file__)), source=INPUT)
    dest=root/'reviews'/'review_v3'/(LEDGER[:12]+'-'+manifest['code'][:8])
    dest.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        folder=Path(tmp)/'release'
        folder.mkdir(mode=0o700)
        export(folder,revised,summary)
        shutil.copyfile(ledger,folder/'decisions.csv')
        check(sha(folder/'decisions.csv')==LEDGER,'Ledger changed')
        check(inputs=={p.name:sha(p) for p in files},'Input changed during processing')
        manifest['outputs']={p.name:sha(p) for p in folder.iterdir()}
        (folder/'manifest.json').write_text(json.dumps(manifest,sort_keys=True,indent=2)+'\n')
        if dest.exists():
            check(all(sha(p)==sha(dest/p.name) for p in folder.iterdir()),'Existing snapshot differs')
        else:
            folder.rename(dest)
    print(dest)
    print({k:v for k,v in summary.items() if k not in ['rules','reasons','statuses']})
    print(summary['rules'][DRIFT])


if __name__=='__main__':
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--root',type=Path,required=True)
    cli.add_argument('--decisions',type=Path,required=True)
    cli.add_argument('--project',type=Path,default=Path(__file__).resolve().parents[2])
    args=cli.parse_args()
    run(args.root,args.decisions,args.project)
