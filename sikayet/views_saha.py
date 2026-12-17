from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render

from . import services
from .forms import GorevKapatForm
from .models import Gorev, GorevDurumu, Rol
from .views_ortak import rol_gerekli

saha = rol_gerekli(Rol.SAHA_PERSONELI)


def _gorevler(request):
    return Gorev.objects.filter(ekip_id=request.user.ekip_id).select_related("kayit", "kayit__kategori", "ekip")


@saha
def gorevlerim(request):
    ekip = request.user.ekip
    sekme = request.GET.get("sekme", "aktif")
    tum = _gorevler(request)
    aktif = tum.exclude(gorev_durumu=GorevDurumu.TAMAMLANDI).order_by("-kayit__aciliyet_puani", "atama_tarihi")
    tamamlanan = tum.filter(gorev_durumu=GorevDurumu.TAMAMLANDI).order_by("-tamamlanma_tarihi")
    return render(
        request,
        "sikayet/saha/gorevlerim.html",
        {
            "ekip": ekip,
            "sekme": sekme,
            "liste": tamamlanan[:50] if sekme == "tamamlanan" else aktif,
            "sayi_aktif": aktif.count(),
            "sayi_tamamlanan": tamamlanan.count(),
        },
    )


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
