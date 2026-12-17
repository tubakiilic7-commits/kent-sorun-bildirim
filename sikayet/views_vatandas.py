from django.contrib import messages
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET, require_POST

from . import services
from .forms import BildirimForm
from .models import Durum, Kategori, Rol, SorunKaydi
from .views_ortak import rol_gerekli

vatandas = rol_gerekli(Rol.VATANDAS)


@vatandas
def yeni_bildirim(request):
    form = BildirimForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        v = form.cleaned_data
        try:
            kayit, yeni = services.bildirim_olustur(
                request.user, v["kategori"], v["enlem"], v["boylam"], v["adres"], v["aciklama"], v["fotograf"],
                [v.get("fotograf2"), v.get("fotograf3")],
            )
        except services.IsKuraliHatasi as hata:
            form.add_error(None, str(hata))
        else:
            request.session["son_bildirim_yeni"] = yeni
            return redirect("bildirim_alindi", pk=kayit.pk)
    kategoriler = Kategori.objects.filter(aktif=True).select_related("birim")
    return render(
        request,
        "sikayet/vatandas/yeni_bildirim.html",
        {
            "form": form,
            "kategoriler": kategoriler,
            "aktif": "yeni",
            "foto_alanlari": [("fotograf", "fotoğraf ekle"), ("fotograf2", "isteğe bağlı"), ("fotograf3", "isteğe bağlı")],
        },
    )


def _kendi_kaydi(request, pk):
    return get_object_or_404(SorunKaydi.objects.filter(bildirimler__kullanici=request.user).distinct(), pk=pk)


@vatandas
def bildirim_alindi(request, pk):
    kayit = _kendi_kaydi(request, pk)
    return render(
        request,
        "sikayet/vatandas/bildirim_alindi.html",
        {"kayit": kayit, "yeni": request.session.get("son_bildirim_yeni", True), "aktif": "yeni"},
    )


ACIK = [Durum.ALINDI, Durum.BIRIMDE, Durum.BEKLEMEDE, Durum.ATANDI]
COZULEN = [Durum.COZULDU, Durum.KAPATILDI]

ZAMAN_CIZELGESI = [
    ("Alındı", [Durum.ALINDI]),
    ("Birimde", [Durum.BIRIMDE, Durum.BEKLEMEDE]),
    ("Ekip Atandı", [Durum.ATANDI]),
    ("Çözüldü", [Durum.COZULDU]),
]


def _zaman_cizelgesi(kayit):
    """Vatandaş ekranındaki 4 adımlı süreç çizgisi."""
    hareketler = list(kayit.hareketler.order_by("tarih", "id"))
    adimlar = []
    for etiket, durumlar in ZAMAN_CIZELGESI:
        tarih = None
        for h in hareketler:
            if h.yeni_durum in durumlar:
                tarih = h.tarih
                break
        adimlar.append({"etiket": etiket, "tarih": tarih, "tamam": tarih is not None})
    if kayit.durum == Durum.KAPATILDI and not adimlar[3]["tamam"]:
        kapanis = next((h for h in reversed(hareketler) if h.yeni_durum == Durum.KAPATILDI), None)
        adimlar[3] = {"etiket": "Kapatıldı", "tarih": kapanis.tarih if kapanis else None, "tamam": True}
    return adimlar


@vatandas
def bildirimlerim(request, pk=None):
    tum = (
        SorunKaydi.objects.filter(bildirimler__kullanici=request.user)
        .distinct()
        .select_related("kategori", "birim")
        .order_by("-olusturma_tarihi")
    )
    filtre = request.GET.get("f", "tumu")
    liste = tum
    if filtre == "acik":
        liste = tum.filter(durum__in=ACIK)
    elif filtre == "cozulen":
        liste = tum.filter(durum__in=COZULEN)
    secili = None
    if pk is not None:
        secili = _kendi_kaydi(request, pk)
    elif liste:
        secili = liste.first()
    baglam = {
        "aktif": "bildirimlerim",
        "liste": liste,
        "filtre": filtre,
        "sayi_tumu": tum.count(),
        "sayi_acik": tum.filter(durum__in=ACIK).count(),
        "sayi_cozulen": tum.filter(durum__in=COZULEN).count(),
        "secili": secili,
    }
    if secili:
        benim = secili.bildirimler.filter(kullanici=request.user).order_by("bildirim_tarihi").first()
        gorev = secili.gorevler.filter(gorev_durumu="tamamlandi").order_by("-tamamlanma_tarihi").first()
        red = secili.hareketler.filter(islem_turu__startswith="Kaydı reddetti").first()
        baglam.update(
            {
                "benim_bildirimim": benim,
                "cozum_gorevi": gorev,
                "adimlar": _zaman_cizelgesi(secili),
                "degerlendirme": secili.degerlendirmeler.filter(kullanici=request.user).first(),
                "puanlanabilir": secili.durum in COZULEN,
                "red": red,
            }
        )
    return render(request, "sikayet/vatandas/bildirimlerim.html", baglam)


@vatandas
@require_POST
def puanla(request, pk):
    kayit = _kendi_kaydi(request, pk)
    try:
        services.degerlendir(kayit, request.user, request.POST.get("puan"), request.POST.get("yorum", ""))
        messages.success(request, "Değerlendirmeniz için teşekkür ederiz.")
    except services.IsKuraliHatasi as hata:
        messages.error(request, str(hata))
    return redirect("bildirim_detay", pk=kayit.pk)


def yardim(request):
    return render(request, "sikayet/vatandas/yardim.html", {"aktif": "yardim"})


@vatandas
@require_GET
def api_kategori_oner(request):
    kategori = services.kategori_oner(request.GET.get("metin", ""))
    if kategori is None:
        return JsonResponse({"kategori": None})
    return JsonResponse(
        {"kategori": {"id": kategori.pk, "ad": kategori.kategori_adi, "birim": kategori.birim.birim_adi}}
    )


@vatandas
@require_GET
def api_benzer_kayit(request):
    try:
        kategori = Kategori.objects.get(pk=int(request.GET.get("kategori", "")), aktif=True)
        enlem = float(request.GET["enlem"])
        boylam = float(request.GET["boylam"])
    except (ValueError, KeyError, Kategori.DoesNotExist):
        return JsonResponse({"kayit": None})
    kayit = services.benzer_kayit_bul(kategori, enlem, boylam)
    if kayit is None:
        return JsonResponse({"kayit": None})
    return JsonResponse({"kayit": {"id": kayit.pk, "bildirim_sayisi": kayit.bildirim_sayisi}})
