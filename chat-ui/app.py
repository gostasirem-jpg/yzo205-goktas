"""
bot / app.py
Goktas sohbet arayüzü (Streamlit).
Soruları llm-api servisine iletir, cevapları sohbet biçiminde gösterir.
v3: Cevaplar sunucuda Piper ile seslendirilir (TTS bonusu, K35).
v4: Cevabın diline göre Türkçe ya da İngilizce ses seçilir (K41).
"""
import io
import os
import re
import time
import wave

import requests
import streamlit as st

# API adresi ortam değişkeninden okunur (K11):
#   yerelde   -> http://localhost:8000  (varsayılan)
#   sunucuda  -> http://llm-api:8000    (docker run -e API_URL=...)
API_URL = os.environ.get("API_URL", "http://localhost:8000").rstrip("/")
CEVAP_ZAMAN_ASIMI = 180   # saniye; CPU'da uzun cevaplar için sabır payı
GONDERILECEK_GECMIS = 6   # API'ye gönderilecek en fazla eski mesaj sayısı
SES_MODELLERI = {
    "tr": os.environ.get("SES_MODELI", "/opt/sesler/tr_TR-dfki-medium.onnx"),
    "en": os.environ.get("SES_MODELI_EN", "/opt/sesler/en_US-ryan-medium.onnx"),
}
TURKCE_HARFLER = set("çğıöşüÇĞİÖŞÜ")
TR_KELIMELER = {"bir", "ve", "bu", "için", "ile", "da", "de", "ne", "mi", "değil", "olarak", "daha", "çok", "en", "ben", "sen"}
EN_KELIMELER = {"the", "is", "are", "was", "a", "an", "of", "in", "on", "and", "to", "i", "am", "it", "you", "my",
                "that", "for", "with", "at", "by", "which"}
TR_EKLERI = re.compile(r"(dir|dır|dur|dür|tir|tır|tur|tür|ler|lar|nin|nın|nun|nün|sinde|sında|de|da)\b")
MAX_SES_KARAKTER = 1000   # çok uzun cevaplarda seslendirme süresini sınırlamak için


@st.cache_resource
def ses_motoru(dil="tr"):
    """Bir dilin Piper ses modelini BİR KEZ yükler ve paylaşır. Yüklenemezse None."""
    try:
        from piper_tts import PiperVoice
        return PiperVoice.load(SES_MODELLERI[dil])
    except Exception as hata:  # model dosyası yoksa arayüz sessiz çalışmaya devam etsin
        print(f"Ses modeli yuklenemedi ({dil}): {hata}", flush=True)
        return None


def dil_bul(metin):
    """Türkçe mi İngilizce mi? Harf, sık kelime ve Türkçe ek ipuçlarını sayar.
    Hiç ipucu yoksa (ör. "15 + 27 = 42.") Türkçe kabul eder."""
    kelimeler = re.findall(r"[a-zçğıöşü]+", metin.lower())
    tr = (sum(h in TURKCE_HARFLER for h in metin) + sum(k in TR_KELIMELER for k in kelimeler)
          + sum(bool(TR_EKLERI.search(k)) for k in kelimeler))
    en = sum(k in EN_KELIMELER for k in kelimeler)
    return "en" if en > tr else "tr"


def seslendirilecek_metin(metin):
    """Markdown işaretlerini (*, #, ` gibi) temizler; bunlar sesli okunmasın."""
    metin = re.sub(r"[*_`#>|~]", " ", metin)
    metin = re.sub(r"\s+", " ", metin).strip()
    return metin[:MAX_SES_KARAKTER]


def seslendir(metin):
    """Metni WAV ses verisine çevirir; (bayt, süre) döner. Hata olursa (None, None)."""
    temiz = seslendirilecek_metin(metin)
    motor = ses_motoru(dil_bul(temiz)) or ses_motoru("tr")  # İngilizce ses yoksa Türkçeye düş
    if motor is None or not temiz:
        return None, None
    t0 = time.perf_counter()
    tampon = io.BytesIO()
    try:
        with wave.open(tampon, "wb") as wav_dosyasi:
            motor.synthesize_wav(temiz, wav_dosyasi)
    except Exception as hata:
        print(f"Seslendirme hatasi: {hata}", flush=True)
        return None, None
    sure = round(time.perf_counter() - t0, 1)
    print(f"Seslendirildi ({sure} sn, {len(temiz)} karakter)", flush=True)
    return tampon.getvalue(), sure


def api_durumu():
    """API'nin /saglik ucunu yoklar. Cevap yoksa None döner."""
    try:
        yanit = requests.get(f"{API_URL}/saglik", timeout=3)
        if yanit.ok:
            return yanit.json()
    except requests.RequestException:
        pass
    return None


def soru_gonder(soru, gecmis):
    """Soruyu (ve son mesajları) API'ye gönderir; (cevap, süre, hata) döner."""
    try:
        yanit = requests.post(
            f"{API_URL}/api/sor",
            json={"soru": soru, "gecmis": gecmis[-GONDERILECEK_GECMIS:]},
            timeout=CEVAP_ZAMAN_ASIMI,
        )
    except requests.Timeout:
        return None, None, f"Cevap {CEVAP_ZAMAN_ASIMI} saniyede gelmedi. Lütfen tekrar deneyin."
    except requests.RequestException:
        return None, None, "Model servisine ulaşılamıyor. Birkaç saniye sonra tekrar deneyin."

    veri = yanit.json() if yanit.headers.get("Content-Type", "").startswith("application/json") else {}
    if yanit.ok:
        return veri.get("cevap", ""), veri.get("sure_sn"), None
    return None, None, veri.get("hata", f"Beklenmeyen hata (HTTP {yanit.status_code})")


# --- Sayfa ---------------------------------------------------------------
durum = api_durumu()
bot_adi = durum.get("bot", "Goktas") if durum else "Goktas"

st.set_page_config(page_title=bot_adi, layout="centered")

if "gecmis" not in st.session_state:
    st.session_state.gecmis = []        # [{"rol": "user"/"assistant", "icerik": "..."}]
if "son_sure" not in st.session_state:
    st.session_state.son_sure = None
if "sesler" not in st.session_state:
    st.session_state.sesler = {}        # {mesaj_sirasi: wav_baytlari}; geçmişten ayrı (API'ye gitmez)
if "oynat" not in st.session_state:
    st.session_state.oynat = None       # kendiliğinden çalınacak tek sesin sırası
if "ses_sure" not in st.session_state:
    st.session_state.ses_sure = None

# --- Yan panel: model durumu ve yeni sohbet ------------------------------
with st.sidebar:
    st.subheader("Model durumu")
    if durum:
        st.success("Hazır")
        st.caption(f"Model: {durum.get('model', '-')}")
    else:
        st.warning("Model hazırlanıyor ya da servise ulaşılamıyor. "
                   "Sunucu yeni açıldıysa 1–2 dakika bekleyin.")
        st.button("Durumu yenile")  # tıklanınca sayfa yeniden çalışır ve durum tekrar yoklanır

    if st.session_state.son_sure is not None:
        st.metric("Son cevap süresi", f"{st.session_state.son_sure} sn")
    st.caption(f"Bu sohbetteki mesaj sayısı: {len(st.session_state.gecmis)}")

    st.divider()
    st.subheader("Ses")
    if ses_motoru() is not None:
        st.toggle("Cevapları sesli oku", value=True, key="sesli")
        if st.session_state.ses_sure is not None:
            st.caption(f"Son seslendirme süresi: {st.session_state.ses_sure} sn")
    else:
        st.caption("Ses modeli yüklenemedi; cevaplar yalnızca yazılı gösterilir.")

    st.divider()
    if st.button("Yeni sohbet", width="stretch"):
        st.session_state.gecmis = []
        st.session_state.son_sure = None
        st.session_state.sesler = {}
        st.session_state.oynat = None
        st.session_state.ses_sure = None
        st.rerun()

    st.divider()
    model_kisa = durum.get("model", "").split("/")[-1] if durum else "Qwen3"
    st.caption(f"{model_kisa} · Docker · AWS EC2 · Apache\n\nYZO 205 dönem projesi")

# --- Sohbet alanı --------------------------------------------------------
st.title(bot_adi)
st.caption("Açık kaynak bir dil modeliyle sohbet; Türkçe ya da İngilizce sorabilirsiniz. "
           "Cevaplar genellikle birkaç saniye sürer; model zaman zaman hatalı bilgi üretebilir.")

for sira, mesaj in enumerate(st.session_state.gecmis):
    with st.chat_message(mesaj["rol"]):
        st.markdown(mesaj["icerik"])
        ses = st.session_state.sesler.get(sira)
        if ses:
            # Yalnızca yeni gelen cevap kendiliğinden çalar; eskiler düğmeyle dinlenir.
            st.audio(ses, format="audio/wav", autoplay=(sira == st.session_state.oynat))
st.session_state.oynat = None

soru = st.chat_input("Sorunuzu yazın... / Type your question...", disabled=durum is None)

if soru:
    with st.chat_message("user"):
        st.markdown(soru)

    with st.chat_message("assistant"):
        with st.spinner(f"{bot_adi} düşünüyor..."):
            cevap, sure, hata = soru_gonder(soru, st.session_state.gecmis)
        if hata:
            st.error(hata)
        else:
            st.markdown(cevap)

    if not hata:
        st.session_state.gecmis.append({"rol": "user", "icerik": soru})
        st.session_state.gecmis.append({"rol": "assistant", "icerik": cevap})
        st.session_state.son_sure = sure
        if st.session_state.get("sesli") and ses_motoru() is not None:
            with st.spinner("Cevap seslendiriliyor..."):
                ses, ses_sure = seslendir(cevap)
            if ses:
                sira = len(st.session_state.gecmis) - 1
                st.session_state.sesler[sira] = ses
                st.session_state.oynat = sira
                st.session_state.ses_sure = ses_sure
        st.rerun()  # yan paneldeki süre ve mesaj sayısı hemen güncellensin
