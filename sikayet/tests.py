import re
import shutil
import tempfile
from datetime import timedelta
from io import BytesIO

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from . import services
from .models import (
    Birim, Degerlendirme, DogrulamaKodu, Durum, GidenMesaj, Gorev, GorevDurumu, KayitHareketi, Kategori,
    Kullanici, Rol, SahaEkibi, SistemAyarlari, SorunKaydi,
)

MEDYA = tempfile.mkdtemp()


def foto(ad="f.jpg"):
    tampon = BytesIO()
    Image.new("RGB", (40, 30), (120, 30, 30)).save(tampon, "JPEG")
    return SimpleUploadedFile(ad, tampon.getvalue(), content_type="image/jpeg")


@override_settings(MEDIA_ROOT=MEDYA, SECURE_SSL_REDIRECT=False)
class Temel(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDYA, ignore_errors=True)

    def setUp(self):
        self.fen = Birim.objects.create(birim_adi="Fen İşleri Müdürlüğü")
        self.park = Birim.objects.create(birim_adi="Park ve Bahçeler Müdürlüğü")
        self.cukur = Kategori.objects.create(
            birim=self.fen, kategori_adi="Çukur / Bozuk Yol", risk_duzeyi="yuksek", anahtar_kelimeler="çukur, asfalt"
        )
        self.kaldirim = Kategori.objects.create(birim=self.fen, kategori_adi="Kaldırım Hasarı", anahtar_kelimeler="kaldırım")
        self.agac = Kategori.objects.create(
            birim=self.park, kategori_adi="Ağaç", risk_duzeyi="yuksek", anahtar_kelimeler="ağaç, dal kırıl"
        )
        self.ekip = SahaEkibi.objects.create(birim=self.fen, ekip_adi="Asfalt Ekibi 1")
        self.ekip2 = SahaEkibi.objects.create(birim=self.fen, ekip_adi="Asfalt Ekibi 2")
        self.yonetici = self._personel("fen", Rol.BIRIM_YONETICISI, birim=self.fen)
        self.park_yon = self._personel("park", Rol.BIRIM_YONETICISI, birim=self.park)
        self.saha = self._personel("asfalt1", Rol.SAHA_PERSONELI, birim=self.fen, ekip=self.ekip)
        self.saha2 = self._personel("asfalt2", Rol.SAHA_PERSONELI, birim=self.fen, ekip=self.ekip2)
        self.admin = self._personel("admin", Rol.SISTEM_YONETICISI)
        self.v1 = Kullanici.objects.create(username="v1", rol=Rol.VATANDAS, telefon="05000000001", first_name="Ayşe")
        self.v2 = Kullanici.objects.create(username="v2", rol=Rol.VATANDAS, telefon="05000000002", first_name="Ali")

    def _personel(self, kadi, rol, **kw):
        u = Kullanici(username=kadi, rol=rol, first_name=kadi.title(), **kw)
        u.set_password("Gizli-sifre-123")
        u.save()
        return u

    def _bildir(self, kullanici, kategori=None, enlem="37.776500", boylam="29.086400"):
        return services.bildirim_olustur(
            kullanici, kategori or self.cukur, enlem, boylam, "Lise Cd.", "Yolda çukur var", foto()
        )


class KuralTestleri(Temel):
    def test_fotograf_sayisi(self):
        with self.assertRaises(services.IsKuraliHatasi):
            services.bildirim_olustur(self.v1, self.cukur, "37.7", "29.0", "", "Çukur", None, [foto()])
        kayit, _ = services.bildirim_olustur(
            self.v1, self.cukur, "37.7", "29.0", "", "Çukur", foto(), [foto("b.jpg"), foto("c.jpg"), foto("d.jpg")]
        )
        self.assertEqual(len(kayit.ilk_bildirim.fotograflar), 3)  # en fazla 3


    def test_aciliyet_yarisi_kategori_yarisi_bildirim(self):
        self.assertEqual(services.aciliyet_hesapla(self.cukur, 1), 60)       # 50 + 10
        self.assertEqual(services.aciliyet_hesapla(self.kaldirim, 1), 30)    # 20 + 10
        self.assertEqual(services.aciliyet_hesapla(self.cukur, 9), 100)      # 50 + en fazla 50
        self.assertEqual(services.aciliyet_hesapla(self.kaldirim, 4), 60)    # 20 + 40

    def test_kategori_onerisi(self):
        self.assertEqual(services.kategori_oner("Okul önünde büyük ÇUKURLAR var"), self.cukur)
        self.assertEqual(services.kategori_oner("Kaldırım taşları kırık"), self.kaldirim)
        self.assertIsNone(services.kategori_oner("Kafe masa sandalye koymuş"))  # "dal" eşleşmemeli
        self.assertIsNone(services.kategori_oner(""))

    def test_mukerrer_50_metre_icinde_birlesir(self):
        k1, yeni1 = self._bildir(self.v1)
        k2, yeni2 = self._bildir(self.v2, enlem="37.776800", boylam="29.086400")  # ~33 m kuzey
        self.assertTrue(yeni1)
        self.assertFalse(yeni2)
        self.assertEqual(k1.pk, k2.pk)
        k1.refresh_from_db()
        self.assertEqual(k1.bildirim_sayisi, 2)
        self.assertEqual(k1.aciliyet_puani, 70)
        self.assertTrue(KayitHareketi.objects.filter(kayit=k1, islem_turu="Mükerrer bildirim eklendi").exists())

    def test_mukerrer_uzak_farkli_kategori_veya_kapali_ise_yeni_kayit(self):
        k1, _ = self._bildir(self.v1)
        uzak, yeni = self._bildir(self.v2, enlem="37.777300")  # ~89 m
        self.assertTrue(yeni)
        farkli, yeni = self._bildir(self.v2, kategori=self.kaldirim)
        self.assertTrue(yeni)
        k1.durum = Durum.KAPATILDI
        k1.save()
        uzak.durum = Durum.KAPATILDI
        uzak.save()
        tekrar, yeni = self._bildir(self.v2)
        self.assertTrue(yeni)
        self.assertNotEqual(tekrar.pk, k1.pk)

    def test_mukerrer_zaman_siniri_yok(self):
        k1, _ = self._bildir(self.v1)
        SorunKaydi.objects.filter(pk=k1.pk).update(olusturma_tarihi=timezone.now() - timedelta(days=400))
        k2, yeni = self._bildir(self.v2)
        self.assertFalse(yeni)
        self.assertEqual(k2.pk, k1.pk)

    def test_yeni_kayit_birime_duser_ve_vatandasa_mesaj_gider(self):
        kayit, _ = self._bildir(self.v1)
        self.assertEqual(kayit.durum, Durum.BIRIMDE)
        self.assertEqual(kayit.birim, self.fen)
        self.assertTrue(GidenMesaj.objects.filter(alici="05000000001", metin__contains=f"#{kayit.pk}").exists())

    def test_ekip_atama_ve_musaitlik(self):
        kayit, _ = self._bildir(self.v1)
        services.ekip_ata(kayit, self.ekip, self.yonetici)
        kayit.refresh_from_db()
        self.assertEqual(kayit.durum, Durum.ATANDI)
        self.assertEqual(self.ekip.anlik_durum, "gorevde")
        ikinci, _ = self._bildir(self.v2, kategori=self.kaldirim)
        with self.assertRaises(services.IsKuraliHatasi):
            services.ekip_ata(ikinci, self.ekip2, self.park_yon)  # başka birimin yöneticisi
        # elinde iş olan (görevde) ekibe de yeni iş atanabilir
        services.ekip_ata(ikinci, self.ekip, self.yonetici)
        self.assertEqual(self.ekip.gorevler.exclude(gorev_durumu="tamamlandi").count(), 2)
        # izinli ekibe atanamaz
        ucuncu, _ = self._bildir(self.v1, kategori=self.kaldirim, enlem="37.800000")
        self.ekip.musaitlik_durumu = False
        self.ekip.save()
        with self.assertRaises(services.IsKuraliHatasi):
            services.ekip_ata(ucuncu, self.ekip, self.yonetici)

    def test_beklemeye_alma(self):
        kayit, _ = self._bildir(self.v1)
        services.beklemeye_al(kayit, self.yonetici)
        self.assertEqual(kayit.durum, Durum.BEKLEMEDE)
        services.ekip_ata(kayit, self.ekip, self.yonetici)
        self.assertEqual(kayit.durum, Durum.ATANDI)

    def test_reddet_alan_disi_dogru_birime_yonlendirir(self):
        kayit, _ = self._bildir(self.v1)
        with self.assertRaises(services.IsKuraliHatasi):
            services.reddet(kayit, self.yonetici, "alan_disi")  # birim seçilmedi
        services.reddet(kayit, self.yonetici, "alan_disi", "Park alanında", self.park)
        kayit.refresh_from_db()
        self.assertEqual(kayit.birim, self.park)
        self.assertEqual(kayit.durum, Durum.BIRIMDE)

    def test_reddet_gercek_degilse_kapatir(self):
        kayit, _ = self._bildir(self.v1)
        services.reddet(kayit, self.yonetici, "gercek_degil")
        self.assertEqual(kayit.durum, Durum.KAPATILDI)
        self.assertIsNotNone(kayit.kapanis_tarihi)

    def test_gorev_kapatma_karar_tablosu(self):
        kayit, _ = self._bildir(self.v1)
        services.ekip_ata(kayit, self.ekip, self.yonetici)
        gorev = Gorev.objects.get(kayit=kayit)
        with self.assertRaises(services.IsKuraliHatasi):
            services.gorev_guncelle(gorev, self.saha, True, None, "Not var")       # fotoğraf yok
        with self.assertRaises(services.IsKuraliHatasi):
            services.gorev_guncelle(gorev, self.saha, True, foto(), "")            # açıklama yok
        with self.assertRaises(services.IsKuraliHatasi):
            services.gorev_guncelle(gorev, self.saha2, True, foto(), "Bitti")      # başka ekip
        services.gorev_guncelle(gorev, self.saha, False, None, "Malzeme bekleniyor")
        gorev.refresh_from_db()
        self.assertEqual(gorev.gorev_durumu, GorevDurumu.DEVAM)
        services.gorev_guncelle(gorev, self.saha, True, foto(), "Asfalt döküldü")
        kayit.refresh_from_db()
        self.assertEqual(kayit.durum, Durum.COZULDU)
        self.assertEqual(self.ekip.anlik_durum, "musait")
        self.assertTrue(GidenMesaj.objects.filter(metin__contains="çözüldü").exists())
        services.kaydi_kapat(kayit, self.yonetici)
        self.assertEqual(kayit.durum, Durum.KAPATILDI)

    def test_degerlendirme(self):
        kayit, _ = self._bildir(self.v1)
        with self.assertRaises(services.IsKuraliHatasi):
            services.degerlendir(kayit, self.v1, 5)  # henüz çözülmedi
        kayit.durum = Durum.COZULDU
        kayit.save()
        with self.assertRaises(services.IsKuraliHatasi):
            services.degerlendir(kayit, self.v2, 5)  # bildirimi yok
        services.degerlendir(kayit, self.v1, 4, "iyi")
        with self.assertRaises(services.IsKuraliHatasi):
            services.degerlendir(kayit, self.v1, 5)  # ikinci kez
        self.assertEqual(Degerlendirme.objects.get().puan, 4)

    def test_ayar_degisince_aciliyet_yeniden_hesaplanir(self):
        kayit, _ = self._bildir(self.v1)
        ayar = SistemAyarlari.yukle()
        ayar.yuksek_risk_puani = 40
        ayar.save()
        services.tum_aciliyetleri_guncelle()
        kayit.refresh_from_db()
        self.assertEqual(kayit.aciliyet_puani, 50)

    def test_iletisim_normalize(self):
        self.assertEqual(services.iletisim_normalize("0532 123 45 67"), "05321234567")
        self.assertEqual(services.iletisim_normalize("+90 532 123 45 67"), "05321234567")
        self.assertEqual(services.iletisim_normalize("5321234567"), "05321234567")
        self.assertEqual(services.iletisim_normalize("Ali@Ornek.com"), "ali@ornek.com")
        self.assertIsNone(services.iletisim_normalize("0212 123 45 67"))
        self.assertIsNone(services.iletisim_normalize("abc"))


class EkranTestleri(Temel):
    def _kod(self, iletisim):
        metin = GidenMesaj.objects.filter(alici=iletisim).first().metin
        return re.search(r"\d{6}", metin).group()

    def test_vatandas_giris_kod_ekranda_gorunmez(self):
        c = self.client
        r = c.post(reverse("giris"), {"ad": "Ayşe", "soyad": "Yılmaz", "iletisim": "0532 111 22 33", "kvkk": "on"})
        self.assertRedirects(r, reverse("dogrulama"))
        kod = self._kod("05321112233")
        sayfa = c.get(reverse("dogrulama"))
        self.assertNotContains(sayfa, kod)
        self.assertContains(sayfa, "0532 *** ** 33")
        r = c.post(reverse("dogrulama"), {"kod": list("000000" if kod != "000000" else "111111"), "islem": "dogrula"})
        self.assertContains(r, "Kod hatalı")
        r = c.post(reverse("dogrulama"), {"kod": list(kod), "islem": "dogrula"})
        self.assertRedirects(r, reverse("yeni_bildirim"))
        u = Kullanici.objects.get(telefon="05321112233")
        self.assertEqual((u.rol, u.first_name, u.has_usable_password()), (Rol.VATANDAS, "Ayşe", False))

    def test_kvkk_onayi_zorunlu(self):
        r = self.client.post(reverse("giris"), {"ad": "A", "soyad": "B", "iletisim": "05321112233"})
        self.assertEqual(r.status_code, 200)
        self.assertFalse(DogrulamaKodu.objects.exists())

    def test_suresi_dolan_kod(self):
        self.client.post(reverse("giris"), {"ad": "A", "soyad": "B", "iletisim": "05321112233", "kvkk": "on"})
        kod = self._kod("05321112233")
        DogrulamaKodu.objects.update(olusturma=timezone.now() - timedelta(minutes=4))
        r = self.client.post(reverse("dogrulama"), {"kod": list(kod), "islem": "dogrula"})
        self.assertContains(r, "süresi doldu")

    def test_uctan_uca_akis(self):
        c = self.client
        c.force_login(self.v1)
        sayfa = c.get(reverse("yeni_bildirim"))
        self.assertContains(sayfa, "Yeni Bildirim Oluştur")
        self.assertEqual(c.get(reverse("api_kategori_oner"), {"metin": "asfalt bozuk"}).json()["kategori"]["id"], self.cukur.pk)
        r = c.post(reverse("yeni_bildirim"), {
            "enlem": "37.776500", "boylam": "29.086400", "adres": "Lise Cd.", "aciklama": "Büyük çukur",
            "kategori": self.cukur.pk, "fotograf": foto(), "fotograf3": foto("ucuncu.jpg"),
        })
        kayit = SorunKaydi.objects.get()
        # 1. fotoğraf zorunlu, 2. ve 3. isteğe bağlı: boş bırakılan atlanır
        self.assertEqual(len(kayit.ilk_bildirim.fotograflar), 2)
        self.assertEqual(sayfa.content.decode().count('class="foto-girdi"'), 3)
        self.assertRedirects(r, reverse("bildirim_alindi", args=[kayit.pk]))
        self.assertContains(c.get(reverse("bildirim_alindi", args=[kayit.pk])), f"#{kayit.pk}")
        self.assertEqual(
            c.get(reverse("api_benzer_kayit"), {"kategori": self.cukur.pk, "enlem": "37.7766", "boylam": "29.0864"}).json()["kayit"]["id"],
            kayit.pk,
        )
        # birim yöneticisi
        c.force_login(self.yonetici)
        self.assertContains(c.get(reverse("is_listesi") + f"?kayit={kayit.pk}"), "Kabul Et ve Ata")
        r = c.post(reverse("kayit_islem", args=[kayit.pk, "ata"]), {}, follow=True)  # ekip seçilmeden
        self.assertContains(r, "saha ekibini seçin")
        c.post(reverse("kayit_islem", args=[kayit.pk, "ata"]), {"ekip": self.ekip.pk})
        kayit.refresh_from_db()
        self.assertEqual(kayit.durum, Durum.ATANDI)
        for ad in ("harita", "birim_ekipler", "birim_raporlar"):
            self.assertEqual(c.get(reverse(ad)).status_code, 200, ad)
        self.assertEqual(c.get(reverse("birim_raporlar") + "?bicim=csv")["Content-Type"], "text/csv; charset=utf-8")
        # saha ekibi
        c.force_login(self.saha)
        gorev = Gorev.objects.get()
        r = c.get(reverse("gorevlerim"))
        self.assertContains(r, "Çukur / Bozuk Yol")
        self.assertContains(r, "Fen İşleri Müdürlüğü")  # bağlı olduğu birim görünür
        r = c.get(reverse("gorevlerim") + "?sekme=birim")
        self.assertContains(r, "Size atandı")
        self.assertContains(c.get(reverse("gorevlerim") + f"?sekme=birim&kategori={self.cukur.pk}"), "Size atandı")
        self.assertEqual(c.get(reverse("gorevlerim") + "?sekme=tamamlanan").status_code, 200)
        r = c.post(reverse("gorev_detay", args=[gorev.pk]), {"tamamen": "evet", "cozum_notu": ""})
        self.assertContains(r, "fotoğraf")
        r = c.post(reverse("gorev_detay", args=[gorev.pk]), {"tamamen": "evet", "cozum_notu": "Kapatıldı", "cozum_fotografi": foto()})
        self.assertRedirects(r, reverse("gorevlerim"))
        kayit.refresh_from_db()
        self.assertEqual(kayit.durum, Durum.COZULDU)
        # vatandaş puanlar
        c.force_login(self.v1)
        self.assertContains(c.get(reverse("bildirim_detay", args=[kayit.pk])), "Hizmeti Değerlendirin")
        c.post(reverse("puanla", args=[kayit.pk]), {"puan": "5", "yorum": "Teşekkürler"})
        self.assertTrue(Degerlendirme.objects.filter(kayit=kayit, puan=5).exists())
        # birim yöneticisi kapatır
        c.force_login(self.yonetici)
        c.post(reverse("kayit_islem", args=[kayit.pk, "kapat"]))
        kayit.refresh_from_db()
        self.assertEqual(kayit.durum, Durum.KAPATILDI)

    def test_yetki_sinirlari(self):
        kayit, _ = self._bildir(self.v1)
        c = self.client
        self.assertRedirects(c.get(reverse("is_listesi")), reverse("personel_giris") + "?next=/birim/")
        c.force_login(self.v1)
        self.assertEqual(c.get(reverse("is_listesi")).status_code, 403)
        self.assertEqual(c.get(reverse("yonetim_raporlar")).status_code, 403)
        c.force_login(self.v2)
        self.assertEqual(c.get(reverse("bildirim_detay", args=[kayit.pk])).status_code, 404)  # başkasının kaydı
        c.force_login(self.park_yon)
        c.post(reverse("kayit_islem", args=[kayit.pk, "ata"]), {"ekip": self.ekip.pk})
        kayit.refresh_from_db()
        self.assertEqual(kayit.durum, Durum.BIRIMDE)  # başka birimin kaydına dokunamaz
        services.ekip_ata(kayit, self.ekip, self.yonetici)
        c.force_login(self.saha2)
        self.assertEqual(c.get(reverse("gorev_detay", args=[Gorev.objects.get().pk])).status_code, 404)

    def test_personel_girisi_ve_yonlendirme(self):
        r = self.client.post(reverse("personel_giris"), {"username": "fen", "password": "Gizli-sifre-123"})
        self.assertRedirects(r, reverse("yonlendir"), fetch_redirect_response=False)
        self.assertRedirects(self.client.get(reverse("yonlendir")), reverse("is_listesi"))
        self.client.logout()
        r = self.client.post(reverse("personel_giris"), {"username": "fen", "password": "yanlis"})
        self.assertContains(r, "hatalı")
        # e-posta ile giriş (büyük/küçük harf duyarsız)
        self.yonetici.email = "fen@kentsorun.test"
        self.yonetici.save()
        r = self.client.post(reverse("personel_giris"), {"username": "FEN@kentsorun.test", "password": "Gizli-sifre-123"})
        self.assertRedirects(r, reverse("yonlendir"), fetch_redirect_response=False)

    def test_yonetim_ekranlari(self):
        c = self.client
        c.force_login(self.admin)
        for ad in ("yonetim_raporlar", "yonetim_kategoriler", "yonetim_birimler", "yonetim_kullanicilar",
                   "yonetim_ekipler", "islem_kayitlari", "ayarlar", "giden_mesajlar"):
            self.assertEqual(c.get(reverse(ad)).status_code, 200, ad)
        self.assertEqual(c.get(reverse("yonetim_kategoriler") + f"?duzenle={self.cukur.pk}").status_code, 200)
        r = c.post(reverse("yonetim_kategoriler") + f"?duzenle={self.cukur.pk}", {
            "kategori_adi": "Çukur / Bozuk Yol", "birim": self.fen.pk, "risk_duzeyi": "normal",
            "anahtar_kelimeler": "çukur", "aciklama": "", "aktif": "on",
        })
        self.assertEqual(r.status_code, 302)
        self.cukur.refresh_from_db()
        self.assertEqual(self.cukur.risk_duzeyi, "normal")
        r = c.post(reverse("ayarlar"), {
            "yuksek_risk_puani": 80, "normal_risk_puani": 20, "bildirim_basina_puan": 10, "sla_cok_acil_saat": 24,
            "sla_acil_saat": 48, "sla_normal_saat": 72, "mukerrer_mesafe_m": 50,
        })
        self.assertContains(r, "en fazla 50")
        r = c.post(reverse("yonetim_kullanicilar") + "?yeni=1", {
            "first_name": "Yeni", "last_name": "Personel", "username": "yeni", "email": "Yeni@kentsorun.test", "rol": "saha_personeli",
            "ekip": self.ekip.pk, "yeni_sifre": "Uzun-sifre-2026", "is_active": "on",
        })
        self.assertEqual(r.status_code, 302)
        yeni = Kullanici.objects.get(username="yeni")
        self.assertEqual(yeni.birim, self.fen)
        self.assertTrue(yeni.check_password("Uzun-sifre-2026"))
        self.assertEqual(c.get(reverse("yedek_indir"))["Content-Type"], "application/json; charset=utf-8")
