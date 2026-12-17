def menuler(request):
    alt = ""
    u = getattr(request, "user", None)
    if u is not None and u.is_authenticated and u.rol == "birim_yoneticisi":
        alt = f"{u.get_full_name()} - {u.birim.birim_adi if u.birim else 'Birim atanmamış'}"
    return {
        "VATANDAS_MENU": [("Yeni Bildirim", "yeni_bildirim", "yeni"), ("Bildirimlerim", "bildirimlerim", "bildirimlerim"), ("Yardım", "yardim", "yardim")],
        "BIRIM_MENU": [("İş Listesi", "is_listesi", "is"), ("Harita", "harita", "harita"), ("Saha Ekipleri", "birim_ekipler", "ekipler"), ("Raporlar", "birim_raporlar", "raporlar")],
        "YONETIM_MENU": [
            ("Raporlar", "yonetim_raporlar", "raporlar", "📊"),
            ("Kategoriler", "yonetim_kategoriler", "kategoriler", "🗂"),
            ("Birimler", "yonetim_birimler", "birimler", "🏢"),
            ("Kullanıcılar", "yonetim_kullanicilar", "kullanicilar", "👥"),
            ("Saha Ekipleri", "yonetim_ekipler", "ekipler", "🚚"),
            ("İşlem Kayıtları", "islem_kayitlari", "islem", "📜"),
            ("Giden SMS/E-posta", "giden_mesajlar", "mesajlar", "✉️"),
            ("Ayarlar", "ayarlar", "ayarlar", "⚙️"),
        ],
        "alt_baslik": alt,
    }
