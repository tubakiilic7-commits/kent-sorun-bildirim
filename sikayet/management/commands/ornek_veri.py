"""Denizli için birimler, kategoriler, saha ekipleri, personel hesapları ve örnek kayıtlar.

Kullanım:
    python manage.py ornek_veri                 # şifreyi rastgele üretir ve ekrana yazar
    python manage.py ornek_veri --sifre Gizli123!
    python manage.py ornek_veri --sifirla       # mevcut verileri silip baştan kurar
    python manage.py ornek_veri --kayitsiz      # yalnızca tanımlar ve hesaplar (örnek bildirim yok)
"""
import random
import secrets
from datetime import timedelta
from decimal import Decimal
from io import BytesIO

from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone
from PIL import Image, ImageDraw, ImageFont

from sikayet import services
from sikayet.models import (
    Bildirim, Birim, Degerlendirme, DogrulamaKodu, Durum, GidenMesaj, Gorev, GorevDurumu, KayitHareketi,
    Kategori, Kullanici, Rol, SahaEkibi, SistemAyarlari, SorunKaydi,
)

Y, N = "yuksek", "normal"

# (birim adı, kullanıcı adı, yönetici adı, telefon, e-posta, [ekipler], [(kategori, risk, anahtar kelimeler)])
BIRIMLER = [
    ("DESKİ (Su ve Kanalizasyon İdaresi)", "deski", "Zeynep Arslan", "185", "info@deski.gov.tr",
     ["Arıza Ekibi 1", "Kanal Ekibi"],
     [("Su Kaçağı / Boru Patlağı", Y, "su kaçağı, boru patla, patlak boru, patladı, su akıyor, su fışkır, ana boru, vana"),
      ("Su Kesintisi", N, "su yok, su kesik, su kesintisi, su gelmiyor, basınç, sular kesik"),
      ("Kanalizasyon / Rögar Sorunu", Y, "kanalizasyon, rögar, lağım, tıkan, taştı, foseptik, pis su"),
      ("Yağmur Suyu Mazgalı", N, "mazgal, ızgara, yağmur suyu, su birikintisi, göllen")]),
    ("Fen İşleri Müdürlüğü", "fenisleri", "Mehmet Kaya", "0258 211 10 01", "fenisleri@denizli.bel.tr",
     ["Asfalt Ekibi 1", "Asfalt Ekibi 2", "Yol Bakım Ekibi", "Kaldırım Ekibi"],
     [("Çukur / Bozuk Yol", Y, "çukur, asfalt, bozuk yol, yol bozuk, yolda delik, çöküntü, yama"),
      ("Kaldırım Hasarı", N, "kaldırım, parke, bordür, kırık taş, taşlar kırık, kaldırım taşı"),
      ("İstinat Duvarı", Y, "istinat, duvar yıkıl, duvar çatla, duvar çök")]),
    ("Ulaşım Dairesi Başkanlığı", "ulasim", "Hasan Çelik", "0258 211 10 04", "ulasim@denizli.bel.tr",
     ["Sinyalizasyon Ekibi", "Çizgi ve Levha Ekibi"],
     [("Trafik Işığı Arızası", Y, "trafik ışığı, trafik lambası, sinyalizasyon, ışıklar yanmıyor, ışık yanmıyor, kırmızı ışık, sinyal"),
      ("Trafik Levhası", N, "levha, trafik işareti, dur levhası, levha devril"),
      ("Yol Çizgisi", N, "yol çizgi, şerit, yaya geçidi, çizgi silin, çizgiler silin, zebra"),
      ("Kasis / Hız Kesici", N, "kasis, hız kesici, tümsek"),
      ("Toplu Taşıma Durağı", N, "durak, otobüs durağı, dolmuş durağı")]),
    ("Temizlik İşleri Müdürlüğü", "temizlik", "Ali Demir", "0258 211 10 02", "temizlik@denizli.bel.tr",
     ["Çöp Toplama Ekibi 1", "Çöp Toplama Ekibi 2"],
     [("Çöp Toplama", N, "çöp, toplanmadı, alınmadı, poşet, atık birik, kötü koku"),
      ("Konteyner Hasarı", N, "konteyner, çöp kutusu, çöp bidonu, kapağı kırık"),
      ("Sokak Temizliği", N, "süpür, yıkama, sokak kirli, pislik, cadde kirli")]),
    ("Çevre Koruma ve Kontrol Dairesi", "cevre", "Ayten Koç", "0258 211 10 06", "cevre@denizli.bel.tr",
     ["Çevre Denetim Ekibi"],
     [("Kaçak Hafriyat / Moloz Dökümü", N, "hafriyat, moloz, inşaat atığı, döküm, kaçak döküm, toprak dök"),
      ("Çevre Kirliliği", N, "kirlilik, duman, kimyasal, yakıyor, yakma, hava kirliliği, atık su")]),
    ("İklim Değişikliği ve Sıfır Atık Dairesi", "sifiratik", "Burcu Yalın", "0258 211 10 07", "sifiratik@denizli.bel.tr",
     ["Geri Dönüşüm Ekibi"],
     [("Geri Dönüşüm", N, "geri dönüşüm, ambalaj, kağıt, plastik, cam kumbara"),
      ("Atık Yağ Toplama", N, "atık yağ, bitkisel yağ, kızartma yağı")]),
    ("Park ve Bahçeler Müdürlüğü", "parkbahce", "Elif Şahin", "0258 211 10 05", "parkbahce@denizli.bel.tr",
     ["Park Bakım Ekibi", "Ağaç Budama Ekibi"],
     [("Park Hasarı / Oyun Grubu", N, "park, oyun grubu, salıncak, kaydırak, bank, oturak, çocuk parkı"),
      ("Ağaç Budama / Devrilen Ağaç", Y, "ağaç, dalı kırıl, dal kırıl, devril, budama, kurumuş"),
      ("Sulama Arızası", N, "sulama, fıskiye, refüj, çimler")]),
    ("İmar ve Şehircilik Dairesi (Yapı Kontrol)", "imar", "Kemal Er", "0258 211 10 08", "imar@denizli.bel.tr",
     ["Yapı Denetim Ekibi"],
     [("Metruk / Tehlikeli Bina", Y, "metruk, terk edilmiş, harabe, yıkılmak üzere, tehlikeli bina, boş bina"),
      ("Kaçak Yapı", N, "kaçak yapı, ruhsatsız, izinsiz inşaat, kaçak kat"),
      ("Tabela / Görüntü Kirliliği", N, "tabela, afiş, görüntü kirliliği, pankart, reklam panosu")]),
    ("Veteriner İşleri Müdürlüğü", "veteriner", "Deniz Ateş", "0258 211 10 09", "veteriner@denizli.bel.tr",
     ["Hayvan Bakım Ekibi"],
     [("Yaralı / Hasta Hayvan", Y, "yaralı, hasta, sokak hayvanı, sokak köpeği, kedi, köpek, sahipsiz"),
      ("Saldırgan Hayvan", Y, "saldırgan, ısırdı, saldırdı, köpek sürüsü, havlayarak")]),
    ("Sağlık İşleri Müdürlüğü (İlaçlama)", "saglik", "Seda Kurt", "0258 211 10 10", "saglik@denizli.bel.tr",
     ["İlaçlama Ekibi"],
     [("Haşere / İlaçlama", N, "sivrisinek, karasinek, haşere, ilaçlama, fare, böcek, hamam böceği")]),
    ("Zabıta Müdürlüğü", "zabita", "Okan Tunç", "0258 211 10 11", "zabita@denizli.bel.tr",
     ["Zabıta Ekibi 1"],
     [("Kaldırım / Yol İşgali", N, "işgal, kaldırıma park, kaldırımı kapat, masa sandalye, tezgah"),
      ("Seyyar Satıcı", N, "seyyar, işportacı, satıcı"),
      ("Pazar Yeri Düzeni", N, "pazar yeri, pazarcı, pazar alanı")]),
    ("İtfaiye Dairesi Başkanlığı", "itfaiye", "Murat Bulut", "112", "itfaiye@denizli.bel.tr",
     ["Müdahale Ekibi"],
     [("Su Baskını / Tehlikeli Durum", Y, "su baskını, sel, bodrumu su bastı, mahsur, tehlike")]),
    ("Afet İşleri ve Risk Yönetimi Dairesi", "afet", "Gül Önal", "0258 211 10 12", "afet@denizli.bel.tr",
     ["Afet Müdahale Ekibi"],
     [("Heyelan / Toprak Kayması", Y, "heyelan, toprak kayması, kayma, yamaç, toprak çök")]),
]

VATANDASLAR = [
    ("Ayşe", "Yılmaz", "05000000001"), ("Ahmet", "Demirtaş", "05000000002"), ("Fatma", "Şen", "05000000003"),
    ("Mustafa", "Aydın", "05000000004"), ("Zehra", "Koç", "05000000005"), ("Emre", "Kılıç", "05000000006"),
    ("Hatice", "Polat", "05000000007"), ("Burak", "Öztürk", "05000000008"),
]

ADRESLER = [
    "Üniversite Cd., Kınıklı", "Lise Cd., Merkezefendi", "İstiklal Cd., Pamukkale", "Doktorlar Cd., Merkezefendi",
    "Atatürk Cd., Pamukkale", "Çınar Cd., Pamukkale", "Saltak Cd., Pamukkale", "Gazi Mustafa Kemal Blv.",
    "Çaybaşı Cd., Merkezefendi", "Kayalık Cd., Merkezefendi", "İzmir Blv., Merkezefendi", "Hastane Cd., Pamukkale",
    "Camikebir Mah., Pamukkale", "Sırakapılar Mah., Merkezefendi", "Bağbaşı Mah., Pamukkale", "Servergazi Mah.",
]

ACIKLAMALAR = {
    "Çukur / Bozuk Yol": "Okul önündeki yolda büyük bir çukur var, yağmurdan sonra su doluyor.",
    "Kaldırım Hasarı": "Kaldırım taşları kırılmış, yaşlılar ve bebek arabaları için tehlikeli.",
    "İstinat Duvarı": "Yol kenarındaki istinat duvarında büyük çatlaklar oluştu.",
    "Su Kaçağı / Boru Patlağı": "Sabahtan beri yoldan su akıyor, boru patlamış olabilir.",
    "Kanalizasyon / Rögar Sorunu": "Rögar taştı, sokakta çok kötü koku var.",
    "Yağmur Suyu Mazgalı": "Mazgal tıkalı, yağmur yağınca köşede göllenme oluyor.",
    "Trafik Işığı Arızası": "Kavşaktaki trafik ışıkları dünden beri yanmıyor.",
    "Yol Çizgisi": "Okul önündeki yaya geçidinin çizgileri silinmiş.",
    "Trafik Levhası": "Dur levhası devrilmiş, sürücüler fark etmiyor.",
    "Çöp Toplama": "Üç gündür çöpler toplanmadı, poşetler birikti.",
    "Konteyner Hasarı": "Çöp konteynerinin kapağı kırık, kediler etrafa saçıyor.",
    "Park Hasarı / Oyun Grubu": "Çocuk parkındaki salıncağın zinciri kopmuş.",
    "Ağaç Budama / Devrilen Ağaç": "Rüzgarda ağacın büyük dalı kırıldı, yolu kapatıyor.",
    "Yaralı / Hasta Hayvan": "Sokakta yaralı bir köpek var, ayağını kullanamıyor.",
    "Haşere / İlaçlama": "Mahallede sivrisinek çok arttı, ilaçlama yapılmasını istiyoruz.",
    "Kaldırım / Yol İşgali": "Kafe kaldırımı masa sandalyeyle tamamen kapatmış.",
    "Kaçak Hafriyat / Moloz Dökümü": "Boş arsaya gece kamyonla moloz dökülüyor.",
}

COZUM_NOTLARI = {
    "Çukur / Bozuk Yol": "Çukur asfaltla kapatıldı, çevresinde yol düzeltmesi yapıldı.",
    "Kaldırım Hasarı": "Kırık kaldırım taşları yenisiyle değiştirildi.",
    "Su Kaçağı / Boru Patlağı": "Patlayan boru değiştirildi, su verildi.",
    "Kanalizasyon / Rögar Sorunu": "Hat açıldı, rögar temizlendi ve dezenfekte edildi.",
    "Trafik Işığı Arızası": "Arızalı kontrol kartı değiştirildi, ışıklar çalışıyor.",
    "Çöp Toplama": "Biriken çöpler toplandı, alan yıkandı.",
    "Park Hasarı / Oyun Grubu": "Salıncak zinciri ve oturağı yenilendi.",
    "Ağaç Budama / Devrilen Ağaç": "Kırılan dal kesilip kaldırıldı, ağaç budandı.",
}

RENKLER = [(118, 120, 125), (92, 110, 128), (140, 128, 110), (98, 124, 96), (120, 104, 138)]


def ascii_ad(metin):
    tablo = str.maketrans("çğıöşüÇĞİÖŞÜ", "cgiosuCGIOSU")
    return "".join(c for c in metin.translate(tablo).lower() if c.isalnum())


def ornek_foto(baslik, alt, renk):
    """Örnek veriler için basit bir yer tutucu fotoğraf üretir."""
    resim = Image.new("RGB", (800, 560), renk)
    ciz = ImageDraw.Draw(resim)
    for i in range(0, 560, 8):
        ton = tuple(min(255, c + int(40 * i / 560)) for c in renk)
        ciz.rectangle([0, i, 800, i + 8], fill=ton)
    ciz.polygon([(0, 560), (800, 560), (800, 390), (0, 430)], fill=tuple(max(0, c - 35) for c in renk))
    try:
        font = ImageFont.load_default(size=40)
        kucuk = ImageFont.load_default(size=24)
    except TypeError:  # eski Pillow
        font = kucuk = ImageFont.load_default()
    ciz.text((40, 40), baslik, fill="white", font=font)
    ciz.text((40, 100), alt, fill=(235, 235, 235), font=kucuk)
    ciz.text((40, 500), "Örnek fotoğraf", fill=(230, 230, 230), font=kucuk)
    tampon = BytesIO()
    resim.save(tampon, "JPEG", quality=80)
    return ContentFile(tampon.getvalue(), name=f"ornek-{secrets.token_hex(6)}.jpg")


class Command(BaseCommand):
    help = "Denizli için tanımları, personel hesaplarını ve örnek bildirimleri oluşturur."

    def add_arguments(self, parser):
        parser.add_argument("--sifre", help="Tüm personel hesaplarının şifresi (verilmezse rastgele üretilir)")
        parser.add_argument("--sifirla", action="store_true", help="Mevcut tüm verileri silip baştan kurar")
        parser.add_argument("--kayitsiz", action="store_true", help="Örnek bildirim/kayıt oluşturma")

    @transaction.atomic
    def handle(self, *args, **o):
        if Birim.objects.exists():
            if not o["sifirla"]:
                raise CommandError("Veritabanında zaten veri var. Baştan kurmak için --sifirla ekleyin.")
            for model in (Degerlendirme, Gorev, Bildirim, KayitHareketi, SorunKaydi, GidenMesaj, DogrulamaKodu):
                model.objects.all().delete()
            Kullanici.objects.all().delete()
            Kategori.objects.all().delete()
            SahaEkibi.objects.all().delete()
            Birim.objects.all().delete()

        sifre = o["sifre"] or secrets.token_urlsafe(9)
        SistemAyarlari.yukle()
        self.rnd = random.Random(2026)
        self.hesaplar = []

        admin = self._personel("bilgiislem", "Gülbeyaz", "Çınar", Rol.SISTEM_YONETICISI, sifre)
        self.ekipler = {}
        for ad, kadi, yonetici, tel, eposta, ekipler, kategoriler in BIRIMLER:
            birim = Birim.objects.create(birim_adi=ad, telefon=tel, eposta=eposta)
            y_ad, y_soyad = yonetici.split(" ", 1)
            self._personel(kadi, y_ad, y_soyad, Rol.BIRIM_YONETICISI, sifre, birim=birim)
            for kat, risk, kelimeler in kategoriler:
                Kategori.objects.create(birim=birim, kategori_adi=kat, risk_duzeyi=risk, anahtar_kelimeler=kelimeler)
            for i, ekip_adi in enumerate(ekipler):
                ekip = SahaEkibi.objects.create(
                    birim=birim, ekip_adi=ekip_adi, arac_plakasi=f"20 ABC {100 + len(self.ekipler) + 1}"
                )
                self.ekipler[ekip_adi] = ekip
                self._personel(
                    ascii_ad(ekip_adi).replace("ekibi", ""), "Ekip", "Şefi", Rol.SAHA_PERSONELI, sifre,
                    birim=birim, ekip=ekip, tam_ad=f"{ekip_adi} Şefi",
                )

        if not o["kayitsiz"]:
            self._ornek_kayitlar(admin)

        self.stdout.write(self.style.SUCCESS("\nÖrnek veriler oluşturuldu.\n"))
        self.stdout.write(f"Tüm personel hesaplarının şifresi: {sifre}\n")
        self.stdout.write("Rol                 E-posta (giriş)               Ad / birim")
        for rol, kadi, aciklama in self.hesaplar:
            self.stdout.write(f"{rol:<20}{kadi:<30}{aciklama}")
        self.stdout.write(
            "\nVatandaş girişi: ad, soyad ve telefon (ör. 0500 000 00 01). Giriş kodu 'Giden SMS/E-posta' "
            "ekranında (sistem yöneticisi) görünür.\n"
        )

    def _personel(self, kadi, ad, soyad, rol, sifre, birim=None, ekip=None, tam_ad=None):
        u = Kullanici(username=kadi, email=f"{kadi}@kentsorun.test", first_name=ad, last_name=soyad, rol=rol, birim=birim, ekip=ekip,
                      ekip_sefi=rol == Rol.SAHA_PERSONELI)
        if tam_ad:
            u.first_name, u.last_name = tam_ad.rsplit(" ", 1)[0], "Şefi"
        u.set_password(sifre)
        u.save()
        etiket = {Rol.SISTEM_YONETICISI: "Sistem Yöneticisi", Rol.BIRIM_YONETICISI: "Birim Yöneticisi",
                  Rol.SAHA_PERSONELI: "Saha Ekibi"}[rol]
        yer = ekip.ekip_adi if ekip else (birim.birim_adi if birim else "Bilgi İşlem")
        self.hesaplar.append((etiket, f"{kadi}@kentsorun.test", f"{ad} {soyad} · {yer}" if not tam_ad else yer))
        return u

    # ------------------------------------------------------------------ örnek kayıtlar
    def _ornek_kayitlar(self, admin):
        rnd = self.rnd
        simdi = timezone.now()
        vatandaslar = []
        for ad, soyad, tel in VATANDASLAR:
            v = Kullanici(username=f"v_{tel}", first_name=ad, last_name=soyad, telefon=tel, rol=Rol.VATANDAS)
            v.set_unusable_password()
            v.save()
            vatandaslar.append(v)

        # (kategori, durum, gün önce, bildirim sayısı, ekip)
        plan = [
            ("Çukur / Bozuk Yol", Durum.BEKLEMEDE, 2, 4, None),
            ("Çukur / Bozuk Yol", Durum.ATANDI, 3, 3, "Asfalt Ekibi 2"),
            ("Kaldırım Hasarı", Durum.BIRIMDE, 1, 2, None),
            ("Çukur / Bozuk Yol", Durum.ATANDI, 4, 1, "Yol Bakım Ekibi"),
            ("Kaldırım Hasarı", Durum.BIRIMDE, 0, 1, None),
            ("İstinat Duvarı", Durum.BIRIMDE, 1, 1, None),
            ("Çukur / Bozuk Yol", Durum.COZULDU, 6, 2, "Asfalt Ekibi 1"),
            ("Çukur / Bozuk Yol", Durum.KAPATILDI, 12, 3, "Asfalt Ekibi 2"),
            ("Kaldırım Hasarı", Durum.KAPATILDI, 18, 1, "Kaldırım Ekibi"),
            ("Çukur / Bozuk Yol", Durum.KAPATILDI, 25, 2, "Asfalt Ekibi 1"),
            ("Kaldırım Hasarı", Durum.KAPATILDI, 33, 1, "Kaldırım Ekibi"),
            ("Çukur / Bozuk Yol", Durum.KAPATILDI, 40, 1, "Yol Bakım Ekibi"),
            ("Çukur / Bozuk Yol", Durum.KAPATILDI, 47, 2, "Asfalt Ekibi 2"),
            ("Su Kaçağı / Boru Patlağı", Durum.ATANDI, 1, 3, "Arıza Ekibi 1"),
            ("Kanalizasyon / Rögar Sorunu", Durum.BIRIMDE, 0, 2, None),
            ("Su Kaçağı / Boru Patlağı", Durum.KAPATILDI, 15, 2, "Arıza Ekibi 1"),
            ("Kanalizasyon / Rögar Sorunu", Durum.KAPATILDI, 29, 1, "Kanal Ekibi"),
            ("Trafik Işığı Arızası", Durum.BIRIMDE, 1, 2, None),
            ("Yol Çizgisi", Durum.BIRIMDE, 3, 1, None),
            ("Trafik Işığı Arızası", Durum.KAPATILDI, 20, 3, "Sinyalizasyon Ekibi"),
            ("Çöp Toplama", Durum.ATANDI, 1, 2, "Çöp Toplama Ekibi 1"),
            ("Konteyner Hasarı", Durum.BIRIMDE, 2, 1, None),
            ("Çöp Toplama", Durum.KAPATILDI, 9, 1, "Çöp Toplama Ekibi 2"),
            ("Çöp Toplama", Durum.KAPATILDI, 36, 2, "Çöp Toplama Ekibi 1"),
            ("Park Hasarı / Oyun Grubu", Durum.BIRIMDE, 2, 1, None),
            ("Ağaç Budama / Devrilen Ağaç", Durum.COZULDU, 5, 2, "Ağaç Budama Ekibi"),
            ("Park Hasarı / Oyun Grubu", Durum.KAPATILDI, 22, 1, "Park Bakım Ekibi"),
            ("Yaralı / Hasta Hayvan", Durum.ATANDI, 0, 1, "Hayvan Bakım Ekibi"),
            ("Haşere / İlaçlama", Durum.BIRIMDE, 4, 3, None),
            ("Kaldırım / Yol İşgali", Durum.BIRIMDE, 2, 1, None),
            ("Kaçak Hafriyat / Moloz Dökümü", Durum.KAPATILDI, 14, 1, "Çevre Denetim Ekibi"),
            ("Çukur / Bozuk Yol", Durum.BIRIMDE, 0, 1, None),
        ]
        for sira, (kat_adi, durum, gun, sayi, ekip_adi) in enumerate(plan):
            kategori = Kategori.objects.get(kategori_adi=kat_adi)
            olusturma = simdi - timedelta(days=gun, hours=rnd.randint(1, 9), minutes=rnd.randint(0, 59))
            enlem = Decimal("37.7765") + Decimal(str(round(rnd.uniform(-0.035, 0.025), 6)))
            boylam = Decimal("29.0864") + Decimal(str(round(rnd.uniform(-0.03, 0.035), 6)))
            kayit = SorunKaydi.objects.create(
                kategori=kategori, birim=kategori.birim, enlem=enlem, boylam=boylam,
                adres=ADRESLER[sira % len(ADRESLER)], durum=Durum.ALINDI, bildirim_sayisi=sayi,
                aciliyet_puani=services.aciliyet_hesapla(kategori, sayi), olusturma_tarihi=olusturma,
            )
            renk = RENKLER[sira % len(RENKLER)]
            bildirenler = rnd.sample(vatandaslar, sayi)
            for i, v in enumerate(bildirenler):
                tarih = olusturma + timedelta(hours=i * 5)
                Bildirim.objects.create(
                    kayit=kayit, kullanici=v, aciklama=ACIKLAMALAR.get(kat_adi, f"{kat_adi} sorunu var."),
                    fotograf=ornek_foto(kat_adi, kayit.adres, renk), enlem=enlem, boylam=boylam, bildirim_tarihi=tarih,
                )
            self._hareket(kayit, bildirenler[0], "Bildirim oluşturuldu", "", Durum.ALINDI, olusturma)
            self._hareket(kayit, None, "Birime yönlendirildi", Durum.ALINDI, Durum.BIRIMDE, olusturma + timedelta(seconds=1),
                          kayit.birim.birim_adi)
            for i in range(1, sayi):
                self._hareket(kayit, None, "Mükerrer bildirim eklendi", "", "", olusturma + timedelta(hours=i * 5),
                              f"Bildirim sayısı {i} → {i + 1}")
            son = Durum.BIRIMDE
            yonetici = kayit.birim.yonetici
            if durum == Durum.BEKLEMEDE:
                self._hareket(kayit, yonetici, "Beklemeye aldı", son, Durum.BEKLEMEDE, olusturma + timedelta(hours=3),
                              "Müsait saha ekibi yok")
                son = Durum.BEKLEMEDE
            if ekip_adi:
                ekip = self.ekipler[ekip_adi]
                atama = olusturma + timedelta(hours=rnd.randint(2, 8))
                gorev = Gorev.objects.create(kayit=kayit, ekip=ekip, atayan=yonetici, atama_tarihi=atama)
                self._hareket(kayit, yonetici, f"Görev atadı ({ekip.ekip_adi})", son, Durum.ATANDI, atama)
                son = Durum.ATANDI
                if durum in (Durum.COZULDU, Durum.KAPATILDI):
                    bitis = atama + timedelta(hours=rnd.randint(6, 70))
                    gorev.gorev_durumu = GorevDurumu.TAMAMLANDI
                    gorev.tamamlanma_tarihi = bitis
                    gorev.cozum_notu = COZUM_NOTLARI.get(kat_adi, "Sorun giderildi.")
                    gorev.cozum_fotografi = ornek_foto("Çözüldü ✓", kat_adi, (80, 120, 90))
                    gorev.save()
                    sef = ekip.uyeler.first()
                    self._hareket(kayit, sef, "Görevi kapattı", Durum.ATANDI, Durum.COZULDU, bitis, gorev.cozum_notu)
                    son = Durum.COZULDU
                    for v in bildirenler:
                        if rnd.random() < 0.75:
                            puan = rnd.choice([3, 4, 4, 5, 5, 5])
                            Degerlendirme.objects.create(kayit=kayit, kullanici=v, puan=puan,
                                                         yorum="" if puan < 5 else "Hızlı çözüldü, teşekkürler.",
                                                         tarih=bitis + timedelta(hours=6))
                    if durum == Durum.KAPATILDI:
                        kapanis = bitis + timedelta(hours=rnd.randint(4, 30))
                        kayit.kapanis_tarihi = kapanis
                        self._hareket(kayit, yonetici, "Kaydı kapattı", Durum.COZULDU, Durum.KAPATILDI, kapanis)
                        son = Durum.KAPATILDI
                elif rnd.random() < 0.3:
                    gorev.gorev_durumu = GorevDurumu.DEVAM
                    gorev.save()
            kayit.durum = son
            kayit.save()
        # örnek bir yönlendirme (kaydı başka birime gönderme)
        kayit = SorunKaydi.objects.filter(kategori__kategori_adi="Park Hasarı / Oyun Grubu", durum=Durum.BIRIMDE).first()
        if kayit:
            fen = Birim.objects.get(birim_adi="Fen İşleri Müdürlüğü")
            self._hareket(kayit, fen.yonetici, "Kaydı reddetti, Park ve Bahçeler Müdürlüğü birimine yönlendirdi",
                          Durum.BIRIMDE, Durum.BIRIMDE, kayit.olusturma_tarihi + timedelta(hours=2),
                          "Fen İşleri Müdürlüğü: Sorun birimimizin görev alanında değil. Park alanının içinde kalıyor.")
        self._hareket(None, admin, "Kategori güncellendi", "", "", simdi - timedelta(days=1), "Çukur / Bozuk Yol")

    def _hareket(self, kayit, kullanici, islem, eski, yeni, tarih, aciklama=""):
        KayitHareketi.objects.create(kayit=kayit, kullanici=kullanici, islem_turu=islem[:120], eski_durum=eski,
                                     yeni_durum=yeni, aciklama=aciklama, tarih=tarih)
