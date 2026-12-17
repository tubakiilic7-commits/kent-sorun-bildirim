"""Veri modeli: raporun ER diyagramındaki 9 tabloya karşılık gelir.

Rapor tablolarına ek olarak giriş ve bildirim servisleri için üç yardımcı tablo vardır:
DogrulamaKodu (SMS/e-posta giriş kodu), GidenMesaj (gönderilen SMS/e-posta kayıtları)
ve SistemAyarlari (aciliyet puanı, SLA ve mükerrer kontrol kuralları).
"""
from django.contrib.auth.models import AbstractUser
from django.db import models
from django.utils import timezone


class Rol(models.TextChoices):
    VATANDAS = "vatandas", "Vatandaş"
    BIRIM_YONETICISI = "birim_yoneticisi", "Birim Yöneticisi"
    SAHA_PERSONELI = "saha_personeli", "Saha Ekibi"
    SISTEM_YONETICISI = "sistem_yoneticisi", "Sistem Yöneticisi"


class Durum(models.TextChoices):
    ALINDI = "alindi", "Alındı"
    BIRIMDE = "birimde", "Birimde"
    BEKLEMEDE = "beklemede", "Beklemede"
    ATANDI = "atandi", "Atandı"
    COZULDU = "cozuldu", "Çözüldü"
    KAPATILDI = "kapatildi", "Kapatıldı"


ACIK_DURUMLAR = [Durum.ALINDI, Durum.BIRIMDE, Durum.BEKLEMEDE, Durum.ATANDI]


class RiskDuzeyi(models.TextChoices):
    YUKSEK = "yuksek", "Yüksek"
    NORMAL = "normal", "Normal"


class GorevDurumu(models.TextChoices):
    ATANDI = "atandi", "Atandı"
    DEVAM = "devam", "Devam Ediyor"
    TAMAMLANDI = "tamamlandi", "Tamamlandı"


class Birim(models.Model):
    birim_adi = models.CharField("Birim adı", max_length=100, unique=True)
    telefon = models.CharField("Telefon", max_length=15, blank=True)
    eposta = models.EmailField("E-posta", max_length=100, blank=True)

    class Meta:
        verbose_name = "Birim"
        verbose_name_plural = "Birimler"
        ordering = ["birim_adi"]

    def __str__(self):
        return self.birim_adi

    @property
    def yonetici(self):
        return self.kullanicilar.filter(rol=Rol.BIRIM_YONETICISI, is_active=True).first()


class Kategori(models.Model):
    birim = models.ForeignKey(Birim, on_delete=models.PROTECT, related_name="kategoriler", verbose_name="Sorumlu birim")
    kategori_adi = models.CharField("Kategori adı", max_length=100, unique=True)
    aciklama = models.CharField("Açıklama", max_length=255, blank=True)
    risk_duzeyi = models.CharField("Risk düzeyi", max_length=10, choices=RiskDuzeyi.choices, default=RiskDuzeyi.NORMAL)
    anahtar_kelimeler = models.CharField(
        "Anahtar kelimeler", max_length=500, blank=True, help_text="Virgülle ayırın: çukur, asfalt, yol"
    )
    aktif = models.BooleanField("Aktif", default=True)

    class Meta:
        verbose_name = "Kategori"
        verbose_name_plural = "Kategoriler"
        ordering = ["kategori_adi"]

    def __str__(self):
        return self.kategori_adi

    def kelime_listesi(self):
        return [k.strip() for k in self.anahtar_kelimeler.split(",") if k.strip()]


class SahaEkibi(models.Model):
    birim = models.ForeignKey(Birim, on_delete=models.PROTECT, related_name="ekipler", verbose_name="Bağlı birim")
    ekip_adi = models.CharField("Ekip adı", max_length=100)
    arac_plakasi = models.CharField("Araç plakası", max_length=15, blank=True)
    musaitlik_durumu = models.BooleanField(
        "Görev alabilir", default=True, help_text="İşaret kaldırılırsa ekip izinli sayılır ve görev atanamaz."
    )
    aktif = models.BooleanField("Aktif", default=True)

    class Meta:
        verbose_name = "Saha ekibi"
        verbose_name_plural = "Saha ekipleri"
        ordering = ["birim__birim_adi", "ekip_adi"]

    def __str__(self):
        return self.ekip_adi

    def aktif_gorev(self):
        return (
            self.gorevler.exclude(gorev_durumu=GorevDurumu.TAMAMLANDI)
            .select_related("kayit", "kayit__kategori")
            .order_by("-kayit__aciliyet_puani")
            .first()
        )

    @property
    def anlik_durum(self):
        """Müsait / Görevde / İzinli (ekran rozetleri için)."""
        if not self.musaitlik_durumu or not self.aktif:
            return "izinli"
        if self.gorevler.exclude(gorev_durumu=GorevDurumu.TAMAMLANDI).exists():
            return "gorevde"
        return "musait"


class Kullanici(AbstractUser):
    """Raporun Kullanıcı tablosu. Ad, soyad, e-posta Django'nun hazır alanlarıdır."""

    rol = models.CharField("Rol", max_length=20, choices=Rol.choices, default=Rol.VATANDAS)
    birim = models.ForeignKey(
        Birim, on_delete=models.SET_NULL, null=True, blank=True, related_name="kullanicilar", verbose_name="Birim"
    )
    ekip = models.ForeignKey(
        SahaEkibi, on_delete=models.SET_NULL, null=True, blank=True, related_name="uyeler", verbose_name="Ekip"
    )
    telefon = models.CharField("Telefon", max_length=15, blank=True)
    ekip_sefi = models.BooleanField("Ekip şefi", default=False)

    class Meta:
        verbose_name = "Kullanıcı"
        verbose_name_plural = "Kullanıcılar"

    def __str__(self):
        return self.get_full_name() or self.username

    @property
    def kayit_tarihi(self):
        return self.date_joined

    @property
    def iletisim(self):
        return self.telefon or self.email


class SorunKaydi(models.Model):
    kategori = models.ForeignKey(Kategori, on_delete=models.PROTECT, related_name="kayitlar")
    birim = models.ForeignKey(Birim, on_delete=models.PROTECT, related_name="kayitlar")
    enlem = models.DecimalField(max_digits=9, decimal_places=6)
    boylam = models.DecimalField(max_digits=9, decimal_places=6)
    adres = models.CharField(max_length=255, blank=True)
    durum = models.CharField(max_length=20, choices=Durum.choices, default=Durum.ALINDI)
    aciliyet_puani = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    bildirim_sayisi = models.PositiveIntegerField(default=1)
    olusturma_tarihi = models.DateTimeField(default=timezone.now)
    kapanis_tarihi = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "Sorun kaydı"
        verbose_name_plural = "Sorun kayıtları"
        ordering = ["-aciliyet_puani", "-olusturma_tarihi"]

    def __str__(self):
        return f"#{self.pk} {self.kategori}"

    @property
    def acik_mi(self):
        return self.durum in ACIK_DURUMLAR

    @property
    def aciliyet_sinifi(self):
        p = float(self.aciliyet_puani)
        if p >= 75:
            return "cok-acil"
        if p >= 50:
            return "acil"
        return "normal"

    @property
    def ilk_bildirim(self):
        return self.bildirimler.order_by("bildirim_tarihi").first()

    @property
    def son_gorev(self):
        return self.gorevler.order_by("-atama_tarihi").first()

    def sla_saati(self, ayar=None):
        ayar = ayar or SistemAyarlari.yukle()
        sinif = self.aciliyet_sinifi
        if sinif == "cok-acil":
            return ayar.sla_cok_acil_saat
        if sinif == "acil":
            return ayar.sla_acil_saat
        return ayar.sla_normal_saat

    @property
    def cozum_tarihi(self):
        """Saha ekibinin işi bitirdiği an (yoksa kapanış anı)."""
        # .all() önceden yüklenmiş (prefetch) görevleri kullanır, raporlarda ek sorgu yapmaz
        tarihler = [
            g.tamamlanma_tarihi
            for g in self.gorevler.all()
            if g.gorev_durumu == GorevDurumu.TAMAMLANDI and g.tamamlanma_tarihi
        ]
        return max(tarihler) if tarihler else self.kapanis_tarihi

    def gecen_saat(self):
        bitis = None
        if self.durum in (Durum.COZULDU, Durum.KAPATILDI):
            bitis = self.cozum_tarihi
        bitis = bitis or timezone.now()
        return (bitis - self.olusturma_tarihi).total_seconds() / 3600

    def sure_asti_mi(self, ayar=None):
        return self.gecen_saat() > self.sla_saati(ayar)


class Bildirim(models.Model):
    kayit = models.ForeignKey(SorunKaydi, on_delete=models.CASCADE, related_name="bildirimler")
    kullanici = models.ForeignKey(Kullanici, on_delete=models.PROTECT, related_name="bildirimler")
    aciklama = models.CharField(max_length=1000)
    fotograf = models.ImageField(upload_to="bildirim/%Y/%m/")  # 1. fotoğraf (zorunlu)
    fotograf2 = models.ImageField(upload_to="bildirim/%Y/%m/", blank=True)  # isteğe bağlı
    fotograf3 = models.ImageField(upload_to="bildirim/%Y/%m/", blank=True)  # isteğe bağlı
    enlem = models.DecimalField(max_digits=9, decimal_places=6)
    boylam = models.DecimalField(max_digits=9, decimal_places=6)
    bildirim_tarihi = models.DateTimeField(default=timezone.now)

    @property
    def fotograflar(self):
        """Yüklenmiş fotoğrafların listesi (1 ile 3 arası)."""
        return [f for f in (self.fotograf, self.fotograf2, self.fotograf3) if f]

    class Meta:
        verbose_name = "Bildirim"
        verbose_name_plural = "Bildirimler"
        ordering = ["-bildirim_tarihi"]


class Gorev(models.Model):
    kayit = models.ForeignKey(SorunKaydi, on_delete=models.CASCADE, related_name="gorevler")
    ekip = models.ForeignKey(SahaEkibi, on_delete=models.PROTECT, related_name="gorevler")
    atayan = models.ForeignKey(Kullanici, on_delete=models.PROTECT, related_name="atadigi_gorevler")
    atama_tarihi = models.DateTimeField(default=timezone.now)
    gorev_durumu = models.CharField(max_length=20, choices=GorevDurumu.choices, default=GorevDurumu.ATANDI)
    cozum_fotografi = models.ImageField(upload_to="cozum/%Y/%m/", blank=True)
    cozum_notu = models.CharField(max_length=500, blank=True)
    tamamlanma_tarihi = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "Görev"
        verbose_name_plural = "Görevler"
        ordering = ["-atama_tarihi"]


class Degerlendirme(models.Model):
    kayit = models.ForeignKey(SorunKaydi, on_delete=models.CASCADE, related_name="degerlendirmeler")
    kullanici = models.ForeignKey(Kullanici, on_delete=models.CASCADE, related_name="degerlendirmeler")
    puan = models.PositiveSmallIntegerField()
    yorum = models.CharField(max_length=500, blank=True)
    tarih = models.DateTimeField(default=timezone.now)

    class Meta:
        verbose_name = "Değerlendirme"
        verbose_name_plural = "Değerlendirmeler"
        constraints = [models.UniqueConstraint(fields=["kayit", "kullanici"], name="kayit_basina_tek_puan")]


class KayitHareketi(models.Model):
    """İşlem kayıtları: kim, ne zaman, hangi işlemi yaptı. Silinmez, değiştirilmez."""

    kayit = models.ForeignKey(SorunKaydi, on_delete=models.CASCADE, null=True, blank=True, related_name="hareketler")
    kullanici = models.ForeignKey(Kullanici, on_delete=models.SET_NULL, null=True, blank=True, related_name="hareketler")
    islem_turu = models.CharField(max_length=120)
    eski_durum = models.CharField(max_length=20, blank=True)
    yeni_durum = models.CharField(max_length=20, blank=True)
    aciklama = models.CharField(max_length=500, blank=True)
    tarih = models.DateTimeField(default=timezone.now)

    class Meta:
        verbose_name = "Kayıt hareketi"
        verbose_name_plural = "İşlem kayıtları"
        ordering = ["-tarih", "-id"]


class DogrulamaKodu(models.Model):
    iletisim = models.CharField(max_length=100, db_index=True)
    kod_ozeti = models.CharField(max_length=128)
    olusturma = models.DateTimeField(default=timezone.now)
    deneme = models.PositiveSmallIntegerField(default=0)
    kullanildi = models.BooleanField(default=False)


class GidenMesaj(models.Model):
    """SMS/e-posta servisi. Gerçek sağlayıcı bağlanana kadar mesajlar burada saklanır."""

    kanal = models.CharField(max_length=10, choices=[("sms", "SMS"), ("eposta", "E-posta")])
    alici = models.CharField(max_length=100)
    metin = models.CharField(max_length=500)
    tarih = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-tarih", "-id"]


class SistemAyarlari(models.Model):
    """Ayarlar ekranı. Tek satırlık tablo.

    Aciliyet puanı (0-100) = kategori puanı (en fazla 50) + bildirim puanı (en fazla 50).
    """

    yuksek_risk_puani = models.PositiveSmallIntegerField("Yüksek riskli kategori", default=50)
    normal_risk_puani = models.PositiveSmallIntegerField("Diğer kategoriler", default=20)
    bildirim_basina_puan = models.PositiveSmallIntegerField("Her bildirim için", default=10)
    sla_cok_acil_saat = models.PositiveSmallIntegerField("Çok acil (75+) çözüm süresi (saat)", default=24)
    sla_acil_saat = models.PositiveSmallIntegerField("Acil (50-74) çözüm süresi (saat)", default=48)
    sla_normal_saat = models.PositiveSmallIntegerField("Normal (<50) çözüm süresi (saat)", default=72)
    mukerrer_mesafe_m = models.PositiveSmallIntegerField("Aynı sorun sayılacak mesafe (metre)", default=50)
    sms_gonder = models.BooleanField("Durum değişince vatandaşa SMS gönder", default=True)
    eposta_gonder = models.BooleanField("Durum değişince vatandaşa e-posta gönder", default=True)
    sure_asimi_bildir = models.BooleanField("Süresi aşan kayıtları birim yöneticisine bildir", default=True)

    KATEGORI_MAKS = 50
    BILDIRIM_MAKS = 50

    @classmethod
    def yukle(cls):
        ayar, _ = cls.objects.get_or_create(pk=1)
        return ayar
