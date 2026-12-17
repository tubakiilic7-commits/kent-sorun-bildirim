from datetime import timedelta

from django.contrib import messages
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from . import raporlar as R
from . import services
from .models import ACIK_DURUMLAR, Birim, Durum, Gorev, GorevDurumu, Kategori, Rol, SahaEkibi, SistemAyarlari, SorunKaydi
from .views_ortak import rol_gerekli

birim_yoneticisi = rol_gerekli(Rol.BIRIM_YONETICISI)


def _birim(request):
    return request.user.birim


def _kayitlar(request):
    return SorunKaydi.objects.filter(birim=_birim(request)).select_related("kategori", "birim")


@birim_yoneticisi
def is_listesi(request):
    birim = _birim(request)
    if birim is None:
        messages.error(request, "Hesabınıza birim tanımlanmamış. Bilgi işlem birimine başvurun.")
        return render(request, "sikayet/birim/is_listesi.html", {"aktif": "is"})
    tum = _kayitlar(request)
    liste = tum
    q = request.GET.get("q", "").strip()
    kategori_id = request.GET.get("kategori", "")
    durum = request.GET.get("durum", "")
    if q:
        sorgu = Q(adres__icontains=q) | Q(kategori__kategori_adi__icontains=q)
        if q.lstrip("#").isdigit():
            sorgu |= Q(pk=int(q.lstrip("#")))
        liste = liste.filter(sorgu)
    if kategori_id.isdigit():
        liste = liste.filter(kategori_id=int(kategori_id))
    if durum in Durum.values:
        liste = liste.filter(durum=durum)
    elif durum != "tumu":
        liste = liste.exclude(durum=Durum.KAPATILDI)
    liste = liste.order_by("-aciliyet_puani", "olusturma_tarihi").prefetch_related("gorevler__ekip")

    musaitler = services.musait_ekipler(birim)
    ayar = SistemAyarlari.yukle()
    sure_asan = 0
    if ayar.sure_asimi_bildir:
        sure_asan = sum(1 for k in tum.filter(durum__in=ACIK_DURUMLAR) if k.sure_asti_mi(ayar))
    hafta_bas = timezone.now() - timedelta(days=7)
    baglam = {
        "aktif": "is",
        "sure_asan": sure_asan,
        "liste": liste[:200],
        "q": q,
        "kategori_id": kategori_id,
        "durum": durum,
        "kategoriler": Kategori.objects.filter(Q(birim=birim) | Q(kayitlar__birim=birim)).distinct(),
        "durumlar": Durum.choices,
        "karar_bekleyen": tum.filter(durum__in=[Durum.ALINDI, Durum.BIRIMDE]).count(),
        "ekip_bekleyen": tum.filter(durum=Durum.BEKLEMEDE).count(),
        "musait_sayisi": len(musaitler),
        "sahada": tum.filter(durum=Durum.ATANDI).count(),
        "bu_hafta_cozulen": Gorev.objects.filter(
            kayit__birim=birim, gorev_durumu=GorevDurumu.TAMAMLANDI, tamamlanma_tarihi__gte=hafta_bas
        ).count(),
    }
    secili_id = request.GET.get("kayit", "")
    if secili_id.isdigit():
        secili = tum.filter(pk=int(secili_id)).first()
        if secili:
            ekipler = list(
                SahaEkibi.objects.filter(birim=birim, aktif=True).annotate(
                    acik_is=Count("gorevler", filter=~Q(gorevler__gorev_durumu=GorevDurumu.TAMAMLANDI))
                )
            )
            # Önce müsait, sonra görevde (az işi olan önce), en son izinli ekipler
            ekipler.sort(key=lambda e: (not e.musaitlik_durumu, e.acik_is, e.ekip_adi))
            baglam.update(
                {
                    "secili": secili,
                    "ilk_bildirim": secili.ilk_bildirim,
                    "ekipler": ekipler,
                    "musait_var": any(e.musaitlik_durumu for e in ekipler),
                    "son_gorev": secili.son_gorev,
                    "diger_birimler": Birim.objects.exclude(pk=birim.pk),
                    "red_nedenleri": services.RED_NEDENLERI.items(),
                }
            )
    return render(request, "sikayet/birim/is_listesi.html", baglam)


@birim_yoneticisi
@require_POST
def kayit_islem(request, pk, islem):
    kayit = get_object_or_404(_kayitlar(request), pk=pk)
    geri = f"{reverse('is_listesi')}?kayit={kayit.pk}"
    try:
        if islem == "ata":
            ekip_id = request.POST.get("ekip", "")
            ekip = SahaEkibi.objects.filter(pk=int(ekip_id), birim=kayit.birim).first() if ekip_id.isdigit() else None
            if not ekip:
                raise services.IsKuraliHatasi("Lütfen görev atanacak saha ekibini seçin.")
            services.ekip_ata(kayit, ekip, request.user)
            messages.success(request, f"#{kayit.pk} kaydı {ekip.ekip_adi} ekibine atandı.")
        elif islem == "beklet":
            services.beklemeye_al(kayit, request.user)
            messages.success(request, f"#{kayit.pk} kaydı beklemeye alındı.")
        elif islem == "reddet":
            yeni_birim = None
            if request.POST.get("birim", "").isdigit():
                yeni_birim = Birim.objects.filter(pk=int(request.POST["birim"])).first()
            services.reddet(kayit, request.user, request.POST.get("neden", ""), request.POST.get("aciklama", ""), yeni_birim)
            messages.success(request, f"#{kayit.pk} kaydı reddedildi.")
            geri = reverse("is_listesi")
        elif islem == "kapat":
            services.kaydi_kapat(kayit, request.user, request.POST.get("aciklama", ""))
            messages.success(request, f"#{kayit.pk} kaydı kapatıldı.")
        else:
            messages.error(request, "Bilinmeyen işlem.")
    except services.IsKuraliHatasi as hata:
        messages.error(request, str(hata))
    return redirect(geri)


@birim_yoneticisi
def harita(request):
    birim = _birim(request)
    kayitlar = _kayitlar(request).prefetch_related("bildirimler")
    kategori_id = request.GET.get("kategori", "")
    durum = request.GET.get("durum", "acik")
    if kategori_id.isdigit():
        kayitlar = kayitlar.filter(kategori_id=int(kategori_id))
    if durum == "acik":
        kayitlar = kayitlar.filter(durum__in=ACIK_DURUMLAR)
    elif durum in Durum.values:
        kayitlar = kayitlar.filter(durum=durum)
    kayitlar = kayitlar.order_by("-aciliyet_puani")
    noktalar = []
    for k in kayitlar:
        bildirimler = sorted(k.bildirimler.all(), key=lambda b: b.bildirim_tarihi)
        foto = bildirimler[0].fotograf.url if bildirimler and bildirimler[0].fotograf else ""
        noktalar.append(
            {
                "id": k.pk,
                "enlem": float(k.enlem),
                "boylam": float(k.boylam),
                "kategori": k.kategori.kategori_adi,
                "adres": k.adres,
                "aciliyet": int(k.aciliyet_puani),
                "sinif": "atandi" if k.durum == Durum.ATANDI else k.aciliyet_sinifi,
                "durum": k.get_durum_display(),
                "durum_kod": k.durum,
                "bildirim": k.bildirim_sayisi,
                "foto": foto,
                "url": f"{reverse('is_listesi')}?kayit={k.pk}",
            }
        )
    return render(
        request,
        "sikayet/birim/harita.html",
        {
            "aktif": "harita",
            "noktalar": noktalar,
            "kategoriler": Kategori.objects.filter(Q(birim=birim) | Q(kayitlar__birim=birim)).distinct(),
            "kategori_id": kategori_id,
            "durum": durum,
            "durumlar": Durum.choices,
            "odak": request.GET.get("odak", ""),
        },
    )


@birim_yoneticisi
def ekipler(request):
    birim = _birim(request)
    hafta_bas = timezone.now() - timedelta(days=7)
    kartlar = []
    sayac = {"musait": 0, "gorevde": 0, "izinli": 0}
    for ekip in SahaEkibi.objects.filter(birim=birim, aktif=True).prefetch_related("uyeler"):
        durum = ekip.anlik_durum
        sayac[durum] += 1
        tamamlanan = Gorev.objects.filter(ekip=ekip, gorev_durumu=GorevDurumu.TAMAMLANDI).select_related("kayit")
        sureler = [(g.tamamlanma_tarihi - g.atama_tarihi).total_seconds() / 3600 for g in tamamlanan]
        kartlar.append(
            {
                "ekip": ekip,
                "durum": durum,
                "uye_sayisi": ekip.uyeler.filter(is_active=True).count(),
                "aktif_gorev": ekip.aktif_gorev(),
                "bu_hafta": tamamlanan.filter(tamamlanma_tarihi__gte=hafta_bas).count(),
                "ort_saat": round(sum(sureler) / len(sureler)) if sureler else None,
            }
        )
    return render(request, "sikayet/birim/ekipler.html", {"aktif": "ekipler", "kartlar": kartlar, "sayac": sayac})


@birim_yoneticisi
def ekip_gecmis(request, pk):
    ekip = get_object_or_404(SahaEkibi, pk=pk, birim=_birim(request))
    gorevler = ekip.gorevler.select_related("kayit", "kayit__kategori", "atayan").order_by("-atama_tarihi")[:100]
    return render(request, "sikayet/birim/ekip_gecmis.html", {"aktif": "ekipler", "ekip": ekip, "gorevler": gorevler})


@birim_yoneticisi
@require_POST
def ekip_izin(request, pk):
    ekip = get_object_or_404(SahaEkibi, pk=pk, birim=_birim(request))
    ekip.musaitlik_durumu = not ekip.musaitlik_durumu
    ekip.save(update_fields=["musaitlik_durumu"])
    services.hareket_ekle(
        None, request.user, "Ekip durumu değişti", "", "",
        f"{ekip.ekip_adi}: {'göreve hazır' if ekip.musaitlik_durumu else 'izinli'}",
    )
    return redirect("birim_ekipler")


@birim_yoneticisi
def raporlar(request):
    birim = _birim(request)
    bas, bit, bas_dt, bit_dt = R.tarih_araligi(request)
    o = R.ozet(SorunKaydi.objects.filter(birim=birim), bas_dt, bit_dt)
    if request.GET.get("bicim") == "csv":
        return R.csv_yanit(f"birim-raporu-{bas}-{bit}.csv", R.KAYIT_BASLIKLARI, R.kayit_satirlari(o["kayitlar"]))
    return render(
        request,
        "sikayet/birim/raporlar.html",
        {
            "aktif": "raporlar",
            "bas": bas,
            "bit": bit,
            "o": o,
            "seri": R.haftalik_seri(o["kayitlar"], bas, bit),
            "kategoriler": R.kategori_dagilimi(o["kayitlar"]),
            "ekipler": R.ekip_performansi(SahaEkibi.objects.filter(birim=birim), bas_dt, bit_dt),
        },
    )
