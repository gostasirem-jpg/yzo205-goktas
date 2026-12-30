"""
llm-api / app.py
Qwen3-4B modelini (GGUF, llama.cpp) bir HTTP API olarak sunan Flask servisi (v6, K45).
v5'ten farkı: model transformers yerine llama.cpp ile, sıkıştırılmış (quantized) GGUF dosyasından çalışır.
Böylece 4B'lik model 8 GiB'lık sunucuya sığar.

API sözleşmesi:
  GET  /saglik   -> {"durum": "hazir", "model": "..."}
  POST /api/sor  -> girdi : {"soru": "metin", "gecmis": [ {"rol": "user"|"assistant", "icerik": "metin"}, ... ]}
                    ("gecmis" isteğe bağlıdır; föydeki istemciler onsuz da çalışır)
                    çıktı : {"cevap": "metin", "sure_sn": 3.2}
"""
import os
import re
import threading
import time

from flask import Flask, jsonify, request
from llama_cpp import Llama

# --- Ayarlar -------------------------------------------------------------
# Ortam değişkeniyle değiştirilebilir; verilmezse varsayılan model kullanılır.
MODEL_DOSYASI = os.environ.get("MODEL_DOSYASI", "/modeller/Qwen3-4B-Q4_K_M.gguf")
# /saglik ucunda ve talimatta görünen ad: dosya adından üretilir (ör. "Qwen3-4B-Q4_K_M")
MODEL = os.environ.get("MODEL_ADI", "Qwen/" + os.path.basename(MODEL_DOSYASI).removesuffix(".gguf"))
IS_PARCACIGI = int(os.environ.get("IS_PARCACIGI", os.cpu_count() or 2))  # işlemci çekirdeği sayısı
BAGLAM = 4096  # modelin aynı anda görebileceği en fazla token (talimat + örnekler + geçmiş + cevap)
BOT_ADI = os.environ.get("BOT_ADI", "Goktas")

MAX_YENI_TOKEN = 200      # cevabın en fazla uzunluğu (bekleme süresinin üst sınırı)
MAX_SORU_UZUNLUGU = 1000  # karakter; çok uzun girdileri reddetmek için
MAX_GECMIS_MESAJ = 6      # modele gönderilecek en fazla eski mesaj sayısı
# Üretim ayarları: Qwen3 model kartının düşünmesiz mod önerisi (K40)
SICAKLIK = 0.7
TOP_P = 0.8
TOP_K = 20

# Soru dili tespiti (arayüzdeki ses seçimiyle aynı kural + İngilizce soru kelimeleri)
TURKCE_HARFLER = set("çğıöşüÇĞİÖŞÜ")
TR_KELIMELER = {"bir", "ve", "bu", "için", "ile", "da", "de", "ne", "mi", "değil", "olarak", "daha", "çok", "en", "ben", "sen"}
EN_KELIMELER = {"the", "is", "are", "was", "a", "an", "of", "in", "on", "and", "to", "i", "am", "it", "you", "my",
                "that", "for", "with", "at", "by", "which", "what", "who", "how", "where", "when", "why",
                "do", "does", "can", "your"}
TR_EKLERI = re.compile(r"(dir|dır|dur|dür|tir|tır|tur|tür|ler|lar|nin|nın|nun|nün|sinde|sında|de|da)\b")
# Sohbet geçmişi Türkçeyken İngilizce sorulara Türkçe cevap verildiği görüldü (K42).
# Bu yüzden sorunun hemen sonuna, sorunun dilinde kısa bir hatırlatma eklenir.
DIL_HATIRLATMA = {"tr": "\n\n(Türkçe cevap ver.)", "en": "\n\n(Answer in English.)"}

# Talimat v3 (K41): v2'ye ek olarak kullanıcının dilinde cevap verme kuralı.
SISTEM_MESAJI = (
    f"Senin adın {BOT_ADI}. Türkçe ve İngilizce konuşan yardımcı bir yapay zekâ asistanısın.\n"
    "Kurallar:\n"
    "- Kullanıcı hangi dilde yazdıysa o dilde cevap ver: Türkçe soruya Türkçe, "
    "İngilizce soruya İngilizce (Reply in English if the user writes in English).\n"
    "- Cevabını kısa tut: bir ya da iki cümle.\n"
    "- Bir şeyi bilmiyorsan uydurma, \"Bunu bilmiyorum.\" de (İngilizcede \"I don't know.\").\n"
    "Kendin hakkında bilgiler:\n"
    f"- Adın: {BOT_ADI}\n"
    f"- Dil modelin: {MODEL.split('/')[-1].split('-Q')[0]}\n"
    "- Çalıştığın yer: AWS EC2 sunucusu, Docker konteyneri, Flask ile yazılmış bir API\n"
    "- Arayüz: Streamlit ile yazılmış web sayfası; Apache 80 portundan yayınlıyor\n"
    "- Proje: YZO 205 Operasyonel Yapay Zekâ dersinin dönem projesi"
)

# Örnek konuşma (few-shot): küçük modeller kuraldan çok örnekten öğrenir.
ORNEKLER = [
    {"role": "user", "content": "Kendini tanıtır mısın?"},
    {"role": "assistant", "content": f"Ben {BOT_ADI}, Türkçe konuşan bir yapay zekâ asistanıyım."},
    {"role": "user", "content": "Nerede çalışıyorsun?"},
    {"role": "assistant", "content": "AWS EC2 sunucusunda, bir Docker konteyneri içinde çalışıyorum."},
    {"role": "user", "content": "Fransa'nın başkenti neresidir?"},
    {"role": "assistant", "content": "Fransa'nın başkenti Paris'tir."},
    # İngilizce örnekler: test sorularıyla aynı cümleler değil (test sızıntısı olmasın)
    {"role": "user", "content": "Who are you?"},
    {"role": "assistant", "content": f"I am {BOT_ADI}, an AI assistant that speaks Turkish and English."},
    {"role": "user", "content": "What is the capital of Germany?"},
    {"role": "assistant", "content": "The capital of Germany is Berlin."},
]

# --- Model: servis açılırken BİR KEZ yüklenir ----------------------------
print(f"Model yukleniyor: {MODEL_DOSYASI} ({IS_PARCACIGI} is parcacigi)", flush=True)
model = Llama(model_path=MODEL_DOSYASI, n_ctx=BAGLAM, n_threads=IS_PARCACIGI, verbose=False)
print("Model hazir.", flush=True)


def chatml(mesajlar):
    """Mesajları Qwen'in sohbet biçimine (ChatML) çevirir.
    Sondaki boş <think></think> bloğu, Qwen3'ün düşünme modunu kapatır (enable_thinking=False ile aynı)."""
    parcalar = [f"<|im_start|>{m['role']}\n{m['content']}<|im_end|>\n" for m in mesajlar]
    return "".join(parcalar) + "<|im_start|>assistant\n<think>\n\n</think>\n\n"

# Aynı anda iki istek gelirse model sırayla çalışsın (bellek ve CPU koruması).
model_kilidi = threading.Lock()

app = Flask(__name__)
app.json.ensure_ascii = False  # Türkçe karakterler JSON'da okunur kalsın
app.json.mimetype = "application/json; charset=utf-8"  # istemciye kodlamayı açıkça bildir


def dil_bul(metin):
    """Türkçe mi İngilizce mi? Harf, sık kelime ve Türkçe ek ipuçlarını sayar. İpucu yoksa Türkçe."""
    kelimeler = re.findall(r"[a-zçğıöşü]+", metin.lower())
    tr = (sum(h in TURKCE_HARFLER for h in metin) + sum(k in TR_KELIMELER for k in kelimeler)
          + sum(bool(TR_EKLERI.search(k)) for k in kelimeler))
    en = sum(k in EN_KELIMELER for k in kelimeler)
    return "en" if en > tr else "tr"


def gecmisi_temizle(gecmis):
    """İstemciden gelen geçmişi doğrular; yalnızca geçerli ve son N mesajı döndürür."""
    if not isinstance(gecmis, list):
        return []
    temiz = []
    for mesaj in gecmis[-MAX_GECMIS_MESAJ:]:
        if not isinstance(mesaj, dict):
            continue
        rol = mesaj.get("rol")
        icerik = mesaj.get("icerik")
        if rol in ("user", "assistant") and isinstance(icerik, str) and icerik.strip():
            temiz.append({"role": rol, "content": icerik[:MAX_SORU_UZUNLUGU]})
    return temiz


@app.get("/saglik")
def saglik():
    return jsonify(durum="hazir", model=MODEL, bot=BOT_ADI)


@app.post("/api/sor")
def sor():
    veri = request.get_json(silent=True)
    if not isinstance(veri, dict):
        return jsonify(hata="Gövde JSON olmalı: {\"soru\": \"...\"}"), 400

    soru = veri.get("soru")
    if not isinstance(soru, str) or not soru.strip():
        return jsonify(hata="'soru' alanı boş olmayan bir metin olmalı"), 400
    if len(soru) > MAX_SORU_UZUNLUGU:
        return jsonify(hata=f"Soru en fazla {MAX_SORU_UZUNLUGU} karakter olabilir"), 400

    mesajlar = [{"role": "system", "content": SISTEM_MESAJI}] + ORNEKLER
    mesajlar += gecmisi_temizle(veri.get("gecmis", []))
    soru = soru.strip()
    mesajlar.append({"role": "user", "content": soru + DIL_HATIRLATMA[dil_bul(soru)]})

    t0 = time.perf_counter()
    try:
        with model_kilidi:
            cikti = model.create_completion(
                chatml(mesajlar), max_tokens=MAX_YENI_TOKEN, temperature=SICAKLIK,
                top_p=TOP_P, top_k=TOP_K, min_p=0.0, stop=["<|im_end|>", "<|endoftext|>"],
            )
        cevap = cikti["choices"][0]["text"].strip()
    except Exception as hata:  # model hatası istemciye anlaşılır şekilde dönsün
        print(f"Uretim hatasi: {hata}", flush=True)
        return jsonify(hata="Model cevap üretirken bir hata oluştu"), 500
    sure = round(time.perf_counter() - t0, 1)

    print(f"Soru cevaplandi ({sure} sn, {len(mesajlar)} mesaj)", flush=True)
    return jsonify(cevap=cevap, sure_sn=sure)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8000)
