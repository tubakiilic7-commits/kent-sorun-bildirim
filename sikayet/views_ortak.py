from functools import wraps

from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth.forms import AuthenticationForm
from django.core.exceptions import PermissionDenied, ValidationError
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from . import services
from .forms import VatandasGirisForm
from .models import Kullanici, Rol

ROL_ANA_SAYFA = {
    Rol.VATANDAS: "yeni_bildirim",
    Rol.BIRIM_YONETICISI: "is_listesi",
    Rol.SAHA_PERSONELI: "gorevlerim",
    Rol.SISTEM_YONETICISI: "yonetim_raporlar",
}


def rol_gerekli(*roller):
    def dekorator(gorunum):
        @wraps(gorunum)
        def sarmal(request, *args, **kwargs):
            if not request.user.is_authenticated:
                giris = "giris" if Rol.VATANDAS in roller else "personel_giris"
                return redirect(f"{reverse(giris)}?next={request.get_full_path()}")
            if request.user.rol not in roller:
                raise PermissionDenied
            return gorunum(request, *args, **kwargs)

        return sarmal

    return dekorator


def _guvenli_next(request, varsayilan):
    hedef = request.POST.get("next") or request.GET.get("next")
    if hedef and url_has_allowed_host_and_scheme(hedef, {request.get_host()}, require_https=request.is_secure()):
        return hedef
    return varsayilan


def yonlendir(request):
    if not request.user.is_authenticated:
        return redirect("giris")
    return redirect(ROL_ANA_SAYFA.get(request.user.rol, "giris"))


def giris(request):
    """Vatandaş girişi: ad, soyad ve telefon/e-posta; ardından doğrulama kodu."""
    if request.user.is_authenticated:
        return yonlendir(request)
    form = VatandasGirisForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        iletisim = form.cleaned_data["iletisim"]
        try:
            services.kod_gonder(iletisim)
        except services.IsKuraliHatasi as hata:
            form.add_error(None, str(hata))
        else:
            request.session["giris"] = {
                "ad": form.cleaned_data["ad"].strip(),
                "soyad": form.cleaned_data["soyad"].strip(),
                "iletisim": iletisim,
                "next": _guvenli_next(request, ""),
            }
            return redirect("dogrulama")
    return render(request, "sikayet/giris/vatandas.html", {"form": form, "next": request.GET.get("next", "")})


def dogrulama(request):
    bilgi = request.session.get("giris")
    if not bilgi:
        return redirect("giris")
    iletisim = bilgi["iletisim"]
    hata = None
    if request.method == "POST":
        if request.POST.get("islem") == "tekrar":
            try:
                services.kod_gonder(iletisim)
                messages.success(request, "Yeni kod gönderildi.")
            except services.IsKuraliHatasi as h:
                messages.error(request, str(h))
            return redirect("dogrulama")
        kod = "".join(request.POST.getlist("kod"))
        try:
            services.kod_dogrula(iletisim, kod)
        except services.IsKuraliHatasi as h:
            hata = str(h)
        else:
            kullanici = _vatandas_bul_veya_olustur(bilgi)
            login(request, kullanici, backend="sikayet.backends.EpostaIleGiris")
            request.session.pop("giris", None)
            return redirect(bilgi.get("next") or "yeni_bildirim")
    return render(
        request,
        "sikayet/giris/dogrulama.html",
        {
            "maskeli": services.maskele(iletisim),
            "eposta_mi": "@" in iletisim,
            "kalan": services.kod_kalan_saniye(iletisim),
            "hata": hata,
            "kutular": range(6),
        },
    )


def _vatandas_bul_veya_olustur(bilgi):
    iletisim = bilgi["iletisim"]
    alan = {"email": iletisim} if "@" in iletisim else {"telefon": iletisim}
    kullanici = Kullanici.objects.filter(rol=Rol.VATANDAS, **alan).first()
    if kullanici is None:
        kullanici = Kullanici(username=f"v_{iletisim}"[:150], rol=Rol.VATANDAS, **alan)
        kullanici.set_unusable_password()
    if not kullanici.is_active:
        raise PermissionDenied
    kullanici.first_name = bilgi["ad"][:150]
    kullanici.last_name = bilgi["soyad"][:150]
    kullanici.save()
    return kullanici


class PersonelGirisForm(AuthenticationForm):
    error_messages = {
        "invalid_login": "E-posta veya şifre hatalı.",
        "inactive": "Bu hesap pasif durumda. Bilgi işlem birimine başvurun.",
    }

    def confirm_login_allowed(self, user):
        super().confirm_login_allowed(user)
        if user.rol == Rol.VATANDAS:
            raise ValidationError("Vatandaşlar telefon numarası ile giriş yapar.")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["username"].max_length = 254


def personel_giris(request):
    if request.user.is_authenticated and request.user.rol != Rol.VATANDAS:
        return yonlendir(request)
    form = PersonelGirisForm(request, data=request.POST or None)
    if request.method == "POST":
        if form.is_valid():
            login(request, form.get_user())
            if not request.POST.get("beni_hatirla"):
                request.session.set_expiry(0)
            return redirect(_guvenli_next(request, reverse("yonlendir")))
    return render(request, "sikayet/giris/personel.html", {"form": form, "next": request.GET.get("next", "")})


def sifremi_unuttum(request):
    return render(request, "sikayet/giris/sifremi_unuttum.html")


def kvkk(request):
    return render(request, "sikayet/giris/kvkk.html")


@require_POST
def cikis(request):
    personel = request.user.is_authenticated and request.user.rol != Rol.VATANDAS
    logout(request)
    return redirect("personel_giris" if personel else "giris")
