from django.urls import path

from . import views_birim, views_ortak, views_saha, views_vatandas, views_yonetim

urlpatterns = [
    # giriş
    path("", views_ortak.giris, name="giris"),
    path("dogrulama/", views_ortak.dogrulama, name="dogrulama"),
    path("personel/giris/", views_ortak.personel_giris, name="personel_giris"),
    path("personel/sifremi-unuttum/", views_ortak.sifremi_unuttum, name="sifremi_unuttum"),
    path("cikis/", views_ortak.cikis, name="cikis"),
    path("yonlendir/", views_ortak.yonlendir, name="yonlendir"),
    path("kvkk/", views_ortak.kvkk, name="kvkk"),
    # vatandaş
    path("bildirim/yeni/", views_vatandas.yeni_bildirim, name="yeni_bildirim"),
    path("bildirim/<int:pk>/alindi/", views_vatandas.bildirim_alindi, name="bildirim_alindi"),
    path("bildirimlerim/", views_vatandas.bildirimlerim, name="bildirimlerim"),
    path("bildirimlerim/<int:pk>/", views_vatandas.bildirimlerim, name="bildirim_detay"),
    path("bildirimlerim/<int:pk>/puanla/", views_vatandas.puanla, name="puanla"),
    path("yardim/", views_vatandas.yardim, name="yardim"),
    path("api/kategori-oner/", views_vatandas.api_kategori_oner, name="api_kategori_oner"),
    path("api/benzer-kayit/", views_vatandas.api_benzer_kayit, name="api_benzer_kayit"),
    # birim yöneticisi
    path("birim/", views_birim.is_listesi, name="is_listesi"),
    path("birim/kayit/<int:pk>/<str:islem>/", views_birim.kayit_islem, name="kayit_islem"),
    path("birim/harita/", views_birim.harita, name="harita"),
    path("birim/ekipler/", views_birim.ekipler, name="birim_ekipler"),
    path("birim/ekipler/<int:pk>/gecmis/", views_birim.ekip_gecmis, name="ekip_gecmis"),
    path("birim/ekipler/<int:pk>/izin/", views_birim.ekip_izin, name="ekip_izin"),
    path("birim/raporlar/", views_birim.raporlar, name="birim_raporlar"),
    # saha ekibi
    path("saha/", views_saha.gorevlerim, name="gorevlerim"),
    path("saha/gorev/<int:pk>/", views_saha.gorev_detay, name="gorev_detay"),
    # sistem yöneticisi
    path("yonetim/", views_yonetim.raporlar, name="yonetim_raporlar"),
    path("yonetim/kategoriler/", views_yonetim.kategoriler, name="yonetim_kategoriler"),
    path("yonetim/birimler/", views_yonetim.birimler, name="yonetim_birimler"),
    path("yonetim/kullanicilar/", views_yonetim.kullanicilar, name="yonetim_kullanicilar"),
    path("yonetim/ekipler/", views_yonetim.ekipler, name="yonetim_ekipler"),
    path("yonetim/islem-kayitlari/", views_yonetim.islem_kayitlari, name="islem_kayitlari"),
    path("yonetim/ayarlar/", views_yonetim.ayarlar, name="ayarlar"),
    path("yonetim/mesajlar/", views_yonetim.mesajlar, name="giden_mesajlar"),
    path("yonetim/yedek/", views_yonetim.yedek_indir, name="yedek_indir"),
]
