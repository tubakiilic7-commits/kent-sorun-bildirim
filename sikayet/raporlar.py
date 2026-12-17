"""Rapor ekranları için hesaplamalar (birim raporu ve sistem raporu ortak kullanır)."""
import csv
from datetime import date, datetime, time, timedelta

from django.db.models import Avg, Count
from django.http import HttpResponse
from django.utils import timezone

from .models import Bildirim, Degerlendirme, Durum, Gorev, GorevDurumu, SistemAyarlari, SorunKaydi

COZULEN = [Durum.COZULDU, Durum.KAPATILDI]


def tarih_araligi(request, varsayilan_hafta=8):
    bugun = timezone.localdate()
    try:
        bit = date.fromisoformat(request.GET.get("bit", ""))
    except ValueError:
        bit = bugun
    try:
        bas = date.fromisoformat(request.GET.get("bas", ""))
    except ValueError:
        bas = bit - timedelta(weeks=varsayilan_hafta) + timedelta(days=1)
    if bas > bit:
        bas, bit = bit, bas
    tz = timezone.get_current_timezone()
    return bas, bit, datetime.combine(bas, time.min, tz), datetime.combine(bit, time.max, tz)


def _ort_saat(kayitlar):
    sureler = []
    for k in kayitlar:
        if k.durum in COZULEN and k.cozum_tarihi:
            sureler.append((k.cozum_tarihi - k.olusturma_tarihi).total_seconds() / 3600)
    return round(sum(sureler) / len(sureler)) if sureler else None


def ozet(kayit_qs, bas_dt, bit_dt):
    ayar = SistemAyarlari.yukle()
    kayitlar = list(
        kayit_qs.filter(olusturma_tarihi__range=(bas_dt, bit_dt))
        .select_related("kategori", "birim")
        .prefetch_related("gorevler")
    )
    cozulen = [k for k in kayitlar if k.durum in COZULEN]
    puanlar = Degerlendirme.objects.filter(kayit__in=[k.pk for k in kayitlar])
    memnuniyet = puanlar.aggregate(o=Avg("puan"), s=Count("id"))
    bildirim_sayisi = Bildirim.objects.filter(kayit__in=[k.pk for k in kayitlar]).count()
    return {
        "kayitlar": kayitlar,
        "gelen": len(kayitlar),
        "bildirim": bildirim_sayisi,
        "birlestirilen": max(0, bildirim_sayisi - len(kayitlar)),
        "cozulen": len(cozulen),
        "cozum_orani": round(100 * len(cozulen) / len(kayitlar)) if kayitlar else 0,
        "sure_asan": sum(1 for k in kayitlar if k.sure_asti_mi(ayar)),
        "ort_cozum_saat": _ort_saat(kayitlar),
        "hedef_saat": ayar.sla_acil_saat,
        "memnuniyet": round(memnuniyet["o"], 1) if memnuniyet["o"] else None,
        "degerlendirme_sayisi": memnuniyet["s"],
    }


def haftalik_seri(kayitlar, bas, bit):
    """Haftalık gelen / çözülen kayıt sayıları (grafik için)."""
    etiketler, gelen, cozulen = [], [], []
    hafta_bas = bas - timedelta(days=bas.weekday())
    while hafta_bas <= bit:
        hafta_bit = hafta_bas + timedelta(days=6)
        etiketler.append(hafta_bas.strftime("%d.%m"))
        gelen.append(sum(1 for k in kayitlar if hafta_bas <= timezone.localtime(k.olusturma_tarihi).date() <= hafta_bit))
        cozulen.append(
            sum(
                1
                for k in kayitlar
                if k.durum in COZULEN and k.cozum_tarihi
                and hafta_bas <= timezone.localtime(k.cozum_tarihi).date() <= hafta_bit
            )
        )
        hafta_bas += timedelta(days=7)
    return {"etiketler": etiketler, "gelen": gelen, "cozulen": cozulen}


def kategori_dagilimi(kayitlar, ilk=8):
    sayac = {}
    for k in kayitlar:
        sayac[k.kategori.kategori_adi] = sayac.get(k.kategori.kategori_adi, 0) + 1
    sirali = sorted(sayac.items(), key=lambda x: -x[1])[:ilk]
    en_cok = sirali[0][1] if sirali else 1
    return [{"ad": ad, "sayi": s, "yuzde": round(100 * s / en_cok)} for ad, s in sirali]


def ekip_performansi(ekipler, bas_dt, bit_dt):
    ayar = SistemAyarlari.yukle()
    satirlar = []
    for ekip in ekipler:
        gorevler = list(
            Gorev.objects.filter(ekip=ekip, gorev_durumu=GorevDurumu.TAMAMLANDI, tamamlanma_tarihi__range=(bas_dt, bit_dt))
            .select_related("kayit")
        )
        sureler = [(g.tamamlanma_tarihi - g.kayit.olusturma_tarihi).total_seconds() / 3600 for g in gorevler]
        puan = Degerlendirme.objects.filter(kayit__in=[g.kayit_id for g in gorevler]).aggregate(o=Avg("puan"))["o"]
        satirlar.append(
            {
                "ekip": ekip,
                "tamamlanan": len(gorevler),
                "ort_saat": round(sum(sureler) / len(sureler)) if sureler else None,
                "sure_asan": sum(1 for g in gorevler if g.kayit.sure_asti_mi(ayar)),
                "memnuniyet": round(puan, 1) if puan else None,
            }
        )
    return satirlar


def birim_performansi(birimler, bas_dt, bit_dt):
    satirlar = []
    for birim in birimler:
        o = ozet(SorunKaydi.objects.filter(birim=birim), bas_dt, bit_dt)
        satirlar.append(
            {
                "birim": birim,
                "kayit": o["gelen"],
                "ort_saat": o["ort_cozum_saat"],
                "memnuniyet": o["memnuniyet"],
                "cozum_orani": o["cozum_orani"],
            }
        )
    return sorted(satirlar, key=lambda s: -s["kayit"])


def csv_yanit(dosya_adi, basliklar, satirlar):
    """Excel'in Türkçe karakterleri doğru açması için BOM'lu, noktalı virgüllü CSV."""
    yanit = HttpResponse(content_type="text/csv; charset=utf-8")
    yanit["Content-Disposition"] = f'attachment; filename="{dosya_adi}"'
    yanit.write("\ufeff")
    yazici = csv.writer(yanit, delimiter=";")
    yazici.writerow(basliklar)
    for s in satirlar:
        yazici.writerow(s)
    return yanit


def kayit_satirlari(kayitlar):
    for k in kayitlar:
        yield [
            k.pk,
            timezone.localtime(k.olusturma_tarihi).strftime("%d.%m.%Y %H:%M"),
            k.kategori.kategori_adi,
            k.birim.birim_adi,
            k.adres,
            k.bildirim_sayisi,
            k.aciliyet_puani,
            k.get_durum_display(),
        ]


KAYIT_BASLIKLARI = ["Kayıt", "Tarih", "Kategori", "Birim", "Adres", "Bildirim", "Aciliyet", "Durum"]
