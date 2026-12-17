from django import template
from django.utils import timezone
from django.utils.html import format_html

from ..models import Durum

register = template.Library()


@register.simple_tag
def durum_rozet(durum_kodu):
    etiket = Durum(durum_kodu).label if durum_kodu in Durum.values else durum_kodu
    return format_html('<span class="rozet rozet-{}">{}</span>', durum_kodu, etiket)


@register.simple_tag
def aciliyet_cubuk(kayit):
    puan = int(kayit.aciliyet_puani)
    sinif = kayit.aciliyet_sinifi
    return format_html(
        '<div class="aciliyet"><span class="cubuk"><i class="bg-{}" style="width:{}%"></i></span>'
        '<b class="renk-{}">{}</b></div>',
        sinif, puan, sinif, puan,
    )


@register.filter
def saat_metni(saat):
    if saat is None:
        return "—"
    return f"{int(saat)} sa"


@register.filter
def tarih_kisa(deger):
    if not deger:
        return "—"
    return timezone.localtime(deger).strftime("%d.%m.%Y %H:%M")


@register.filter
def gun_kisa(deger):
    if not deger:
        return "—"
    return timezone.localtime(deger).strftime("%d.%m.%Y")


@register.filter
def durum_adi(kod):
    if kod in Durum.values:
        return Durum(kod).label
    return kod or "—"
