"""İş kuralları. Ekranlar (views) yalnızca bu fonksiyonları çağırır.

Karar tabloları:
- Bildirim oluşturma: konum+fotoğraf zorunlu; 50 m içinde aynı kategoride açık kayıt varsa
  bildirim o kayda eklenir, yoksa yeni kayıt açılır. Her iki durumda takip numarası gönderilir.
- Birim değerlendirme: görev alanı dışında -> reddet/yönlendir; müsait ekip yok -> beklemeye al;
  müsait ekip var -> ekibe ata. Her durumda vatandaşa bilgi gider.
- Görev kapatma: çözüm fotoğrafı ve açıklama yoksa kapatılamaz; ikisi de varsa kayıt Çözüldü olur
  ve vatandaşa bildirim gider.
"""
import hashlib
import hmac
import math
import re
import secrets
from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from .models import (
    ACIK_DURUMLAR,
    Bildirim,
    Degerlendirme,
    DogrulamaKodu,
    Durum,
    GidenMesaj,
    Gorev,
    GorevDurumu,
    KayitHareketi,
    Kategori,
    RiskDuzeyi,
    SahaEkibi,
    SistemAyarlari,
    SorunKaydi,
)


class IsKuraliHatasi(Exception):
    """Kullanıcıya gösterilecek, iş kuralından doğan hata."""


# ---------------------------------------------------------------- yardımcılar

def turkce_kucuk(metin):
    return (metin or "").replace("I", "ı").replace("İ", "i").lower()


def mesafe_m(enlem1, boylam1, enlem2, boylam2):
    """İki nokta arasındaki mesafe (metre), haversine formülü."""
    r = 6371000.0
    f1, f2 = math.radians(float(enlem1)), math.radians(float(enlem2))
    df = f2 - f1
    dl = math.radians(float(boylam2) - float(boylam1))
    a = math.sin(df / 2) ** 2 + math.cos(f1) * math.cos(f2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def durum_etiketi(kod):
    return Durum(kod).label if kod in Durum.values else (kod or "—")


def hareket_ekle(kayit, kullanici, islem_turu, eski="", yeni="", aciklama=""):
    return KayitHareketi.objects.create(
        kayit=kayit,
        kullanici=kullanici,
        islem_turu=islem_turu[:120],
        eski_durum=eski or "",
        yeni_durum=yeni or "",
        aciklama=(aciklama or "")[:500],
    )


def mesaj_gonder(kanal, alici, metin):
    """SMS/e-posta servisi. Sağlayıcı bağlanana kadar mesaj yalnızca kaydedilir."""
    return GidenMesaj.objects.create(kanal=kanal, alici=alici, metin=metin[:500])


def vatandaslara_bildir(kayit, metin, ayar=None):
    """Kayda bildirim yapan her vatandaşa (ayarlara göre) SMS ve/veya e-posta gönderir."""
    ayar = ayar or SistemAyarlari.yukle()
    gorulen = set()
    for b in kayit.bildirimler.select_related("kullanici"):
        k = b.kullanici
        if k.pk in gorulen:
            continue
        gorulen.add(k.pk)
        if ayar.sms_gonder and k.telefon:
            mesaj_gonder("sms", k.telefon, metin)
        if ayar.eposta_gonder and k.email:
            mesaj_gonder("eposta", k.email, metin)


# ---------------------------------------------------------------- kurallar

def kategori_oner(metin):
    """Açıklamadaki kelimeleri kategorilerin anahtar kelimeleriyle karşılaştırır."""
    metin = turkce_kucuk(metin)
    if not metin.strip():
        return None
    en_iyi, en_iyi_puan = None, 0
    for kategori in Kategori.objects.filter(aktif=True).select_related("birim"):
        puan = 0
        for kelime in kategori.kelime_listesi():
            kelime = turkce_kucuk(kelime)
            # kelime başında eşleşme: "çukurlar" -> "çukur" eşleşir, "sandalye" -> "dal" eşleşmez
            if kelime and re.search(r"(?<![a-zçğıöşüâî])" + re.escape(kelime), metin):
                puan += 1 + len(kelime) / 100  # uzun ifadeler eşitlikte öne geçsin
        if puan > en_iyi_puan:
            en_iyi, en_iyi_puan = kategori, puan
    return en_iyi


def benzer_kayit_bul(kategori, enlem, boylam, ayar=None):
    """Mesafe sınırı içinde, aynı kategoride, açık durumdaki en yakın kaydı bulur.

    Zaman sınırı yoktur: açık olduğu sürece eski kayıtlar da birleştirmeye dahildir.
    """
    ayar = ayar or SistemAyarlari.yukle()
    sinir = ayar.mukerrer_mesafe_m
    # önce kaba bir kutu ile daralt (1 derece enlem ~ 111 km)
    derece = Decimal(str(sinir / 111000 * 1.5 + 0.0001))
    enlem, boylam = Decimal(str(enlem)), Decimal(str(boylam))
    adaylar = SorunKaydi.objects.filter(
        kategori=kategori,
        durum__in=ACIK_DURUMLAR,
        enlem__range=(enlem - derece, enlem + derece),
        boylam__range=(boylam - derece * 2, boylam + derece * 2),
    )
    en_yakin, en_yakin_m = None, None
    for kayit in adaylar:
        m = mesafe_m(enlem, boylam, kayit.enlem, kayit.boylam)
        if m <= sinir and (en_yakin_m is None or m < en_yakin_m):
            en_yakin, en_yakin_m = kayit, m
    return en_yakin


def aciliyet_hesapla(kategori, bildirim_sayisi, ayar=None):
    """Aciliyet (0-100) = kategori önemi (en fazla 50) + bildirim sayısı (en fazla 50)."""
    ayar = ayar or SistemAyarlari.yukle()
    if kategori.risk_duzeyi == RiskDuzeyi.YUKSEK:
        kategori_puani = ayar.yuksek_risk_puani
    else:
        kategori_puani = ayar.normal_risk_puani
    kategori_puani = min(kategori_puani, SistemAyarlari.KATEGORI_MAKS)
    bildirim_puani = min(bildirim_sayisi * ayar.bildirim_basina_puan, SistemAyarlari.BILDIRIM_MAKS)
    return Decimal(kategori_puani + bildirim_puani)


def tum_aciliyetleri_guncelle():
    ayar = SistemAyarlari.yukle()
    for kayit in SorunKaydi.objects.select_related("kategori"):
        yeni = aciliyet_hesapla(kayit.kategori, kayit.bildirim_sayisi, ayar)
        if yeni != kayit.aciliyet_puani:
            kayit.aciliyet_puani = yeni
            kayit.save(update_fields=["aciliyet_puani"])


@transaction.atomic
def bildirim_olustur(kullanici, kategori, enlem, boylam, adres, aciklama, fotograf, ek_fotograflar=()):
    """Vatandaş bildirimi. 1 fotoğraf zorunlu, en fazla 2 ek fotoğraf. Dönüş: (kayit, yeni_kayit_mi)."""
    if not fotograf:
        raise IsKuraliHatasi("En az bir fotoğraf eklemelisiniz.")
    ekler = [f for f in ek_fotograflar if f][:2]
    if enlem in (None, "") or boylam in (None, ""):
        raise IsKuraliHatasi("Lütfen sorunun konumunu haritada işaretleyin.")
    if not (aciklama or "").strip():
        raise IsKuraliHatasi("Lütfen sorunu kısaca açıklayın.")

    ayar = SistemAyarlari.yukle()
    simdi = timezone.now()
    kayit = benzer_kayit_bul(kategori, enlem, boylam, ayar)
    yeni = kayit is None
    if yeni:
        kayit = SorunKaydi.objects.create(
            kategori=kategori,
            birim=kategori.birim,
            enlem=enlem,
            boylam=boylam,
            adres=adres[:255],
            durum=Durum.ALINDI,
            bildirim_sayisi=1,
            aciliyet_puani=aciliyet_hesapla(kategori, 1, ayar),
            olusturma_tarihi=simdi,
        )
        hareket_ekle(kayit, kullanici, "Bildirim oluşturuldu", "", Durum.ALINDI)
        kayit.durum = Durum.BIRIMDE
        kayit.save(update_fields=["durum"])
        hareket_ekle(kayit, None, "Birime yönlendirildi", Durum.ALINDI, Durum.BIRIMDE, kayit.birim.birim_adi)
    else:
        eski_sayi = kayit.bildirim_sayisi
        kayit.bildirim_sayisi = eski_sayi + 1
        kayit.aciliyet_puani = aciliyet_hesapla(kayit.kategori, kayit.bildirim_sayisi, ayar)
        kayit.save(update_fields=["bildirim_sayisi", "aciliyet_puani"])
        hareket_ekle(
            kayit, None, "Mükerrer bildirim eklendi", "", "",
            f"Bildirim sayısı {eski_sayi} → {kayit.bildirim_sayisi}",
        )

    Bildirim.objects.create(
        kayit=kayit,
        kullanici=kullanici,
        aciklama=aciklama.strip()[:1000],
        fotograf=fotograf,
        fotograf2=ekler[0] if len(ekler) > 0 else "",
        fotograf3=ekler[1] if len(ekler) > 1 else "",
        enlem=enlem,
        boylam=boylam,
        bildirim_tarihi=simdi,
    )

    metin = f"Bildiriminiz alındı. Takip numaranız #{kayit.pk}. Durum değiştikçe bilgi verilecektir."
    if not yeni:
        metin = (
            f"Bildiriminiz #{kayit.pk} numaralı mevcut kayda eklendi "
            f"(bildirim sayısı {kayit.bildirim_sayisi}). Durum değiştikçe bilgi verilecektir."
        )
    k = kullanici
    if ayar.sms_gonder and k.telefon:
        mesaj_gonder("sms", k.telefon, metin)
    if ayar.eposta_gonder and k.email:
        mesaj_gonder("eposta", k.email, metin)
    return kayit, yeni


def _birim_yetkisi(kayit, yonetici):
    if yonetici.rol != "sistem_yoneticisi" and kayit.birim_id != yonetici.birim_id:
        raise IsKuraliHatasi("Bu kayıt sizin biriminize ait değil.")


def musait_ekipler(birim):
    """Elinde iş olmayan, izinli olmayan ekipler (özet kartlarındaki 'müsait ekip' sayısı için)."""
    return [e for e in SahaEkibi.objects.filter(birim=birim, aktif=True) if e.anlik_durum == "musait"]


def atanabilir_ekipler(birim):
    """İş atanabilecek ekipler: aktif ve izinli olmayan (müsaitlik_durumu açık) ekipler.

    Elinde iş olan (Görevde) ekibe de yeni iş atanabilir; işler ekibin listesinde aciliyete göre sıralanır.
    """
    return list(SahaEkibi.objects.filter(birim=birim, aktif=True, musaitlik_durumu=True))


@transaction.atomic
def ekip_ata(kayit, ekip, yonetici):
    _birim_yetkisi(kayit, yonetici)
    if kayit.durum not in (Durum.BIRIMDE, Durum.BEKLEMEDE, Durum.ALINDI):
        raise IsKuraliHatasi("Bu kayda şu an görev atanamaz.")
    if ekip.birim_id != kayit.birim_id:
        raise IsKuraliHatasi("Seçilen ekip bu birime bağlı değil.")
    if not (ekip.aktif and ekip.musaitlik_durumu):
        raise IsKuraliHatasi(f"{ekip.ekip_adi} izinli olduğu için görev atanamaz.")
    Gorev.objects.create(kayit=kayit, ekip=ekip, atayan=yonetici)
    eski = kayit.durum
    kayit.durum = Durum.ATANDI
    kayit.save(update_fields=["durum"])
    hareket_ekle(kayit, yonetici, f"Görev atadı ({ekip.ekip_adi})", eski, Durum.ATANDI)
    vatandaslara_bildir(kayit, f"#{kayit.pk} numaralı bildiriminiz için saha ekibi görevlendirildi.")


@transaction.atomic
def beklemeye_al(kayit, yonetici):
    _birim_yetkisi(kayit, yonetici)
    if kayit.durum not in (Durum.BIRIMDE, Durum.ALINDI):
        raise IsKuraliHatasi("Bu kayıt beklemeye alınamaz.")
    eski = kayit.durum
    kayit.durum = Durum.BEKLEMEDE
    kayit.save(update_fields=["durum"])
    hareket_ekle(kayit, yonetici, "Beklemeye aldı", eski, Durum.BEKLEMEDE, "Müsait saha ekibi yok")
    vatandaslara_bildir(kayit, f"#{kayit.pk} numaralı bildiriminiz kabul edildi, saha ekibi sırası bekleniyor.")


RED_NEDENLERI = {
    "alan_disi": "Sorun birimimizin görev alanında değil",
    "gercek_degil": "Bildirim gerçek bir sorun içermiyor",
    "cozulmus": "Sorun daha önce çözülmüş",
}


@transaction.atomic
def reddet(kayit, yonetici, neden, aciklama="", yeni_birim=None):
    """Görev alanı dışındaysa doğru birime yönlendirir; diğer nedenlerde kaydı kapatır."""
    _birim_yetkisi(kayit, yonetici)
    if not kayit.acik_mi or kayit.durum == Durum.ATANDI:
        raise IsKuraliHatasi("Bu kayıt reddedilemez.")
    if neden not in RED_NEDENLERI:
        raise IsKuraliHatasi("Lütfen bir red nedeni seçin.")
    eski = kayit.durum
    gerekce = RED_NEDENLERI[neden] + (f". {aciklama.strip()}" if aciklama.strip() else "")
    if neden == "alan_disi":
        if yeni_birim is None or yeni_birim.pk == kayit.birim_id:
            raise IsKuraliHatasi("Lütfen kaydın yönlendirileceği doğru birimi seçin.")
        eski_birim = kayit.birim
        kayit.birim = yeni_birim
        kayit.durum = Durum.BIRIMDE
        kayit.save(update_fields=["birim", "durum"])
        hareket_ekle(
            kayit, yonetici, f"Kaydı reddetti, {yeni_birim.birim_adi} birimine yönlendirdi",
            eski, Durum.BIRIMDE, f"{eski_birim.birim_adi}: {gerekce}",
        )
        vatandaslara_bildir(
            kayit, f"#{kayit.pk} numaralı bildiriminiz ilgili birime ({yeni_birim.birim_adi}) yönlendirildi."
        )
    else:
        kayit.durum = Durum.KAPATILDI
        kayit.kapanis_tarihi = timezone.now()
        kayit.save(update_fields=["durum", "kapanis_tarihi"])
        hareket_ekle(kayit, yonetici, "Kaydı reddetti", eski, Durum.KAPATILDI, gerekce)
        vatandaslara_bildir(kayit, f"#{kayit.pk} numaralı bildiriminiz kapatıldı. Gerekçe: {gerekce}")


@transaction.atomic
def gorev_guncelle(gorev, personel, tamamen_giderildi, cozum_fotografi=None, cozum_notu=""):
    """Saha ekibi ekranı. Görev kapatma karar tablosunu uygular."""
    if personel.ekip_id != gorev.ekip_id:
        raise IsKuraliHatasi("Bu görev sizin ekibinize ait değil.")
    if gorev.gorev_durumu == GorevDurumu.TAMAMLANDI:
        raise IsKuraliHatasi("Bu görev zaten kapatılmış.")
    cozum_notu = (cozum_notu or "").strip()[:500]
    if tamamen_giderildi:
        # önce doğrula, sonra değiştir (hata durumunda görev nesnesi değişmeden kalsın)
        if not (cozum_fotografi or gorev.cozum_fotografi):
            raise IsKuraliHatasi("İşi kapatmak için çözüm fotoğrafı yüklemelisiniz.")
        if not cozum_notu:
            raise IsKuraliHatasi("İşi kapatmak için yapılan işlemi kısaca yazmalısınız.")
    if cozum_fotografi:
        gorev.cozum_fotografi = cozum_fotografi
    if cozum_notu:
        gorev.cozum_notu = cozum_notu

    if not tamamen_giderildi:
        gorev.gorev_durumu = GorevDurumu.DEVAM
        gorev.save()
        hareket_ekle(gorev.kayit, personel, "Göreve devam ediliyor", "", "", cozum_notu)
        return gorev

    gorev.gorev_durumu = GorevDurumu.TAMAMLANDI
    gorev.tamamlanma_tarihi = timezone.now()
    gorev.save()
    kayit = gorev.kayit
    eski = kayit.durum
    kayit.durum = Durum.COZULDU
    kayit.save(update_fields=["durum"])
    hareket_ekle(kayit, personel, "Görevi kapattı", eski, Durum.COZULDU, gorev.cozum_notu)
    vatandaslara_bildir(
        kayit,
        f"#{kayit.pk} numaralı bildiriminizdeki sorun çözüldü. Hizmeti sistem üzerinden puanlayabilirsiniz.",
    )
    return gorev


@transaction.atomic
def kaydi_kapat(kayit, kullanici, aciklama=""):
    """Çözülen işin sistemde kapatılması (birim yöneticisi)."""
    _birim_yetkisi(kayit, kullanici)
    if kayit.durum != Durum.COZULDU:
        raise IsKuraliHatasi("Yalnızca çözülmüş kayıtlar kapatılabilir.")
    kayit.durum = Durum.KAPATILDI
    kayit.kapanis_tarihi = timezone.now()
    kayit.save(update_fields=["durum", "kapanis_tarihi"])
    hareket_ekle(kayit, kullanici, "Kaydı kapattı", Durum.COZULDU, Durum.KAPATILDI, aciklama)


@transaction.atomic
def degerlendir(kayit, vatandas, puan, yorum=""):
    if kayit.durum not in (Durum.COZULDU, Durum.KAPATILDI):
        raise IsKuraliHatasi("Hizmeti sorun çözüldükten sonra puanlayabilirsiniz.")
    if not kayit.bildirimler.filter(kullanici=vatandas).exists():
        raise IsKuraliHatasi("Yalnızca kendi bildirimlerinizi puanlayabilirsiniz.")
    try:
        puan = int(puan)
    except (TypeError, ValueError):
        puan = 0
    if not 1 <= puan <= 5:
        raise IsKuraliHatasi("Lütfen 1 ile 5 arasında puan verin.")
    if Degerlendirme.objects.filter(kayit=kayit, kullanici=vatandas).exists():
        raise IsKuraliHatasi("Bu kaydı zaten puanladınız.")
    Degerlendirme.objects.create(kayit=kayit, kullanici=vatandas, puan=puan, yorum=(yorum or "").strip()[:500])
    hareket_ekle(kayit, vatandas, "Hizmeti puanladı", "", "", f"{puan}/5")


# ---------------------------------------------------------------- giriş kodu

KOD_GECERLILIK = timedelta(minutes=3)
KOD_MAKS_DENEME = 5
SAATLIK_KOD_SINIRI = 5


def iletisim_normalize(deger):
    """Telefonu 05XXXXXXXXX biçimine, e-postayı küçük harfe çevirir. Geçersizse None."""
    deger = (deger or "").strip()
    if "@" in deger:
        deger = deger.lower()
        return deger if re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", deger) else None
    rakam = re.sub(r"\D", "", deger)
    if rakam.startswith("90") and len(rakam) == 12:
        rakam = rakam[2:]
    if len(rakam) == 10 and rakam.startswith("5"):
        rakam = "0" + rakam
    return rakam if re.fullmatch(r"05\d{9}", rakam) else None


def _ozet(iletisim, kod):
    return hmac.new(settings.SECRET_KEY.encode(), f"{iletisim}:{kod}".encode(), hashlib.sha256).hexdigest()


def maskele(iletisim):
    if "@" in iletisim:
        ad, alan = iletisim.split("@", 1)
        return ad[:2] + "***@" + alan
    return f"{iletisim[:4]} *** ** {iletisim[-2:]}"


def kod_gonder(iletisim):
    son_saat = DogrulamaKodu.objects.filter(iletisim=iletisim, olusturma__gte=timezone.now() - timedelta(hours=1))
    if son_saat.count() >= SAATLIK_KOD_SINIRI:
        raise IsKuraliHatasi("Çok fazla kod istendi. Lütfen bir saat sonra tekrar deneyin.")
    DogrulamaKodu.objects.filter(iletisim=iletisim, kullanildi=False).update(kullanildi=True)
    kod = f"{secrets.randbelow(1000000):06d}"
    DogrulamaKodu.objects.create(iletisim=iletisim, kod_ozeti=_ozet(iletisim, kod))
    kanal = "eposta" if "@" in iletisim else "sms"
    mesaj_gonder(kanal, iletisim, f"Kent Sorun Bildirim doğrulama kodunuz: {kod}. Kod 3 dakika geçerlidir.")
    return kod


def kod_dogrula(iletisim, kod):
    kayit = (
        DogrulamaKodu.objects.filter(iletisim=iletisim, kullanildi=False).order_by("-olusturma").first()
    )
    if kayit is None or timezone.now() - kayit.olusturma > KOD_GECERLILIK:
        raise IsKuraliHatasi("Kodun süresi doldu. Lütfen yeni kod isteyin.")
    if kayit.deneme >= KOD_MAKS_DENEME:
        raise IsKuraliHatasi("Çok fazla hatalı deneme. Lütfen yeni kod isteyin.")
    kod = re.sub(r"\D", "", kod or "")
    if not hmac.compare_digest(kayit.kod_ozeti, _ozet(iletisim, kod)):
        kayit.deneme += 1
        kayit.save(update_fields=["deneme"])
        raise IsKuraliHatasi("Kod hatalı. Lütfen tekrar deneyin.")
    kayit.kullanildi = True
    kayit.save(update_fields=["kullanildi"])
    return True


def kod_kalan_saniye(iletisim):
    kayit = DogrulamaKodu.objects.filter(iletisim=iletisim, kullanildi=False).order_by("-olusturma").first()
    if kayit is None:
        return 0
    kalan = (kayit.olusturma + KOD_GECERLILIK - timezone.now()).total_seconds()
    return max(0, int(kalan))
