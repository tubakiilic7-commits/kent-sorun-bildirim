import uuid
from io import BytesIO

from django import forms
from django.conf import settings
from django.core.files.base import ContentFile
from PIL import Image, ImageOps, UnidentifiedImageError

from .models import Birim, Kategori, Kullanici, Rol, SahaEkibi, SistemAyarlari


def fotograf_isle(dosya):
    """Fotoğrafı doğrular, boyutunu küçültür ve JPEG olarak yeniden kaydeder.

    Yeniden kaydetme, fotoğrafın içindeki konum (EXIF) bilgilerini de siler (KVKK).
    """
    if not dosya:
        return None
    if dosya.size > settings.FOTOGRAF_MAKS_BOYUT:
        raise forms.ValidationError("Fotoğraf en fazla 6 MB olabilir.")
    try:
        resim = Image.open(dosya)
        resim = ImageOps.exif_transpose(resim)
        resim.load()
    except (UnidentifiedImageError, OSError, ValueError):
        raise forms.ValidationError("Lütfen geçerli bir fotoğraf (JPG veya PNG) yükleyin.")
    resim = resim.convert("RGB")
    resim.thumbnail((1600, 1600))
    tampon = BytesIO()
    resim.save(tampon, "JPEG", quality=85)
    return ContentFile(tampon.getvalue(), name=f"{uuid.uuid4().hex}.jpg")


class VatandasGirisForm(forms.Form):
    ad = forms.CharField(max_length=50)
    soyad = forms.CharField(max_length=50)
    iletisim = forms.CharField(max_length=100)
    kvkk = forms.BooleanField(error_messages={"required": "Devam etmek için aydınlatma metnini onaylamalısınız."})

    def clean_iletisim(self):
        from .services import iletisim_normalize

        deger = iletisim_normalize(self.cleaned_data["iletisim"])
        if not deger:
            raise forms.ValidationError("Geçerli bir cep telefonu (05XX XXX XX XX) veya e-posta adresi girin.")
        return deger


class BildirimForm(forms.Form):
    enlem = forms.DecimalField(max_digits=9, decimal_places=6, error_messages={"required": "Lütfen haritada konum seçin."})
    boylam = forms.DecimalField(max_digits=9, decimal_places=6, error_messages={"required": "Lütfen haritada konum seçin."})
    adres = forms.CharField(max_length=255, required=False)
    aciklama = forms.CharField(max_length=1000, error_messages={"required": "Lütfen sorunu kısaca açıklayın."})
    fotograf = forms.FileField(error_messages={"required": "En az 1 fotoğraf eklemelisiniz."})
    fotograf2 = forms.FileField(required=False)
    fotograf3 = forms.FileField(required=False)
    kategori = forms.ModelChoiceField(
        queryset=Kategori.objects.filter(aktif=True), error_messages={"required": "Lütfen bir kategori seçin."}
    )

    def clean_fotograf(self):
        return fotograf_isle(self.cleaned_data.get("fotograf"))

    def clean_fotograf2(self):
        return fotograf_isle(self.cleaned_data.get("fotograf2"))

    def clean_fotograf3(self):
        return fotograf_isle(self.cleaned_data.get("fotograf3"))

    def clean(self):
        veri = super().clean()
        enlem, boylam = veri.get("enlem"), veri.get("boylam")
        if enlem is not None and not (-90 <= enlem <= 90 and -180 <= boylam <= 180):
            raise forms.ValidationError("Konum geçersiz.")
        return veri


class GorevKapatForm(forms.Form):
    tamamen = forms.ChoiceField(choices=[("evet", "Evet"), ("hayir", "Hayır, devam")])
    cozum_notu = forms.CharField(max_length=500, required=False)
    cozum_fotografi = forms.FileField(required=False)

    def clean_cozum_fotografi(self):
        return fotograf_isle(self.cleaned_data.get("cozum_fotografi"))


# ------------------------------------------------------------- yönetim formları

class StilMixin:
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for alan in self.fields.values():
            w = alan.widget
            if isinstance(w, forms.CheckboxInput):
                w.attrs.setdefault("class", "form-check-input")
            elif isinstance(w, (forms.Select, forms.SelectMultiple)):
                w.attrs.setdefault("class", "form-select")
            else:
                w.attrs.setdefault("class", "form-control")


class KategoriForm(StilMixin, forms.ModelForm):
    class Meta:
        model = Kategori
        fields = ["kategori_adi", "birim", "risk_duzeyi", "anahtar_kelimeler", "aciklama", "aktif"]
        widgets = {"anahtar_kelimeler": forms.Textarea(attrs={"rows": 3})}


class BirimForm(StilMixin, forms.ModelForm):
    yonetici = forms.ModelChoiceField(
        queryset=Kullanici.objects.filter(rol=Rol.BIRIM_YONETICISI, is_active=True),
        required=False,
        label="Birim yöneticisi",
    )

    class Meta:
        model = Birim
        fields = ["birim_adi", "yonetici", "telefon", "eposta"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk:
            self.fields["yonetici"].initial = self.instance.yonetici

    def save(self, commit=True):
        birim = super().save(commit=True)
        yonetici = self.cleaned_data.get("yonetici")
        if yonetici and yonetici.birim_id != birim.pk:
            yonetici.birim = birim
            yonetici.save(update_fields=["birim"])
        return birim


class EkipForm(StilMixin, forms.ModelForm):
    uyeler = forms.ModelMultipleChoiceField(
        queryset=Kullanici.objects.filter(rol=Rol.SAHA_PERSONELI, is_active=True).order_by("first_name"),
        required=False,
        label="Ekip üyeleri",
        widget=forms.SelectMultiple(attrs={"size": 6}),
    )

    class Meta:
        model = SahaEkibi
        fields = ["ekip_adi", "birim", "arac_plakasi", "musaitlik_durumu", "aktif"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk:
            self.fields["uyeler"].initial = list(self.instance.uyeler.all())

    def save(self, commit=True):
        ekip = super().save(commit=True)
        secilen = set(u.pk for u in self.cleaned_data.get("uyeler", []))
        for uye in ekip.uyeler.all():
            if uye.pk not in secilen:
                uye.ekip = None
                uye.save(update_fields=["ekip"])
        for uye in self.cleaned_data.get("uyeler", []):
            uye.ekip = ekip
            uye.birim = ekip.birim
            uye.save(update_fields=["ekip", "birim"])
        return ekip


class KullaniciForm(StilMixin, forms.ModelForm):
    yeni_sifre = forms.CharField(
        label="Yeni şifre", required=False, widget=forms.PasswordInput(render_value=False),
        help_text="Boş bırakılırsa şifre değişmez. En az 8 karakter.",
    )

    class Meta:
        model = Kullanici
        fields = ["first_name", "last_name", "username", "email", "telefon", "rol", "birim", "ekip", "ekip_sefi", "is_active"]
        labels = {"first_name": "Ad", "last_name": "Soyad", "username": "Kullanıcı adı", "email": "E-posta", "is_active": "Aktif"}

    def clean(self):
        veri = super().clean()
        rol = veri.get("rol")
        if rol in (Rol.BIRIM_YONETICISI, Rol.SAHA_PERSONELI) and not veri.get("birim") and not veri.get("ekip"):
            self.add_error("birim", "Bu rol için birim seçilmelidir.")
        if rol == Rol.SAHA_PERSONELI and not veri.get("ekip"):
            self.add_error("ekip", "Saha ekibi personeli için ekip seçilmelidir.")
        eposta = (veri.get("email") or "").strip().lower()
        if rol and rol != Rol.VATANDAS:
            if not eposta:
                self.add_error("email", "Personel e-posta ile giriş yaptığı için e-posta zorunludur.")
            elif Kullanici.objects.exclude(pk=self.instance.pk).exclude(rol=Rol.VATANDAS).filter(email__iexact=eposta).exists():
                self.add_error("email", "Bu e-posta başka bir personel hesabında kayıtlı.")
        if eposta:
            veri["email"] = eposta
        sifre = veri.get("yeni_sifre")
        if sifre:
            from django.contrib.auth.password_validation import validate_password

            try:
                validate_password(sifre, self.instance)
            except forms.ValidationError as hata:
                self.add_error("yeni_sifre", hata)
        elif not self.instance.pk and rol != Rol.VATANDAS:
            self.add_error("yeni_sifre", "Yeni personel için şifre belirleyin.")
        return veri

    def save(self, commit=True):
        kullanici = super().save(commit=False)
        if kullanici.ekip and kullanici.rol == Rol.SAHA_PERSONELI:
            kullanici.birim = kullanici.ekip.birim
        if self.cleaned_data.get("yeni_sifre"):
            kullanici.set_password(self.cleaned_data["yeni_sifre"])
        elif not kullanici.pk:
            kullanici.set_unusable_password()
        kullanici.save()
        return kullanici


class AyarlarForm(StilMixin, forms.ModelForm):
    class Meta:
        model = SistemAyarlari
        fields = [
            "yuksek_risk_puani", "normal_risk_puani", "bildirim_basina_puan",
            "sla_cok_acil_saat", "sla_acil_saat", "sla_normal_saat",
            "mukerrer_mesafe_m", "sms_gonder", "eposta_gonder", "sure_asimi_bildir",
        ]

    def clean(self):
        veri = super().clean()
        for alan in ("yuksek_risk_puani", "normal_risk_puani"):
            if veri.get(alan) is not None and veri[alan] > SistemAyarlari.KATEGORI_MAKS:
                self.add_error(alan, "Kategori puanı en fazla 50 olabilir (aciliyetin %50'si).")
        if veri.get("bildirim_basina_puan") is not None and not 1 <= veri["bildirim_basina_puan"] <= 50:
            self.add_error("bildirim_basina_puan", "1 ile 50 arasında olmalıdır.")
        if veri.get("mukerrer_mesafe_m") is not None and not 5 <= veri["mukerrer_mesafe_m"] <= 1000:
            self.add_error("mukerrer_mesafe_m", "5 ile 1000 metre arasında olmalıdır.")
        return veri
