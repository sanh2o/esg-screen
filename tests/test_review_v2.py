import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'src'))
from analysis import review_v2 as review


def test_unit_scales_and_overflow():
    assert review.scale(20.34e6, True) == 6
    assert review.scale(20.34e-5, True) == -5
    assert review.scale(1, True) == 0
    assert review.scale(101) == 2
    assert review.scale(1e-7) == -7
    assert review.scale(1.3) == 0
    assert review.scale(0) == 0
    assert review.cross({'water':20.34,'waste':20.35e6})[0]
    assert not review.cross({'water':20,'waste':29e6})[0]
    assert not review.cross({'water':1,'waste':20e6})[0]


@pytest.mark.parametrize('decimals,expected', [('INF','display'),('10','declared'),(None,'display')])
def test_no_inferred_precision_closure(decimals, expected):
    fact = SimpleNamespace(numeric_value=1e-10, raw_text='0.0000000001', decimals=decimals)
    assert review.precision(fact,1.2975e-10)==expected
    assert not review.precision(fact,3e-10)


@pytest.mark.parametrize('text,expected', [
    ('P6E3 FY24-25 data has been restated to reflect an acquisition.', 'affirmative'),
    ('P6 E3: Previous year data has been adjusted.', 'affirmative'),
    ('The previous year’s water consumption data has been restated.', 'affirmative'),
    ('Essential Indicator 3: The prior year figures have not been restated.', 'negative'),
    ('P6E9 Previous year data has been adjusted.', 'unknown'),
    ('P6E3 The previous year revenue has been adjusted for PPP.', 'unknown'),
    ('P6E3 The previous year water intensity has been restated.', 'unknown'),
    ('P6E3 The previous year water withdrawal has been restated.', 'unknown'),
    ('FY24-25 data has been restated.', 'unknown'),
    ('Water has been adjusted for current operations.', 'unknown'),
    ('P6E3 Previous year figures have been restated. Previous year figures have not been restated.', 'negative'),
])
def test_scoped_notes(text, expected):
    assert review.find_note(text,'TotalVolumeOfWaterConsumption')[0]==expected


def test_wrong_scope():
    assert review.find_note('P6 E7 FY24-25 Scope 2 data has been revised.', 'TotalScope1Emissions')[0]=='unknown'


def test_replay_signature_and_multiset():
    row={k:1 for k in review.FIELDS}
    row['details']={'a':2}
    assert review.signature(row)!=review.signature(dict(row,xml_line=0))
    assert review.signature(row)!=review.signature(dict(row,details={'a':3}))
    with pytest.raises(ValueError):
        review.require(False, 'digest mismatch')


def test_summary_when_deployed():
    site = ROOT/('web' if (ROOT/'web').is_dir() else 'site')
    path = site/'data'/'review_v2.json'
    if not path.is_file():
        pytest.skip('No aggregate release bundled')
    j = json.loads(path.read_text())
    assert j['before']['total']==7334
    assert j['before']['filings']==1048
    assert j['single_before']['filings']==972
    for group in ['rules','reasons','status']:
        for k in ['context','scale','arithmetic','other','total']:
            assert sum(r[k] for r in j[group].values())==j['before'][k]
    assert j['before']['context']+j['follow_up']['total']==7334
    assert j['before']['scale']+j['without_scale']['total']==j['follow_up']['total']
    assert sum(j['changes'].values())==727
    assert j['energy_extreme']==312 and sum(j['energy_scales'].values())==250
    for text in ('doc_key','file_sha256','"entity_','source_url','IN_NSE_BRSR:', 'excerpt','evidence_snippet'):
        assert text not in path.read_text()


@pytest.mark.parametrize('unit,energy,co2,amount,reason', [
    ('GJ',1000,'tCO2e',100,'factor_in_range'),
    ('MJ',1000000,'tCO2e',100,'factor_in_range'),
    ('kJ',1000000000,'MtCO2e',100,'factor_in_range'),
    ('TJ',1,'ktCO2e',.1,'factor_in_range'),
    ('J',1e12,'tCO2e',100,'factor_in_range'),
    ('J',1e11,'tCO2e',100,'energy_below_minimum'),
    ('GJ',101,'tCO2e',1000,'emissions_energy'),
    ('unknown',1000,'tCO2e',100,'unit_check_ef')])
def test_conversions(unit,energy,co2,amount,reason):
    def get(t):
        u,v=(co2,amount/2) if 'Scope' in t else (unit,energy)
        return SimpleNamespace(unit_measures=('u:'+u,),numeric_value=v)
    assert review.emission_review(get)[1]==reason
