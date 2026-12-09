"""Kör derlem: her zaman kayıpsız dönüş; açık istekle gerçek Haiku kapsamı."""
import json
import os
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from kimlik_maske import maskele, geri_cevir, haiku_bul

DERLEM = [json.loads(s) for s in (Path(__file__).parent / 'veri' / 'kimlik-derlem.jsonl').read_text().splitlines() if s.strip()]


@pytest.mark.parametrize('satir', DERLEM, ids=lambda s: s['id'])
def test_kural_gidis_donus(satir):
    maskeli, harita = maskele(satir['metin'])
    assert geri_cevir(maskeli, harita) == (satir['metin'], [])


@pytest.mark.skipif(os.environ.get('ATLAS_MASKE_CANLI') != '1', reason='ATLAS_MASKE_CANLI=1 gerekli')
@pytest.mark.parametrize('satir', DERLEM, ids=lambda s: s['id'])
def test_canli_haiku(satir):
    bulunan, bilgi = haiku_bul(satir['metin'], {})
    assert bulunan is not None, bilgi
    maskeli, harita = maskele(satir['metin'], bulunan=bulunan)
    assert geri_cevir(maskeli, harita) == (satir['metin'], [])
    # notr alanı kasıtlı olarak ölçüme alınmaz.
    for k in satir['kimlikler']:
        deger = k['deger']
        assert deger not in maskeli, ('tam kaçak', deger, maskeli)
        parcalar = re.findall(r'(?<!\w)[A-ZÇĞİÖŞÜ][A-Za-zÇĞİÖŞÜçğıöşü]{2,}(?!\w)|(?<!\d)\d{3,}(?!\d)', deger)
        for parca in parcalar:
            assert not re.search(r'(?<!\w)' + re.escape(parca) + r'(?!\w)', maskeli), ('kısmi kaçak', parca, maskeli)
    for deger in satir['maskelenmemeli']:
        assert maskeli.count(deger) == satir['metin'].count(deger), ('aşırı maskeleme', deger, maskeli)


@pytest.mark.parametrize('tur', ['hesap', 'ogrno'])
def test_d13_yanlis_iban_turu_maskelenmez(tur):
    satir = next(s for s in DERLEM if s['id'] == 'd13')
    iban = 'TR33 0006 1005 1978 6457 8413 26'
    maskeli, harita = maskele(satir['metin'], bulunan=[{'tur': tur, 'deger': iban}])
    assert maskeli == satir['metin']
    assert geri_cevir(maskeli, harita) == (satir['metin'], [])
