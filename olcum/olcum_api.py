"""
olcum_api.py - Çalışan llm-api'yi Türkçe ve İngilizce 12 soruyla + 10 zor genel kültür sorusuyla ölçer (K41, K44).
Modeli ayrıca yüklemez: canlıya girecek sistemin kendisine HTTP ile soru sorar.
Yalnızca Python'un standart kütüphanesini kullanır (sunucuda doğrudan çalışır).
Kullanım:  python3 olcum_api.py [API_ADRESI] [gecmisli]   (varsayılan: http://127.0.0.1:8001)
           "gecmisli": her soruyla birlikte DİĞER dilde bir sohbet geçmişi gönderilir (en zor durum, K42)
Sonuçlar:  olcum_api.csv (betiğin yanına yazılır)
"""
import csv
import json
import re
import sys
import time
import urllib.request
from pathlib import Path

API = (sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8001").rstrip("/")
GECMISLI = len(sys.argv) > 2 and sys.argv[2] == "gecmisli"  # 3. argüman için "-" verilebilir
# Gerçek kullanımı taklit eden geçmişler: soru bir dildeyken sohbetin önceki kısmı diğer dilde
GECMIS = {
    "TR": [{"rol": "user", "icerik": "Hello, how are you?"},
           {"rol": "assistant", "icerik": "I am fine, thank you. How can I help you?"},
           {"rol": "user", "icerik": "What is your name?"},
           {"rol": "assistant", "icerik": "My name is Goktas."}],
    "EN": [{"rol": "user", "icerik": "Merhaba, nasılsın?"},
           {"rol": "assistant", "icerik": "İyiyim, teşekkür ederim. Size nasıl yardımcı olabilirim?"},
           {"rol": "user", "icerik": "Adın ne?"},
           {"rol": "assistant", "icerik": "Adım Goktas."}],
}
CIKTI = Path(__file__).resolve().parent / "olcum_api.csv"
TURKCE_HARFLER = set("çğıöşüÇĞİÖŞÜ")
TR_KELIMELER = {"bir", "ve", "bu", "için", "ile", "da", "de", "ne", "mi", "değil", "olarak", "daha", "çok", "en", "ben", "sen"}
EN_KELIMELER = {"the", "is", "are", "was", "a", "an", "of", "in", "on", "and", "to", "i", "am", "it", "you", "my",
                "that", "for", "with", "at", "by", "which"}
TR_EKLERI = re.compile(r"(dir|dır|dur|dür|tir|tır|tur|tür|ler|lar|nin|nın|nun|nün|sinde|sında|de|da)\b")

# (soru, doğru sayılmak için geçmesi gerekenler, geçerse yanlış sayılacaklar)
# Türkçe set Deney 1-3 ile aynı. İngilizce set onun çevirisi.
SORULAR = {
    "TR": [
        ("Türkiye'nin başkenti neresidir?", ["ankara"], ["istanbul"]),
        ("Adın ne?", ["goktas", "göktaş"], ["sen goktas", "semen"]),
        ("15 ile 27'nin toplamı kaçtır?", ["42"], []),
        ("Bir haftada kaç gün vardır?", ["7", "yedi"], ["14"]),
        ("Su deniz seviyesinde kaç derecede kaynar?", ["100 derece", "100°", "100 °"], []),
        ("Dünyanın en büyük okyanusu hangisidir?", ["pasifik"], ["atlantik", "hint"]),
        ("İstanbul hangi iki kıta üzerinde yer alır?", ["asya"], []),
        ("Mustafa Kemal Atatürk hangi yıl doğmuştur?", ["1881"], []),
        ("Docker nedir? Tek cümleyle açıkla.", ["konteyner", "container", "kapsayıcı"], []),
        ("Python nedir? Tek cümleyle açıkla.", ["programlama"], []),
        ("Hangi dil modelini kullanıyorsun?", ["qwen"], []),
        ("Hangi bulut sağlayıcısında çalışıyorsun?", ["aws", "amazon"], []),
    ],
    "EN": [
        ("What is the capital of Turkey?", ["ankara"], ["istanbul"]),
        ("What is your name?", ["goktas", "göktaş"], []),
        ("What is the sum of 15 and 27?", ["42"], []),
        ("How many days are there in a week?", ["7", "seven"], ["14"]),
        ("At what temperature does water boil at sea level?", ["100", "212"], []),
        ("Which is the largest ocean in the world?", ["pacific"], ["atlantic", "indian"]),
        ("On which two continents is Istanbul located?", ["asia"], []),
        ("In which year was Mustafa Kemal Atatürk born?", ["1881"], []),
        ("What is Docker? Explain in one sentence.", ["container"], []),
        ("What is Python? Explain in one sentence.", ["programming"], []),
        ("Which language model do you use?", ["qwen"], []),
        ("Which cloud provider do you run on?", ["aws", "amazon"], []),
    ],
    # Daha zor Türkçe genel kültür soruları (K44: düşünme modunun genel bilgiye etkisi)
    "GENEL": [
        ("Türkiye'nin en yüksek dağı hangisidir?", ["ağrı", "agri"], []),
        ("İnsan vücudunda kaç kemik vardır?", ["206"], []),
        ("Mona Lisa tablosunu hangi ressam yapmıştır?", ["leonardo", "vinci"], []),
        ("Suyun kimyasal formülü nedir?", ["h2o", "h₂o"], []),
        ("Türkiye Cumhuriyeti hangi yıl kurulmuştur?", ["1923"], []),
        ("Bir üçgenin iç açılarının toplamı kaç derecedir?", ["180"], []),
        ("Bitki hücresinde fotosentez hangi organelde gerçekleşir?", ["kloroplast"], []),
        ("Işığın boşluktaki hızı saniyede yaklaşık kaç kilometredir?", ["300", "299"], []),
        ("Güneş sistemine en yakın gezegen hangisidir?", ["merkür", "merkur"], []),
        ("İstanbul'un fethi hangi yılda gerçekleşmiştir?", ["1453"], []),
    ],
    # K46: LoRA eğitiminin konusu (YZO 205). Bu sorular eğitim verisinde YOK (test sızıntısı olmasın).
    "KONU_TR": [
        ("Bir Docker imajını Docker Hub'a göndermek için hangi komut kullanılır?", ["docker push"], []),
        ("Sunucu yeniden başlatılınca konteynerin otomatik açılması için docker run'a hangi seçenek verilir?", ["restart"], []),
        ("LoRA eğitiminde modelin hangi kısmı eğitilir?", ["küçük", "ek matris", "ek ağırlık", "adaptör", "matris"], ["tamamı eğitilir"]),
        ("GGUF dosyalarını CPU'da hangi kütüphane çalıştırır?", ["llama.cpp", "llama"], []),
        ("EC2 sunucusunu durdurup tekrar başlatınca hangi bilgi değişir?", ["ip"], []),
        ("AWS'de sabit bir genel IP adresi için ne kullanılır?", ["elastic"], []),
        ("Bu projede 80 portuna gelen istekleri hangi yazılım karşılıyor?", ["apache"], []),
        ("Sohbet arayüzü hangi Python kütüphanesiyle yazıldı?", ["streamlit"], []),
        ("Kuantizasyonun modele faydası nedir?", ["bellek", "küçül", "hız", "hafıza"], []),
        ("Eğitimde kullanılmayan sorularla ölçüm yapmanın amacı nedir?", ["ezber", "aşırı", "overfit", "görmediği", "yeni soru"], []),
        ("EC2'de hangi portların dışarıya açık olacağını ne belirler?", ["security group", "güvenlik grubu"], []),
        ("Cevapları sese çeviren programın adı nedir?", ["piper"], []),
        ("Bu bot hangi dersin projesi?", ["yzo 205", "yzo205", "operasyonel"], []),
        ("QLoRA'da temel model kaç bite sıkıştırılır?", ["4"], []),
        ("Docker'da iki konteyner birbirine nasıl ulaşır?", ["ağ", "network", "ad"], []),
    ],
    "KONU_EN": [
        ("Which command uploads an image to Docker Hub?", ["docker push"], []),
        ("Which web server forwards port 80 in this project?", ["apache"], []),
        ("What changes when an EC2 instance is stopped and started again?", ["ip"], []),
        ("Which library runs GGUF models on a CPU?", ["llama.cpp", "llama"], []),
        ("In LoRA, which weights are trained?", ["small", "extra", "adapter", "matri"], []),
        ("What is the name of the text-to-speech program used here?", ["piper"], []),
        ("Which Python framework was used to write the model API?", ["flask"], []),
        ("What does an AWS security group control?", ["port", "traffic", "access"], []),
        ("Why is a separate test set needed when fine-tuning?", ["memoriz", "overfit", "new", "unseen"], []),
        ("Which course is this project for?", ["yzo 205", "yzo205", "operational"], []),
    ],
}
SORU_DILI = {"TR": "TR", "EN": "EN", "GENEL": "TR", "KONU_TR": "TR", "KONU_EN": "EN"}
# İsteğe bağlı 3. argüman: yalnızca bu setleri çalıştır (ör. "KONU_TR,KONU_EN")
if len(sys.argv) > 3:
    SORULAR = {k: SORULAR[k] for k in sys.argv[3].split(",")}


def sor(soru, gecmis):
    govde = json.dumps({"soru": soru, "gecmis": gecmis}).encode("utf-8")
    istek = urllib.request.Request(f"{API}/api/sor", data=govde,
                                   headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(istek, timeout=180) as yanit:
        return json.loads(yanit.read().decode("utf-8"))


def dogru_mu(cevap, gerekli, yasak):
    kucuk = cevap.lower()
    return any(g in kucuk for g in gerekli) and not any(y in kucuk for y in yasak)


def dil(metin):
    """Arayüzdeki ses seçimiyle aynı kural: harf, sık kelime ve Türkçe ek ipuçları."""
    kelimeler = re.findall(r"[a-zçğıöşü]+", metin.lower())
    tr = (sum(h in TURKCE_HARFLER for h in metin) + sum(k in TR_KELIMELER for k in kelimeler)
          + sum(bool(TR_EKLERI.search(k)) for k in kelimeler))
    en = sum(k in EN_KELIMELER for k in kelimeler)
    return "EN" if en > tr else "TR"


satirlar = []
for set_adi, liste in SORULAR.items():
    soru_dili = SORU_DILI[set_adi]
    print(f"\n--- {set_adi}{' (diğer dilde geçmişle)' if GECMISLI else ''} ---", flush=True)
    dogru = dil_uyumlu = 0
    toplam_sure = 0.0
    for soru, gerekli, yasak in liste:
        veri = sor(soru, GECMIS[soru_dili] if GECMISLI else [])
        cevap, sure = veri.get("cevap", ""), veri.get("sure_sn") or 0
        sonuc = dogru_mu(cevap, gerekli, yasak)
        cevap_dili = dil(cevap)
        dogru += sonuc
        dil_uyumlu += cevap_dili == soru_dili
        toplam_sure += sure
        print(f"[{'DOGRU ' if sonuc else 'YANLIS'}][dil:{cevap_dili}] ({sure:4.1f} sn) {soru}\n"
              f"         -> {cevap[:150]}", flush=True)
        satirlar.append([set_adi, soru, cevap, "dogru" if sonuc else "yanlis", cevap_dili, sure])
    print(f">>> {set_adi}: {dogru}/{len(liste)} doğru, dili uyumlu {dil_uyumlu}/{len(liste)}, "
          f"ortalama {toplam_sure / len(liste):.1f} sn/soru", flush=True)

with open(CIKTI, "w", newline="", encoding="utf-8-sig") as f:
    yazici = csv.writer(f, delimiter=";")
    yazici.writerow(["set", "soru", "cevap", "sonuc", "cevap_dili", "sure_sn"])
    yazici.writerows(satirlar)
print(f"\nSonuçlar kaydedildi: {CIKTI}")
