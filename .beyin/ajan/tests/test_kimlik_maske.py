"""Uydurma kimliklerle mekanik maske ve kayıpsız dönüş sınamaları."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from kimlik_maske import maskele, geri_cevir, ADLAR


class KimlikMaskeTests(unittest.TestCase):
    def kontrol(self, metin, tur):
        sonuc, harita = maskele(metin)
        self.assertIn('[' + tur + '-', sonuc)
        self.assertEqual(geri_cevir(sonuc, harita), (metin, []))
        self.assertEqual(maskele(sonuc, harita=harita), (sonuc, harita))
        return sonuc, harita

    def test_telefon(self):
        for x in ('+90 (532) 111-22-33', '0532 111 22 33', '532 111 22 33', '0532 111 22 33.',
                  '(0212) 111.22.33', '02121112233', '+44 20 7123 4567', '+1 (202) 555-0123'):
            with self.subTest(x=x):
                self.kontrol(x, 'TEL')

    def test_numaralar(self):
        self.kontrol('10000000146', 'TCKN')  # algoritmik sentetik örnek
        self.kontrol('T.C.: 12345678901', 'TCKN')
        self.kontrol('12345678901 (TC)', 'TCKN')
        for ipucu in ('öğrenci no', 'öğrenci numarası:', 'öğrenci numaram', 'okul no', 'no:'):
            self.kontrol(ipucu + ' 2023123456', 'OGRNO')

    def test_kisi(self):
        self.assertGreaterEqual(len(ADLAR), 400)
        for x in ("Ayşe Yılmaz'ı", "Ayşe YILMAZ'ı", "Tunç Hoca'ya", 'Zorg Hocam', 'Zorg Bey', 'Zorg Hanım',
                  'Dr. Zorg Örneksel', 'Prof. Zorg Örneksel', 'Doç. Zorg Örneksel',
                  'Arş. Gör. Zorg Örneksel', 'Öğr. Gör. Zorg Örneksel', 'arkadaşım Zorg',
                  'kardeşim Zorg', 'Ayşe', 'Deniz Örneksel'):
            with self.subTest(x=x):
                self.kontrol(x, 'KISI')
        self.assertEqual(maskele("Ayşe'ye")[0], "[KISI-1]'ye")
        self.assertEqual(maskele('[KISI-1] Örneksel')[0], '[KISI-1] Örneksel')

    def test_kisi_dosyasi(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / 'kisiler.txt'
            p.write_text('Zorg Örneksel\n', encoding='utf-8')
            self.assertEqual(maskele('Zorg Örneksel', {'kisi_listesi': str(p)})[0], '[KISI-1]')
        self.assertEqual(maskele('Zorg', {'kisi_listesi': '/yok/kisiler.txt'})[0], 'Zorg')

    def test_adres(self):
        for x in ('Atatürk Mah. Cumhuriyet Cad. No: 12 Kadıköy/İstanbul',
                  'Örnek Sokak No: 8 Kat: 2 Daire: 3 Ankara', 'Örnek Sitesi Apt. 2'):
            self.kontrol(x, 'ADRES')

    def test_konum(self):
        for x in ('41.123456, 29.654321', '-33.123, 151.456',
                  'https://maps.google.com/@41.123,29.456,15z',
                  'https://maps.google.com/?q=41.123,29.456'):
            self.kontrol(x, 'KONUM')

    def test_hesap(self):
        for x in ('insta @ornek.yz', '@ornek_yz', 'kullanıcı adı: ornek_yz', 'kullanıcı adım ornek_yz',
                  'hesabım ornek_yz', 'nick: ornek_yz'):
            self.kontrol(x, 'HESAP')
        for domain, user in (('instagram.com/', 'ornek'), ('x.com/', 'ornek'),
                             ('twitter.com/', 'ornek'), ('tiktok.com/@', 'ornek'),
                             ('github.com/', 'ornek'), ('linkedin.com/in/', 'ornek'),
                             ('t.me/', 'ornek'), ('youtube.com/@', 'ornek')):
            sonuc, _ = self.kontrol('https://' + domain + user + '/repo', 'HESAP')
            self.assertIn(domain, sonuc)
            self.assertTrue(sonuc.endswith('/repo'))

    def test_dokunulmazlar(self):
        for x in ('v5.32.111.22.33', '2026-11-16', '16.11.2026', '12:34:56', ':53211',
                  '1794841234', '05321112233abcdef', '532 111 222 TL', '05321112233 USD',
                  '/tmp/Ayşe/05321112233.txt', '/tmp/Ayşe', './Ayşe/Yılmaz.md',
                  'notlar/Ayşe.md', 'notlar/Ayşe', '@types/node', '@dataclass', '@dataclass\nclass X:',
                  'ayse@example.com', 'Ayşe@example.com', 'Claude Code', 'Command Code',
                  'Visual Studio Code', 'Google Drive', 'Veri Yapıları', 'İstanbul', 'İstanbul Aydın Üniversitesi',
                  'Yazılım Mühendisliği', 'Sabri Ülker Üniversitesi',
                  'Deniz Can Umut Barış Ece Nur Bahar Yağmur Güneş Doğa Su Ay', '[KISI-1]'):
            with self.subTest(x=x):
                self.assertEqual(maskele(x)[0], x)

    def test_ayar_ve_tutarlilik(self):
        s, h = maskele('Ayşe Ayşe')
        self.assertEqual(s, '[KISI-1] [KISI-1]')
        self.assertEqual(maskele('Fatma', harita=h)[0], '[KISI-2]')
        self.assertEqual(maskele('Ayşe', {'turler': []})[0], 'Ayşe')
        self.assertEqual(maskele('Ayşe', {'acik': False})[0], 'Ayşe')
        self.assertEqual(maskele('Ayşe', {'korunan_adlar': ['Ayşe']})[0], 'Ayşe')

    def test_geri_bozuk_etiket(self):
        for x in ('[KİŞİ-1]', '[KISI 1]', '[KISI_1]', '[kisi-1]', '[kişi_1]'):
            self.assertEqual(geri_cevir(x + "'ye", {'[KISI-1]': 'Ayşe'}), ("Ayşe'ye", []))
        self.assertEqual(geri_cevir('[TEL-99]', {}), ('[TEL-99]', ['[TEL-99]']))

    def test_cakisma_ve_birebir(self):
        for x in ('[KISI-1] Ayşe', '[kişi_1] Ayşe [TEL-1] 05321112233',
                  'Ayşe\r\nFatma\t 0532 111 22 33\n', '', '🙂\x00Ayşe', '[TEL-' + '9' * 5000 + '] 05321112233'):
            s, h = maskele(x)
            self.assertEqual(geri_cevir(s, h)[0], x)

    def test_turler_ayri_ve_olumsuzlar(self):
        ornekler = {'telefon': ('05321112233', '1234567890'),
                    'tckn': ('10000000146', '12345678901'),
                    'ogrno': ('öğrenci no 2023123456', '2023123456'),
                    'kisi': ('Ayşe Örneksel', 'Veri Yapıları'),
                    'adres': ('Örnek Mahallesi Ankara', 'İstanbul'),
                    'konum': ('41.123,29.456', '91.123,181.456'),
                    'hesap': ('insta @ornek', '@types/node')}
        for tur, (olumlu, olumsuz) in ornekler.items():
            with self.subTest(tur=tur):
                self.assertNotEqual(maskele(olumlu, {'turler': [tur]})[0], olumlu)
                self.assertEqual(maskele(olumsuz, {'turler': [tur]})[0], olumsuz)
                self.assertEqual(maskele(olumlu, {'turler': []})[0], olumlu)

    def test_karma_metinlerde_birebir(self):
        import random
        r = random.Random(42)
        parcalar = ['Ayşe', 'Örnek Mah. .', '[KISI-1]', '[kişi_2]',
                    '05321112233', 'insta @ornek', '41.123,29.456',
                    '/tmp/Ayşe', 'e@example.com', "'ye", '🙂', '\r\n', '\t']
        for _ in range(200):
            x = ' '.join(r.choices(parcalar, k=8))
            s, h = maskele(x)
            self.assertEqual(geri_cevir(s, h)[0], x)

    def test_kabul(self):
        x = "Ayşe Yılmaz'ı ara: 0532 111 22 33, Tunç Hoca'ya söyle, öğrenci no 2023123456, Atatürk Mah. Cumhuriyet Cad. No: 12 Kadıköy/İstanbul, insta @ayse.yz"
        s, h = maskele(x)
        self.assertEqual(geri_cevir(s, h)[0], x)
        for kimlik in ('Ayşe', 'Yılmaz', '0532', 'Tunç', '2023123456', 'Atatürk', 'Kadıköy', 'ayse.yz'):
            self.assertNotIn(kimlik, s)


class DerlemRegresyonTests(unittest.TestCase):
    def test_kullanici_adim_ipucu_bozulmaz(self):
        self.assertEqual(maskele('kullanıcı adım: yekta_kod')[0], 'kullanıcı adım: [HESAP-1]')

    def test_cumle_sonunda_tckn(self):
        self.assertEqual(maskele('kimlik numarası 20406080178.')[0], 'kimlik numarası [TCKN-1].')

    def test_ali_express_marka(self):
        self.assertEqual(maskele('Ali Express üzerinden alışveriş')[0], 'Ali Express üzerinden alışveriş')

    def test_derece_konum(self):
        s, h = maskele('38.4237° N, 27.1428° E')
        self.assertNotIn('38.4237', s)
        self.assertEqual(geri_cevir(s, h)[0], '38.4237° N, 27.1428° E')

    def test_osm_konum(self):
        x = 'https://www.openstreetmap.org/?mlat=40.1885&mlon=29.0610#map=16/40.1885/29.0610'
        s, h = maskele(x)
        self.assertNotIn('40.1885', s)
        self.assertNotIn('29.0610', s)
        self.assertEqual(geri_cevir(s, h)[0], x)


class BulunanTests(unittest.TestCase):
    def test_gecisler_sinir_ek_ve_genisletme(self):
        x = "Mert Kaya, Mert Kaya'ya; Kaya'nın Mert'e; mert kaya, Kayalar"
        s, h = maskele(x, bulunan=[{'tur': 'kisi', 'deger': 'Mert Kaya'}])
        self.assertEqual(s, "[KISI-1], [KISI-1]'ya; [KISI-2]'nın [KISI-3]'e; mert kaya, Kayalar")
        self.assertEqual(geri_cevir(s, h)[0], x)

    def test_konum_genisletme_url_ve_kod(self):
        x = '41.0422, 29.0067 https://maps.example/?lat=41.0422\n```json\n{"lat":41.0422,"lon":29.0067}\n```'
        s, h = maskele(x, bulunan=[{'tur': 'konum', 'deger': '41.0422, 29.0067'}])
        self.assertNotIn('41.0422', s)
        self.assertNotIn('29.0067', s)
        self.assertEqual(geri_cevir(s, h)[0], x)

    def test_koruma_ve_olmayan_deger(self):
        x = 'Zorg /tmp/Zorg Zorg@example.com [KISI-8] [KISI-1]'
        bilgi = {}
        s, h = maskele(x, bulunan=[{'tur': 'kisi', 'deger': d} for d in
                                  ('Zorg', '[KISI-1]', '[KISI-8]', 'Olmayan')], bilgi=bilgi)
        self.assertEqual(s, '[KISI-9] /tmp/Zorg Zorg@example.com [KISI-8] [KISI-1]')
        self.assertEqual(bilgi['metinde_olmayan'], 1)
        self.assertEqual(geri_cevir(s, h)[0], x)

    def test_bos_liste_kisi_kuralini_kapatir_ama_yedek_surur(self):
        x = 'Ayşe ve Zorg Hoca 05321112233'
        self.assertEqual(maskele(x, bulunan=[])[0], 'Ayşe ve Zorg Hoca [TEL-1]')
        self.assertNotIn('Ayşe', maskele(x, bulunan=None)[0])
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / 'kisiler.txt'
            p.write_text('Zorg\n')
            self.assertEqual(maskele('Zorg', {'kisi_listesi': str(p)}, bulunan=[])[0], '[KISI-1]')

    def test_uzun_cakisma_kazanir(self):
        x = 'Mert Kaya'
        s, h = maskele(x, bulunan=[{'tur': 'hesap', 'deger': 'Mert'},
                                  {'tur': 'kisi', 'deger': x}])
        self.assertEqual(s, '[KISI-1]')
        self.assertEqual(geri_cevir(s, h)[0], x)


class HaikuBulTests(unittest.TestCase):
    def test_basarili_cagri_ve_ayarlar(self):
        import json
        from unittest.mock import patch
        from types import SimpleNamespace
        from kimlik_maske import haiku_bul, BULUCU_SISTEM, BULUCU_SEMA
        def sahte(komut, **kw):
            self.assertEqual(komut, ['/ornek/claude', '-p', '--model', 'ornek-haiku', '--tools', '',
                                    '--system-prompt', BULUCU_SISTEM, '--json-schema', json.dumps(BULUCU_SEMA),
                                    '--output-format', 'json', '--no-session-persistence',
                                    '--strict-mcp-config', '--setting-sources', ''])
            self.assertEqual(kw['input'], 'Elif')
            self.assertEqual(kw['timeout'], 12)
            self.assertEqual(kw['env']['BEYIN_INVOKED_BY'], 'atlas-ajan')
            self.assertEqual(list(Path(kw['cwd']).iterdir()), [])
            return SimpleNamespace(returncode=0, stdout=json.dumps({'structured_output': {
                'kimlikler': [{'tur': 'kisi', 'deger': 'Elif'}]}}))
        with patch('kimlik_maske.subprocess.run', side_effect=sahte):
            sonuc, bilgi = haiku_bul('Elif', {'bulucu_komut': '/ornek/claude',
                                           'bulucu_model': 'ornek-haiku', 'bulucu_zaman_asimi': 12})
        self.assertEqual(sonuc, [{'tur': 'kisi', 'deger': 'Elif'}])
        self.assertIsNone(bilgi['hata'])
        self.assertEqual(bilgi['parca'], 1)
        self.assertGreaterEqual(bilgi['sure_sn'], 0)

    def test_hatalar_none(self):
        import json
        import subprocess
        from unittest.mock import patch
        from types import SimpleNamespace
        from kimlik_maske import haiku_bul
        hatalar = [subprocess.TimeoutExpired('claude', 90), OSError('başlatılamadı'),
                   SimpleNamespace(returncode=1, stdout=''),
                   SimpleNamespace(returncode=0, stdout='{'),
                   SimpleNamespace(returncode=0, stdout='[]')]
        for veri in ({}, {'kimlikler': {}}, {'kimlikler': [None]},
                     {'kimlikler': [{'tur': 'sirket', 'deger': 'X'}]},
                     {'kimlikler': [{'tur': [], 'deger': 'X'}]},
                     {'kimlikler': [{'tur': 'kisi', 'deger': ''}]},
                     {'kimlikler': [{'tur': 'kisi', 'deger': 7}]}):
            hatalar.append(SimpleNamespace(returncode=0, stdout=json.dumps({'structured_output': veri})))
        for hata in hatalar:
            with self.subTest(hata=hata):
                kw = {'side_effect': hata} if isinstance(hata, Exception) else {'return_value': hata}
                with patch('kimlik_maske.subprocess.run', **kw):
                    sonuc, bilgi = haiku_bul('Elif', {})
                self.assertIsNone(sonuc)
                self.assertTrue(bilgi['hata'])

    def test_parcalama_birlestirme_ve_kismi_hata(self):
        import json
        import threading
        import time
        from unittest.mock import patch
        from types import SimpleNamespace
        from kimlik_maske import haiku_bul
        parcalar, aktif, tepe = [], 0, 0
        kilit = threading.Lock()
        def sahte(komut, **kw):
            nonlocal aktif, tepe
            with kilit:
                parcalar.append(kw['input'])
                aktif += 1
                tepe = max(tepe, aktif)
            time.sleep(0.01)
            with kilit:
                aktif -= 1
            return SimpleNamespace(returncode=0, stdout=json.dumps({'structured_output': {
                'kimlikler': [{'tur': 'kisi', 'deger': 'Elif'}]}}))
        x = ('a' * 19999 + '\n') * 12
        with patch('kimlik_maske.subprocess.run', side_effect=sahte):
            sonuc, bilgi = haiku_bul(x, {})
        self.assertEqual(len(sonuc), 1)
        self.assertEqual(bilgi['parca'], len(parcalar))
        self.assertEqual(''.join(parcalar), x)
        self.assertTrue(all(len(p) <= 40000 and p.endswith('\n') for p in parcalar))
        self.assertGreater(tepe, 1)
        self.assertLessEqual(tepe, 4)
        def kismi(komut, **kw):
            if kw['input'].startswith('b'):
                raise OSError('hata')
            return sahte(komut, **kw)
        with patch('kimlik_maske.subprocess.run', side_effect=kismi):
            sonuc, bilgi = haiku_bul('a' * 39999 + '\n' + 'b', {})
        self.assertIsNone(sonuc)
        self.assertTrue(bilgi['hata'])
        parcalar.clear()
        with patch('kimlik_maske.subprocess.run', side_effect=sahte):
            _, bilgi = haiku_bul('a' * 80001, {})
        self.assertEqual(sorted(map(len, parcalar)), [1, 40000, 40000])


def test_semasiz_sosyal_url_dosya_yolu_sayilmaz():
    x = 'instagram.com/sarp.gezgin /tmp/instagram.com/sarp.gezgin'
    s, h = maskele(x, bulunan=[{'tur': 'hesap', 'deger': 'sarp.gezgin'}])
    assert s == 'instagram.com/[HESAP-1] /tmp/instagram.com/sarp.gezgin'
    assert geri_cevir(s, h) == (x, [])


# Çapraz inceleme: bulucunun yanıtları sabittir; gerçek motor çağrılmaz.
import json
import pytest

REGRESYONLAR = [
    ('B1', json.dumps({'istek': 'Satır 1\nAyşe Yılmaz\n0532 111 22 33\n10000000146'}, ensure_ascii=False),
     [{'tur': 'kisi', 'deger': 'Ayşe Yılmaz'}],
     '{"istek": "Satır 1\\n[KISI-1]\\n[TEL-1]\\n[TCKN-1]"}'),
    ('B1b', json.dumps({'adres': 'Atatürk Mah. Cumhuriyet Cad. No: 12', 'not': 'x'}), [],
     '{"adres": "[ADRES-1]", "not": "x"}'),
    ('hesap-etiketi', '@ali ile analiz ve maliyet konuş', [{'tur': 'hesap', 'deger': 'ali'}],
     '@[HESAP-1] ile analiz ve maliyet konuş'),
    ('ogrenci-no-ve-kosu', 'koşu 20200101-120000-abcd, öğrenci no 202611', [{'tur': 'ogrno', 'deger': '202611'}],
     'koşu 20200101-120000-abcd, öğrenci no [OGRNO-1]'),
    ('B3', 'Adres: Bahariye cad. No: 12/4 Kadıköy/İstanbul',
     [{'tur': 'adres', 'deger': 'Bahariye cad. No: 12/4 Kadıköy/İstanbul'}], 'Adres: [ADRES-1]'),
    ('B4', 'Ayşe\nYılmaz geldi', [{'tur': 'kisi', 'deger': 'Ayşe Yılmaz'}], '[KISI-1] geldi'),
    ('B8a', 'Prof. Dr. Zorg Örneksel ile görüş', None, 'Prof. Dr. [KISI-1] ile görüş'),
    ('B8b', 'kullanıcı adı Ayşe Yılmaz', None, 'kullanıcı adı [KISI-1]'),
    ('B9', 'TR33 0006 1005 1978 6457 8413 26',
     [{'tur': 'hesap', 'deger': 'TR33 0006 1005 1978 6457 8413 26'}], 'TR33 0006 1005 1978 6457 8413 26'),
]


@pytest.mark.parametrize('bulgu,metin,bulunan,beklenen', REGRESYONLAR, ids=[r[0] for r in REGRESYONLAR])
def test_capraz_regresyon(bulgu, metin, bulunan, beklenen):
    s, h = maskele(metin, bulunan=bulunan)
    assert s == beklenen
    assert geri_cevir(s, h) == (metin, [])


@pytest.mark.parametrize('tur', ['ogrno', 'tckn', 'telefon'])
def test_bulunan_sayisal_zincir_siniri(tur):
    x = '202611-16 16.202611 202611.16 a202611 202611z 202611'
    s, _ = maskele(x, bulunan=[{'tur': tur, 'deger': '202611'}])
    assert s == x[:-6] + '[' + {'ogrno': 'OGRNO', 'tckn': 'TCKN', 'telefon': 'TEL'}[tur] + '-1]'


def test_bulunan_kisi_normalizasyon_ve_parca_yedegi():
    x = 'Zorg\tÖrneksel ve Zorg başka Örneksel'
    s, h = maskele(x, bulunan=[{'tur': 'kisi', 'deger': 'Zorg Örneksel'}])
    assert s == '[KISI-1] ve [KISI-2] başka [KISI-3]'
    assert geri_cevir(s, h) == (x, [])
    assert maskele('Zorg başka Örneksel', bulunan=[{'tur': 'kisi', 'deger': 'Zorg Örneksel'}])[0] == '[KISI-1] başka [KISI-2]'


@pytest.mark.parametrize('unvan', ['Doç. Dr.', 'Dr. Öğr. Üyesi', 'Arş. Gör.'])
def test_zincir_unvan(unvan):
    assert maskele(unvan + ' Zorg Örneksel ile görüş')[0] == unvan + ' [KISI-1] ile görüş'


@pytest.mark.parametrize('tur', ['hesap', 'ogrno'])
@pytest.mark.parametrize('deger', ['TR330006100519786457841326', 'TR33 0006 1005 1978 6457 8413 26', 'ali@example.com'])
def test_bulunan_iban_eposta_suzgeci(tur, deger):
    assert maskele(deger, bulunan=[{'tur': tur, 'deger': deger}])[0] == deger


def test_haiku_koruma_onceligi():
    x = 'Zorg Üniversitesi Zorg/yol /tmp/Zorg Zorg@example.com [KISI-8]'
    s, h = maskele(x, bulunan=[{'tur': 'kisi', 'deger': 'Zorg'}])
    assert s == '[KISI-9] Üniversitesi [KISI-9]/yol /tmp/Zorg Zorg@example.com [KISI-8]'
    assert geri_cevir(s, h) == (x, [])


def test_adres_anahtari_duyarsiz_ondeki_cumle_korunur():
    assert maskele('bu yıl Bahariye cad. No: 12')[0] == 'bu yıl [ADRES-1]'
    assert maskele('kodda no: 202611 var')[0] == 'kodda no: [OGRNO-1] var'


@pytest.mark.parametrize('kacis', [r'\n', r'\t', r'\r'])
def test_kural_kacis_sonrasi_kisi_ve_konum(kacis):
    x = kacis + 'Ayşe Yılmaz ' + kacis + '41.123, 29.456'
    s, h = maskele(x)
    assert s == kacis + '[KISI-1] ' + kacis + '[KONUM-1]'
    assert geri_cevir(s, h) == (x, [])
