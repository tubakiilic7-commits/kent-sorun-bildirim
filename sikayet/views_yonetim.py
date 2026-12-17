from datetime import timedelta

from django.contrib import messages
from django.core import serializers
from django.db.models import Count, Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from . import raporlar as R
from . import services
from .forms import AyarlarForm, BirimForm, EkipForm, KategoriForm, KullaniciForm
from .models import (
    ACIK_DURUMLAR,
    Birim,
    Bildirim,
    Degerlendirme,
    GidenMesaj,
    Gorev,
    KayitHareketi,
    Kategori,
    Kullanici,
    Rol,
    SahaEkibi,
    SistemAyarlari,
    SorunKaydi,
)
from .views_ortak import rol_gerekli

sistem = rol_gerekli(Rol.SISTEM_YONETICISI)


def _liste_ve_form(request, *, qs, form_sinifi, sablon, aktif, nesne_adi, ad_alani, ara_alanlari, ekstra=None):
    """Tanım ekranlarının ortak düzeni: solda liste, sağda düzenleme formu."""
    q = request.GET.get("q", "").strip()
    if q:
        sorgu = Q()
        for alan in ara_alanlari:
            sorgu |= Q(**{f"{alan}__icontains": q})
        qs = qs.filter(sorgu)
    duzenle = request.GET.get("duzenle", "")
    nesne = None
    if duzenle.isdigit():
        nesne = get_object_or_404(form_sinifi._meta.model, pk=int(duzenle))
    form_acik = nesne is not None or "yeni" in request.GET
    form = form_sinifi(request.POST or None, instance=nesne)
    if request.method == "POST":
        form_acik = True
        if form.is_valid():
            kayit = form.save()
            ad = getattr(kayit, ad_alani) if ad_alani else str(kayit)
            islem = f"{nesne_adi} {'güncellendi' if nesne else 'eklendi'}"
            services.hareket_ekle(None, request.user, islem, "", "", str(ad))
            messages.success(request, f"{ad}: {islem.lower()}.")
            return redirect(request.path)
    baglam = {"aktif": aktif, "liste": qs, "form": form, "form_acik": form_acik, "nesne": nesne, "q": q}
    baglam.update(ekstra or {})
    return render(request, sablon, baglam)


@sistem
def kategoriler(request):
    qs = Kategori.objects.select_related("birim").annotate(
        acik=Count("kayitlar", filter=Q(kayitlar__durum__in=ACIK_DURUMLAR))
    )
    yanit = _liste_ve_form(
        request, qs=qs, form_sinifi=KategoriForm, sablon="sikayet/yonetim/kategoriler.html",
        aktif="kategoriler", nesne_adi="Kategori", ad_alani="kategori_adi",
        ara_alanlari=["kategori_adi", "birim__birim_adi", "anahtar_kelimeler"],
    )
    if request.method == "POST" and yanit.status_code == 302:
        services.tum_aciliyetleri_guncelle()  # risk düzeyi değişmiş olabilir
    return yanit


@sistem
def birimler(request):
    qs = Birim.objects.annotate(
        ekip_sayisi=Count("ekipler", distinct=True), kategori_sayisi=Count("kategoriler", distinct=True)
    )
    return _liste_ve_form(
        request, qs=qs, form_sinifi=BirimForm, sablon="sikayet/yonetim/birimler.html",
        aktif="birimler", nesne_adi="Birim", ad_alani="birim_adi", ara_alanlari=["birim_adi", "telefon", "eposta"],
    )


@sistem
def kullanicilar(request):
    rol = request.GET.get("rol", "")
    qs = Kullanici.objects.select_related("birim", "ekip").order_by("rol", "first_name")
    personel = qs.exclude(rol=Rol.VATANDAS)
    sayilar = {r: qs.filter(rol=r).count() for r in Rol.values}
    if rol in Rol.values:
        qs = qs.filter(rol=rol)
    else:
        qs = personel
    return _liste_ve_form(
        request, qs=qs, form_sinifi=KullaniciForm, sablon="sikayet/yonetim/kullanicilar.html",
        aktif="kullanicilar", nesne_adi="Kullanıcı", ad_alani=None,
        ara_alanlari=["first_name", "last_name", "username", "telefon", "email"],
        ekstra={"rol": rol, "roller": Rol.choices, "sayilar": sayilar, "personel_sayisi": personel.count()},
    )


@sistem
def ekipler(request):
    qs = SahaEkibi.objects.select_related("birim").annotate(uye_sayisi=Count("uyeler"))
    return _liste_ve_form(
        request, qs=qs, form_sinifi=EkipForm, sablon="sikayet/yonetim/ekipler.html",
        aktif="ekipler", nesne_adi="Saha ekibi", ad_alani="ekip_adi",
        ara_alanlari=["ekip_adi", "birim__birim_adi", "arac_plakasi"],
    )


@sistem
def islem_kayitlari(request):
    qs = KayitHareketi.objects.select_related("kullanici")
    q = request.GET.get("q", "").strip().lstrip("#")
    kullanici_id = request.GET.get("kullanici", "")
    gun = request.GET.get("gun", "7")
    if q.isdigit():
        qs = qs.filter(kayit_id=int(q))
    elif q:
        qs = qs.filter(Q(islem_turu__icontains=q) | Q(aciklama__icontains=q))
    if kullanici_id == "sistem":
        qs = qs.filter(kullanici__isnull=True)
    elif kullanici_id.isdigit():
        qs = qs.filter(kullanici_id=int(kullanici_id))
    if gun.isdigit():
        qs = qs.filter(tarih__gte=timezone.now() - timedelta(days=int(gun)))
    personel = Kullanici.objects.exclude(rol=Rol.VATANDAS).order_by("first_name")
    return render(
        request,
        "sikayet/yonetim/islem_kayitlari.html",
        {"aktif": "islem", "liste": qs[:300], "q": q, "kullanici_id": kullanici_id, "gun": gun, "personel": personel},
    )


@sistem
def ayarlar(request):
    ayar = SistemAyarlari.yukle()
    form = AyarlarForm(request.POST or None, instance=ayar)
    if request.method == "POST" and form.is_valid():
        form.save()
        services.tum_aciliyetleri_guncelle()
        services.hareket_ekle(None, request.user, "Ayarlar güncellendi", "", "", "Aciliyet, SLA ve bildirim kuralları")
        messages.success(request, "Ayarlar kaydedildi. Tüm kayıtların aciliyet puanı yeniden hesaplandı.")
        return redirect("ayarlar")
    son_yedek = KayitHareketi.objects.filter(islem_turu="Yedek indirildi").first()
    return render(request, "sikayet/yonetim/ayarlar.html", {"aktif": "ayarlar", "form": form, "son_yedek": son_yedek})


@sistem
def mesajlar(request):
    return render(
        request, "sikayet/yonetim/mesajlar.html", {"aktif": "mesajlar", "liste": GidenMesaj.objects.all()[:300]}
    )


@sistem
def yedek_indir(request):
    """Tüm verilerin JSON yedeği (fotoğraf dosyaları hariç)."""
    modeller = [Birim, Kategori, SahaEkibi, Kullanici, SorunKaydi, Bildirim, Gorev, Degerlendirme, KayitHareketi, SistemAyarlari]
    nesneler = []
    for m in modeller:
        nesneler.extend(m.objects.all())
    veri = serializers.serialize("json", nesneler, indent=1)
    services.hareket_ekle(None, request.user, "Yedek indirildi")
    yanit = HttpResponse(veri, content_type="application/json; charset=utf-8")
    yanit["Content-Disposition"] = f'attachment; filename="kent-sorun-yedek-{timezone.localdate()}.json"'
    return yanit


@sistem
def raporlar(request):
    bas, bit, bas_dt, bit_dt = R.tarih_araligi(request)
    birim_id = request.GET.get("birim", "")
    kayitlar = SorunKaydi.objects.all()
    secili_birim = None
    if birim_id.isdigit():
        secili_birim = Birim.objects.filter(pk=int(birim_id)).first()
        if secili_birim:
            kayitlar = kayitlar.filter(birim=secili_birim)
    o = R.ozet(kayitlar, bas_dt, bit_dt)
    if request.GET.get("bicim") == "csv":
        return R.csv_yanit(f"sistem-raporu-{bas}-{bit}.csv", R.KAYIT_BASLIKLARI, R.kayit_satirlari(o["kayitlar"]))
    birimler = [secili_birim] if secili_birim else Birim.objects.all()
    return render(
        request,
        "sikayet/yonetim/raporlar.html",
        {
            "aktif": "raporlar",
            "bas": bas,
            "bit": bit,
            "o": o,
            "seri": R.haftalik_seri(o["kayitlar"], bas, bit),
            "kategoriler": R.kategori_dagilimi(o["kayitlar"], ilk=6),
            "birim_performansi": R.birim_performansi(birimler, bas_dt, bit_dt),
            "tum_birimler": Birim.objects.all(),
            "birim_id": birim_id,
        },
    )
