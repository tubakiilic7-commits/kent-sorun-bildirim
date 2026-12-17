from django.contrib.auth.backends import ModelBackend

from .models import Kullanici, Rol


class EpostaIleGiris(ModelBackend):
    """Personel e-posta adresi (büyük/küçük harf duyarsız) ve şifre ile giriş yapar.

    Kullanıcı adı da kabul edilir. Vatandaşlar şifreyle giriş yapamaz (onlar SMS/e-posta koduyla girer).
    """

    def authenticate(self, request, username=None, password=None, **kwargs):
        if not username or not password:
            return None
        deger = username.strip()
        adaylar = Kullanici.objects.exclude(rol=Rol.VATANDAS)
        adaylar = adaylar.filter(email__iexact=deger) if "@" in deger else adaylar.filter(username=deger)
        adaylar = list(adaylar[:2])
        if len(adaylar) != 1:
            Kullanici().set_password(password)  # zamanlama farkıyla hesap tahmin edilmesin
            return None
        kullanici = adaylar[0]
        if kullanici.check_password(password) and self.user_can_authenticate(kullanici):
            return kullanici
        return None
