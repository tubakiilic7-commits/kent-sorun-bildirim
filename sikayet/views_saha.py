from datetime import timedelta

from django.contrib import messages
from django.db.models import Prefetch
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from . import services
from .forms import GorevKapatForm
from .models import ACIK_DURUMLAR, Gorev, GorevDurumu, Kategori, Rol, SistemAyarlari, SorunKaydi
from .views_ortak import rol_gerekli

saha = rol_gerekli(Rol.SAHA_PERSONELI)


def _gorevler(request):
    return Gorev.objects.filter(ekip_id=request.user.ekip_id).select_related("kayit", "kayit__kategori", "ekip")


def _sure_bilgisi(kayit, ayar):
    """Kalan SLA süresini (saat, negatifse aşılmış) karta eklenecek şekilde döndürür."""
    return kayit.sla_saati(ayar) - kayit.gecen_saat()


@saha
def gorevlerim(request):
    ekip = request.user.ekip
    birim = ekip.birim if ekip else request.user.birim
    sekme = request.GET.get("sekme", "aktif")
    if sekme not in ("aktif", "tamamlanan", "birim"):
        sekme = "aktif"
    ayar = SistemAyarlari.yukle()

    tum = _gorevler(request)
    aktif = list(tum.exclude(gorev_durumu=GorevDurumu.TAMAMLANDI).order_by("-kayit__aciliyet_puani", "atama_tarihi"))
    for g in aktif:
        g.kayit.kalan_saat = _sure_bilgisi(g.kayit, ayar)
    tamamlanan = tum.filter(gorev_durumu=GorevDurumu.TAMAMLANDI).order_by("-tamamlanma_tarihi")

    simdi = timezone.localtime()
    bugun_bas = simdi.replace(hour=0, minute=0, second=0, microsecond=0)
    hafta_bas = bugun_bas - timedelta(days=bugun_bas.weekday())

    baglam = {
        "ekip": ekip,
        "birim": birim,
        "sekme": sekme,
        "devam_eden": [g for g in aktif if g.gorev_durumu == GorevDurumu.DEVAM],
        "yeni_atanan": [g for g in aktif if g.gorev_durumu != GorevDurumu.DEVAM],
        "tamamlanan": tamamlanan[:50],
        "sayi_aktif": len(aktif),
        "sayi_tamamlanan": tamamlanan.count(),
        "bugun_tamamlanan": tamamlanan.filter(tamamlanma_tarihi__gte=bugun_bas).count(),
        "hafta_tamamlanan": tamamlanan.filter(tamamlanma_tarihi__gte=hafta_bas).count(),
        "sayi_birim": 0,
    }

    if birim:
        birim_kayitlari = SorunKaydi.objects.filter(birim=birim, durum__in=ACIK_DURUMLAR)
        baglam["sayi_birim"] = birim_kayitlari.count()
        if sekme == "birim":
            kategori_id = request.GET.get("kategori", "")
            if kategori_id.isdigit():
                birim_kayitlari = birim_kayitlari.filter(kategori_id=kategori_id)
            acik_gorevler = Prefetch(
                "gorevler",
                queryset=Gorev.objects.exclude(gorev_durumu=GorevDurumu.TAMAMLANDI).select_related("ekip"),
                to_attr="acik_gorevler",
            )
            kayitlar = list(
                birim_kayitlari.select_related("kategori").prefetch_related(acik_gorevler).order_by("-aciliyet_puani", "olusturma_tarihi")[:100]
            )
            for k in kayitlar:
                g = k.acik_gorevler[0] if k.acik_gorevler else None
                k.atanan_ekip = g.ekip if g else None
                k.benim_gorevim = g if g and ekip and g.ekip_id == ekip.pk else None
                k.kalan_saat = _sure_bilgisi(k, ayar)
            baglam.update({
                "birim_kayitlari": kayitlar,
                "kategoriler": Kategori.objects.filter(birim=birim, aktif=True).order_by("kategori_adi"),
                "kategori_id": kategori_id,
            })
    return render(request, "sikayet/saha/gorevlerim.html", baglam)


@saha
def gorev_detay(request, pk):
    gorev = get_object_or_404(_gorevler(request), pk=pk)
    form = GorevKapatForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and gorev.gorev_durumu != GorevDurumu.TAMAMLANDI and form.is_valid():
        v = form.cleaned_data
        try:
            services.gorev_guncelle(gorev, request.user, v["tamamen"] == "evet", v.get("cozum_fotografi"), v["cozum_notu"])
        except services.IsKuraliHatasi as hata:
            form.add_error(None, str(hata))
        else:
            if gorev.gorev_durumu == GorevDurumu.TAMAMLANDI:
                messages.success(request, f"Görev #{gorev.kayit_id} kapatıldı. Vatandaşa bilgi gönderildi.")
                return redirect("gorevlerim")
            messages.success(request, "Görev güncellendi, devam ediliyor olarak işaretlendi.")
            return redirect("gorev_detay", pk=gorev.pk)
    return render(
        request,
        "sikayet/saha/gorev_detay.html",
        {"gorev": gorev, "kayit": gorev.kayit, "ilk_bildirim": gorev.kayit.ilk_bildirim, "form": form},
    )
