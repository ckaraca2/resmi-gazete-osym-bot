import os
import json
import requests
from datetime import date, timedelta
from urllib.parse import urljoin
from bs4 import BeautifulSoup

BOT_TOKEN = os.environ["BOT_TOKEN"]
CHAT_ID = os.environ["CHAT_ID"]
DURUM_DOSYASI = "rg_bot_durum.json"
OSYM_URL = "https://www.osym.gov.tr/Duyurular/Index"

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
}

VARSAYILAN_RG_KELIMELER = [
    "iş sağlığı",
    "iş güvenliği",
    "isg",
    "kamulaştırma",
    "enerji nakil",
]

VARSAYILAN_OSYM_KELIMELER = [
    "yökdil",
    "yds",
    "ales",
    "e-yds",
]


def tr_kucult(metin: str) -> str:
    return metin.replace("İ", "i").replace("I", "ı").lower()


def durum_yukle() -> dict:
    varsayilan = {
        "son_tarih": (date.today() - timedelta(days=1)).isoformat(),
        "kelimeler": VARSAYILAN_RG_KELIMELER,
        "osym_kelimeler": VARSAYILAN_OSYM_KELIMELER,
        "osym_gorulenler": [],
        "son_update_id": 0,
    }
    if os.path.exists(DURUM_DOSYASI):
        try:
            with open(DURUM_DOSYASI, "r", encoding="utf-8") as f:
                veri = json.load(f)
                for k, v in varsayilan.items():
                    veri.setdefault(k, v)
                return veri
        except Exception:
            pass
    return varsayilan


def durum_kaydet(durum: dict):
    with open(DURUM_DOSYASI, "w", encoding="utf-8") as f:
        json.dump(durum, f, ensure_ascii=False, indent=2)


def telegram_gonder(metin: str):
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    payload = {
        "chat_id": CHAT_ID,
        "text": metin,
        "parse_mode": "HTML",
        "disable_web_page_preview": True,
    }
    requests.post(url, json=payload, timeout=15)


def rg_gunu_tara(hedef_tarih: date, kelimeler: list) -> list:
    yil = hedef_tarih.strftime("%Y")
    ay = hedef_tarih.strftime("%m")
    tarih_kodu = hedef_tarih.strftime("%Y%m%d")
    url = f"https://www.resmigazete.gov.tr/eskiler/{yil}/{ay}/{tarih_kodu}.htm"

    eslesmeler = []
    try:
        yanit = requests.get(url, headers=HEADERS, timeout=15)
        if yanit.status_code != 200:
            return eslesmeler
        yanit.encoding = yanit.apparent_encoding
    except requests.RequestException:
        return eslesmeler

    soup = BeautifulSoup(yanit.text, "html.parser")
    gorulen = set()

    for link in soup.find_all("a", href=True):
        baslik = " ".join(link.get_text().split())
        baslik_kucuk = tr_kucult(baslik)
        eslesen = next((k for k in kelimeler if tr_kucult(k) in baslik_kucuk), None)
        if eslesen:
            tam_url = urljoin(url, link["href"])
            if tam_url not in gorulen:
                gorulen.add(tam_url)
                eslesmeler.append({
                    "tarih": hedef_tarih.strftime("%d.%m.%Y"),
                    "kelime": eslesen,
                    "baslik": baslik,
                    "url": tam_url,
                })
    return eslesmeler


def osym_tara(durum: dict) -> list:
    yeni_duyurular = []
    try:
        yanit = requests.get(OSYM_URL, headers=HEADERS, timeout=20)
        if yanit.status_code != 200:
            return yeni_duyurular
        yanit.encoding = "utf-8"
    except requests.RequestException:
        return yeni_duyurular

    soup = BeautifulSoup(yanit.text, "html.parser")
    ilk_kurulum = len(durum["osym_gorulenler"]) == 0
    gorulen_set = set(durum["osym_gorulenler"])
    kelimeler = durum["osym_kelimeler"]

    for link in soup.find_all("a", href=True):
        baslik = " ".join(link.get_text().split())
        if len(baslik) < 10:
            continue

        baslik_kucuk = tr_kucult(baslik)
        eslesen = next((k for k in kelimeler if tr_kucult(k) in baslik_kucuk), None)
        if eslesen:
            tam_url = urljoin(OSYM_URL, link["href"])
            if tam_url not in gorulen_set:
                gorulen_set.add(tam_url)
                durum["osym_gorulenler"].append(tam_url)
                if not ilk_kurulum:
                    yeni_duyurular.append({
                        "kelime": eslesen.upper(),
                        "baslik": baslik,
                        "url": tam_url,
                    })

    durum["osym_gorulenler"] = durum["osym_gorulenler"][-500:]

    if ilk_kurulum:
        telegram_gonder(
            "<b>ÖSYM Duyuru Takibi Aktif Edildi</b>\n"
            f"Takip edilen sınavlar: {', '.join(k.upper() for k in kelimeler)}\n"
            "Mevcut duyurular hafızaya alındı; yeni duyuru çıktığında haber verilecek."
        )

    return yeni_duyurular


def rg_sonuclari_bildir(eslesmeler: list):
    parca = ["<b>Resmî Gazete Yeni Mevzuat Bildirimi</b>\n"]
    for item in eslesmeler:
        satir = (
            f"• <b>[{item['tarih']}]</b> (#{item['kelime']})\n"
            f"  {item['baslik']}\n"
            f"  <a href=\"{item['url']}\">Belgeyi Aç</a>\n"
        )
        if len("\n".join(parca)) + len(satir) > 3800:
            telegram_gonder("\n".join(parca))
            parca = []
        parca.append(satir)
    if parca:
        telegram_gonder("\n".join(parca))


def osym_sonuclari_bildir(duyurular: list):
    parca = ["<b>ÖSYM Yeni Duyuru Bildirimi</b>\n"]
    for item in duyurular:
        satir = (
            f"• <b>[{item['kelime']}]</b>\n"
            f"  {item['baslik']}\n"
            f"  <a href=\"{item['url']}\">Duyuruyu Aç</a>\n"
        )
        if len("\n".join(parca)) + len(satir) > 3800:
            telegram_gonder("\n".join(parca))
            parca = []
        parca.append(satir)
    if parca:
        telegram_gonder("\n".join(parca))


def bekleyen_komutlari_isle(durum: dict) -> bool:
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/getUpdates"
    params = {"offset": durum["son_update_id"] + 1, "timeout": 0}
    zorla_tara = False

    try:
        yanit = requests.get(url, params=params, timeout=15).json()
    except Exception:
        return False

    if not yanit.get("ok"):
        return False

    for guncelleme in yanit.get("result", []):
        durum["son_update_id"] = guncelleme["update_id"]
        mesaj = guncelleme.get("message", {})
        gonderen_id = str(mesaj.get("chat", {}).get("id", ""))
        metin = (mesaj.get("text") or "").strip()

        if gonderen_id != str(CHAT_ID) or not metin:
            continue

        metin_kucuk = tr_kucult(metin)

        if metin_kucuk.startswith("/ekle "):
            yeni = tr_kucult(metin[6:].strip())
            if yeni and yeni not in durum["kelimeler"]:
                durum["kelimeler"].append(yeni)
                telegram_gonder(f"Resmî Gazete listesine eklendi: <b>{yeni}</b>")

        elif metin_kucuk.startswith("/sil "):
            silinecek = tr_kucult(metin[5:].strip())
            if silinecek in durum["kelimeler"]:
                durum["kelimeler"].remove(silinecek)
                telegram_gonder(f"Resmî Gazete listesinden çıkarıldı: <b>{silinecek}</b>")

        elif metin_kucuk.startswith("/osym_ekle "):
            yeni = tr_kucult(metin[11:].strip())
            if yeni and yeni not in durum["osym_kelimeler"]:
                durum["osym_kelimeler"].append(yeni)
                telegram_gonder(f"ÖSYM listesine eklendi: <b>{yeni.upper()}</b>")

        elif metin_kucuk.startswith("/osym_sil "):
            silinecek = tr_kucult(metin[10:].strip())
            if silinecek in durum["osym_kelimeler"]:
                durum["osym_kelimeler"].remove(silinecek)
                telegram_gonder(f"ÖSYM listesinden çıkarıldı: <b>{silinecek.upper()}</b>")

        elif metin_kucuk == "/liste":
            rg_liste = "\n".join(f"• {k}" for k in durum["kelimeler"]) or "Boş"
            osym_liste = "\n".join(f"• {k.upper()}" for k in durum["osym_kelimeler"]) or "Boş"
            telegram_gonder(
                f"<b>Resmî Gazete Konuları:</b>\n{rg_liste}\n\n"
                f"<b>ÖSYM Sınav Konuları:</b>\n{osym_liste}"
            )

        elif metin_kucuk == "/tara":
            zorla_tara = True

    return zorla_tara


def calistir():
    durum = durum_yukle()
    zorla_tara = bekleyen_komutlari_isle(durum)

    bugun = date.today()
    son_tarih = date.fromisoformat(durum["son_tarih"])

    if zorla_tara:
        eslesmeler = rg_gunu_tara(bugun, durum["kelimeler"])
        if eslesmeler:
            rg_sonuclari_bildir(eslesmeler)
        else:
            telegram_gonder(f"<b>{bugun.strftime('%d.%m.%Y')}</b> Resmî Gazete tarandı, yeni kayıt yok.")
        durum["son_tarih"] = bugun.isoformat()
    elif son_tarih < bugun:
        tum_eslesmeler = []
        tarama_tarihi = son_tarih + timedelta(days=1)
        while tarama_tarihi <= bugun:
            tum_eslesmeler.extend(rg_gunu_tara(tarama_tarihi, durum["kelimeler"]))
            durum["son_tarih"] = tarama_tarihi.isoformat()
            tarama_tarihi += timedelta(days=1)
        if tum_eslesmeler:
            rg_sonuclari_bildir(tum_eslesmeler)

    yeni_osym = osym_tara(durum)
    if yeni_osym:
        osym_sonuclari_bildir(yeni_osym)
    elif zorla_tara:
        telegram_gonder("ÖSYM Duyurular tarandı, yeni duyuru yok.")

    durum_kaydet(durum)


if __name__ == "__main__":
    calistir()
